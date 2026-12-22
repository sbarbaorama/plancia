"""Giornate lavorative: festività nazionali italiane, chiusure scelte in Impostazioni, ferie dei consulenti.

Le giornate di una consulenza sono i giorni lunedì-venerdì tra le due date, tolti festività, chiusure e assenze
del consulente. Se la consulenza cade tutta in giorni non lavorativi (es. un sabato o un festivo), contano quei
giorni: vuol dire che si è lavorato. I giorni di ferie/assenza del consulente non contano mai.
"""
import json
import sqlite3
from datetime import date, timedelta

# per database (percorso del file): chiusure e assenze, ricaricate a ogni modifica
_CALENDARS = {}


def easter(year: int) -> date:
    """Domenica di Pasqua (calendario gregoriano, algoritmo anonimo)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


FIXED = (("01-01", "Capodanno"), ("01-06", "Epifania"), ("04-25", "Festa della Liberazione"), ("05-01", "Festa del Lavoro"),
         ("06-02", "Festa della Repubblica"), ("08-15", "Ferragosto"), ("11-01", "Ognissanti"), ("12-08", "Immacolata"),
         ("12-25", "Natale"), ("12-26", "Santo Stefano"))


def holidays(year: int) -> dict:
    """Festività nazionali italiane dell'anno: {data ISO: nome}."""
    out = {f"{year}-{md}": name for md, name in FIXED}
    if year >= 2026:
        out[f"{year}-10-04"] = "San Francesco d'Assisi"  # di nuovo festa nazionale dal 2026
    em = easter(year) + timedelta(days=1)
    out[em.isoformat()] = "Lunedì dell'Angelo (Pasquetta)"
    return dict(sorted(out.items()))


def _key(conn):
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
        return row[2] or ":memory:"
    except sqlite3.Error:
        return ":memory:"


def calendar_for(key: str) -> dict:
    return _CALENDARS.setdefault(key, {"closures": {}, "absences": {}, "loaded": False})


def load(conn) -> dict:
    """Rilegge chiusure (Impostazioni) e assenze dei consulenti; da chiamare dopo ogni loro modifica."""
    cal = calendar_for(_key(conn))
    closures, absences = {}, {}
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = 'closure_days'").fetchone()
        for item in json.loads(row[0]) if row and row[0] else []:
            if isinstance(item, dict) and item.get("date"):
                closures[str(item["date"])] = str(item.get("name") or "Chiusura")
    except (sqlite3.Error, ValueError, TypeError):
        pass
    try:
        for r in conn.execute("SELECT consultant_id, date_from, COALESCE(date_to, date_from), kind FROM consultant_absences"):
            try:
                a, b = date.fromisoformat(r[1][:10]), date.fromisoformat(r[2][:10])
            except (TypeError, ValueError):
                continue
            days = absences.setdefault(r[0], {})
            for i in range(min((b - a).days + 1, 800)):
                days[(a + timedelta(days=i)).isoformat()] = r[3] or "ferie"
        cal["loaded"] = True
    except sqlite3.Error:
        pass  # tabella non ancora creata (prima delle migrazioni)
    cal["closures"], cal["absences"] = closures, absences
    return cal


def day_off(cal, d: date, consultant_id=None):
    """Perché il giorno non è lavorativo: None se lo è. ('weekend'|'festa'|'chiusura'|'assenza', descrizione)."""
    iso = d.isoformat()
    if consultant_id is not None and cal and iso in cal["absences"].get(consultant_id, {}):
        return ("assenza", cal["absences"][consultant_id][iso])
    name = holidays(d.year).get(iso)
    if name:
        return ("festa", name)
    if cal:
        name = cal["closures"].get(iso) or cal["closures"].get(iso[5:])
        if name:
            return ("chiusura", name)
    if d.weekday() >= 5:
        return ("weekend", "sabato" if d.weekday() == 5 else "domenica")
    return None


def detail(start, end, consultant_id=None, cal=None) -> dict:
    """Giornate tra due date (comprese) e i giorni esclusi con il motivo."""
    try:
        a, b = date.fromisoformat(str(start)[:10]), date.fromisoformat(str(end or start)[:10])
    except ValueError:
        return {"days": 0, "excluded": []}
    if b < a or (b - a).days > 3700:
        return {"days": 0, "excluded": []}
    work, off, excluded = 0, 0, []
    for i in range((b - a).days + 1):
        d = a + timedelta(days=i)
        why = day_off(cal, d, consultant_id)
        if why is None:
            work += 1
            continue
        excluded.append({"date": d.isoformat(), "kind": why[0], "name": why[1]})
        if why[0] != "assenza":
            off += 1
    # tutta in giorni non lavorativi (non di ferie): si è lavorato in quei giorni
    return {"days": work or off, "excluded": excluded, "all_off": not work and bool(off)}


def workdays(start, end, consultant_id=None, cal=None) -> int:
    return detail(start, end, consultant_id, cal)["days"]
