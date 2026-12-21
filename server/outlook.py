"""Calendario di Outlook classico dentro Plancia.

`outlook.ps1` legge il calendario con COM (solo lettura) e lo scrive in data/outlook_calendario.json; qui lo si
importa in `outlook_events`, una copia che il Calendario e la pagina Oggi mostrano accanto agli appuntamenti di
Plancia. Gli appuntamenti riconosciuti da un modello di consulenza (parole nell'oggetto o nei partecipanti)
diventano consulenze con le informazioni del modello; se l'appuntamento si sposta, la consulenza lo segue.
"""
import json
import logging
import os
import re
import subprocess
import threading
import time
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

from . import crud, ops
from .crud import ValidationError, now_iso

log = logging.getLogger("plancia.outlook")
ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "outlook.ps1"
CANCELLED = (5, 7)  # olMeetingCanceled, olMeetingReceivedAndCanceled
_lock = threading.Lock()


def _fold(text) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).casefold()
    return "".join(c for c in text if not unicodedata.combining(c))


def _dt(value, label="Data"):
    value = str(value or "").strip()[:16]
    try:
        return datetime.fromisoformat(value).strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        raise ValidationError(f"Calendario di Outlook: {label} non valida ({value!r})")


def _text(value, limit=300):
    return " ".join(str(value or "").split())[:limit]


def normalize(item) -> dict:
    """Un appuntamento come lo scrive outlook.ps1 → riga di outlook_events."""
    if not isinstance(item, dict) or not item.get("id"):
        raise ValidationError("Calendario di Outlook: appuntamento senza id")
    start = _dt(item.get("start"), "inizio")
    end = _dt(item.get("end") or item.get("start"), "fine")
    all_day = bool(item.get("all_day"))
    if all_day and end > start and end[11:] == "00:00":
        # Outlook: un giorno intero finisce alle 00:00 del giorno dopo
        end = (datetime.fromisoformat(end) - timedelta(days=1)).strftime("%Y-%m-%dT00:00")
    gid = str(item["id"])[:300]
    return {
        "key": f"{gid}|{start[:10]}", "gid": gid, "subject": _text(item.get("subject")) or "(senza oggetto)",
        "start": start, "end": end, "all_day": int(all_day), "location": _text(item.get("location")),
        "organizer": _text(item.get("organizer")), "attendees": _text("; ".join(x for x in (item.get("attendees"), item.get("optional")) if x), 2000),
        "categories": _text(item.get("categories")), "calendar": _text(item.get("calendar"), 200), "body": str(item.get("body") or "")[:3000].strip(),
        "busy": int(item.get("busy") if isinstance(item.get("busy"), int) else 2), "recurring": int(bool(item.get("recurring"))),
        "cancelled": int(item.get("meeting_status") in CANCELLED or _fold(item.get("subject")).startswith(("annullato:", "canceled:", "cancelled:"))),
    }


# ---------------------------------------------------------------- modelli
def _keywords(tpl):
    return [k for k in (_fold(x).strip() for x in re.split(r"[,;\n]", tpl.get("outlook_match") or "")) if len(k) >= 2]


def match_template(ev, templates):
    """Il modello che riconosce l'appuntamento (quello con la parola più lunga), o None."""
    hay = _fold(f"{ev['subject']} \n {ev['attendees']} \n {ev['organizer']}")
    best, size = None, 0
    for tpl in templates:
        for k in _keywords(tpl):
            if k in hay and len(k) > size and tpl.get("consultant_id"):
                best, size = tpl, len(k)
    return best


def _hours_of(ev, consultant):
    """Ore per un appuntamento con orario più corto di una giornata (es. mezza giornata); None = automatico."""
    if ev["all_day"] or ev["start"][:10] != ev["end"][:10]:
        return None
    minutes = (datetime.fromisoformat(ev["end"]) - datetime.fromisoformat(ev["start"])).total_seconds() / 60
    per_day = (consultant or {}).get("hours_per_day") or 8
    hours = round(minutes / 30) / 2
    return hours if 0 < hours < per_day else None


def _dates_of(ev):
    start = ev["start"][:10]
    end = ev["end"][:10] if ev["end"] and ev["end"][:10] > start else None
    return start, end


def _create_from(conn, ev, tpl, ctx):
    consultant = crud.get_item(conn, "contacts", tpl["consultant_id"])
    start, end = _dates_of(ev)
    # c'è già la consulenza di quel giorno (es. nata chiudendo la precedente)? la si collega
    row = conn.execute("""SELECT id FROM consultations WHERE consultant_id = ? AND date_start = ? AND outlook_key IS NULL
                          ORDER BY template_id = ? DESC, id LIMIT 1""", (tpl["consultant_id"], start, tpl["id"])).fetchone()
    if row:
        conn.execute("UPDATE consultations SET outlook_key = ?, outlook_state = '', updated_at = ? WHERE id = ?", (ev["key"], now_iso(), row[0]))
        return "linked"
    extra = {"location": tpl["location"] or ev["location"], "hours": _hours_of(ev, consultant)}
    cons = ops.consultation_from_template(conn, tpl["id"], start, end, extra, ctx)
    conn.execute("UPDATE consultations SET outlook_key = ? WHERE id = ?", (ev["key"], cons["id"]))
    return "created"


def create_consultation_for(conn, event_id, template_id=None, ctx=crud.LOCAL):
    """Consulenza da un appuntamento di Outlook scelto nel calendario (con o senza modello)."""
    ev = conn.execute("SELECT * FROM outlook_events WHERE id = ?", (crud.as_int(event_id, "Appuntamento"),)).fetchone()
    if not ev:
        raise crud.NotFound("Appuntamento di Outlook non trovato")
    ev = dict(ev)
    linked = conn.execute("SELECT id FROM consultations WHERE outlook_key = ?", (ev["key"],)).fetchone()
    if linked:
        return crud.get_item(conn, "consultations", linked[0])
    with crud.transaction(conn):
        if template_id:
            tpl = crud.get_item(conn, "consultation_templates", crud.as_int(template_id, "Modello"))
            if not tpl.get("consultant_id"):
                raise ValidationError("Il modello non ha un consulente: sceglilo nel modello")
            _create_from(conn, ev, tpl, ctx)
            row = conn.execute("SELECT id FROM consultations WHERE outlook_key = ?", (ev["key"],)).fetchone()
            return crud.get_item(conn, "consultations", row[0])
        return None


def link_consultation(conn, event_id, cid):
    """Collega all'appuntamento una consulenza creata a mano (così non se ne crea un'altra)."""
    ev = conn.execute("SELECT key FROM outlook_events WHERE id = ?", (crud.as_int(event_id, "Appuntamento"),)).fetchone()
    if not ev:
        raise crud.NotFound("Appuntamento di Outlook non trovato")
    cons = crud.get_item(conn, "consultations", crud.as_int(cid, "Consulenza"))
    with crud.transaction(conn):
        conn.execute("UPDATE consultations SET outlook_key = NULL WHERE outlook_key = ?", (ev[0],))
        conn.execute("UPDATE consultations SET outlook_key = ?, outlook_state = '' WHERE id = ?", (ev[0], cons["id"]))
    return crud.get_item(conn, "consultations", cons["id"])


# ---------------------------------------------------------------- import
def import_payload(conn, payload, today=None, ctx=crud.LOCAL) -> dict:
    """Importa il file scritto da outlook.ps1. Restituisce i conteggi."""
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValidationError("File del calendario di Outlook non valido")
    today = today or date.today()
    events = {}
    for item in payload["items"]:
        try:
            ev = normalize(item)
        except ValidationError as e:
            log.warning("%s", e)
            continue
        events[ev["key"]] = ev
    starts = sorted(e["start"][:10] for e in events.values())
    w_from = str(payload.get("from") or (starts[0] if starts else today.isoformat()))[:10]
    w_to = str(payload.get("to") or (starts[-1] if starts else today.isoformat()))[:10]
    settings = ops.get_settings(conn)
    since = settings.get("outlook_since") or today.isoformat()
    stats = {"events": len(events), "created": 0, "linked": 0, "moved": 0, "vanished": 0}
    now = now_iso()
    with crud.transaction(conn):
        old = {r["key"]: dict(r) for r in conn.execute(
            "SELECT * FROM outlook_events WHERE substr(start, 1, 10) BETWEEN ? AND ?", (w_from, w_to))}
        for ev in events.values():
            conn.execute("""INSERT INTO outlook_events(key, gid, subject, start, end, all_day, location, organizer, attendees,
                            categories, calendar, body, busy, recurring, cancelled, updated_at)
                            VALUES (:key, :gid, :subject, :start, :end, :all_day, :location, :organizer, :attendees,
                            :categories, :calendar, :body, :busy, :recurring, :cancelled, :now)
                            ON CONFLICT(key) DO UPDATE SET gid = excluded.gid, subject = excluded.subject, start = excluded.start,
                            end = excluded.end, all_day = excluded.all_day, location = excluded.location, organizer = excluded.organizer,
                            attendees = excluded.attendees, categories = excluded.categories, calendar = excluded.calendar, body = excluded.body, busy = excluded.busy,
                            recurring = excluded.recurring, cancelled = excluded.cancelled, updated_at = excluded.updated_at""",
                         {**ev, "now": now})
        gone = [k for k in old if k not in events]
        if gone:
            conn.executemany("DELETE FROM outlook_events WHERE key = ?", [(k,) for k in gone])
        linked_keys = {r[0] for r in conn.execute("SELECT outlook_key FROM consultations WHERE outlook_key IS NOT NULL")}
        # appuntamenti spariti: spostati (stesso id, altro giorno vicino) oppure tolti da Outlook
        for key in gone:
            row = conn.execute("SELECT * FROM consultations WHERE outlook_key = ?", (key,)).fetchone()
            if not row:
                continue
            cons = dict(row)
            gid, day = key.rsplit("|", 1)
            moved = None
            for ev in events.values():
                if ev["gid"] == gid and ev["key"] not in linked_keys and abs((date.fromisoformat(ev["start"][:10]) - date.fromisoformat(day)).days) <= 7:
                    moved = ev
                    break
            if moved and cons["status"] != "chiusa":
                start, end = _dates_of(moved)
                conn.execute("UPDATE consultations SET outlook_key = ?, outlook_state = '' WHERE id = ?", (moved["key"], cons["id"]))
                ops.update_consultation(conn, cons["id"], {"date_start": start, "date_end": end}, ctx)
                linked_keys.add(moved["key"])
                stats["moved"] += 1
            elif cons["status"] != "chiusa":
                conn.execute("UPDATE consultations SET outlook_state = 'sparito', updated_at = ? WHERE id = ?", (now, cons["id"]))
                stats["vanished"] += 1
        # stato delle consulenze collegate ad appuntamenti ancora presenti
        for ev in events.values():
            if ev["key"] in linked_keys:
                conn.execute("UPDATE consultations SET outlook_state = ? WHERE outlook_key = ? AND outlook_state != ?",
                             ("annullato" if ev["cancelled"] else "", ev["key"], "annullato" if ev["cancelled"] else ""))
        # appuntamenti riconosciuti da un modello → consulenze
        templates = [t for t in crud.list_items(conn, "consultation_templates", {}, ctx) if _keywords(t)]
        if templates:
            ignored = {r[0] for r in conn.execute("SELECT key FROM outlook_events WHERE ignored = 1")}
            ignored |= {ev["key"] for ev in events.values() if is_hidden(conn, ev["gid"], ev["key"])}
            for ev in sorted(events.values(), key=lambda e: e["start"]):
                if ev["key"] in linked_keys or ev["key"] in ignored or ev["cancelled"] or ev["start"][:10] < since:
                    continue
                tpl = match_template(ev, templates)
                if not tpl:
                    continue
                try:
                    with crud.transaction(conn):
                        stats[_create_from(conn, ev, tpl, ctx)] += 1
                    linked_keys.add(ev["key"])
                except ValidationError as e:
                    log.warning("Consulenza da «%s» del %s non creata: %s", ev["subject"], ev["start"][:10], e)
    return stats


# ---------------------------------------------------------------- lettura per l'interfaccia
def events_between(conn, d_from, d_to, ctx=crud.LOCAL):
    rows = conn.execute("""SELECT oe.*, cn.id AS consultation_id, cn.status AS consultation_status
                           FROM outlook_events oe LEFT JOIN consultations cn ON cn.outlook_key = oe.key
                           WHERE substr(oe.start, 1, 10) <= ? AND substr(COALESCE(oe.end, oe.start), 1, 10) >= ?
                             AND NOT EXISTS (SELECT 1 FROM outlook_hidden x WHERE x.gid = oe.gid AND (x.key IS NULL OR x.key = oe.key))
                           ORDER BY oe.start, oe.id""", (d_to, d_from)).fetchall()
    templates = [t for t in crud.list_items(conn, "consultation_templates", {}, ctx) if _keywords(t)]
    out = []
    for r in rows:
        ev = dict(r)
        tpl = match_template(ev, templates) if templates else None
        ev["template_id"] = tpl["id"] if tpl else None
        ev["template_name"] = tpl["name"] if tpl else None
        out.append(ev)
    return out


def is_hidden(conn, gid, key) -> bool:
    return conn.execute("SELECT 1 FROM outlook_hidden WHERE gid = ? AND (key IS NULL OR key = ?)", (gid, key)).fetchone() is not None


def hide_event(conn, event_id, series=False):
    """Toglie da Plancia un appuntamento di Outlook (solo questo giorno o tutta la serie). In Outlook resta."""
    row = conn.execute("SELECT * FROM outlook_events WHERE id = ?", (crud.as_int(event_id, "Appuntamento"),)).fetchone()
    if not row:
        raise crud.NotFound("Appuntamento di Outlook non trovato")
    with crud.transaction(conn):
        if series:
            conn.execute("DELETE FROM outlook_hidden WHERE gid = ?", (row["gid"],))
        conn.execute("INSERT INTO outlook_hidden(gid, key, subject, created_at) VALUES (?, ?, ?, ?)",
                     (row["gid"], None if series else row["key"], row["subject"], now_iso()))
    return {"ok": True}


def hidden_list(conn):
    return [dict(r) for r in conn.execute("SELECT id, gid, key, subject, created_at FROM outlook_hidden ORDER BY created_at DESC, id DESC")]


def unhide(conn, hidden_id=None):
    """Rimette in Plancia un appuntamento tolto (o tutti)."""
    if hidden_id is None:
        conn.execute("DELETE FROM outlook_hidden")
    else:
        conn.execute("DELETE FROM outlook_hidden WHERE id = ?", (crud.as_int(hidden_id, "Appuntamento"),))
    return {"ok": True}


def set_ignored(conn, event_id, ignored=True):
    n = conn.execute("UPDATE outlook_events SET ignored = ? WHERE id = ?", (1 if ignored else 0, crud.as_int(event_id, "Appuntamento"))).rowcount
    if not n:
        raise crud.NotFound("Appuntamento di Outlook non trovato")


# ---------------------------------------------------------------- lettura da Outlook (Windows)
# Il server di Plancia parte dall'Utilità di pianificazione: da lì Windows spesso non lascia aprire Outlook
# (errore COM 0x80080005). Il calendario lo legge quindi un «lettore» (outlook.ps1 -Ciclo) che parte con il
# desktop dalla cartella Esecuzione automatica, nello stesso contesto di Outlook; Plancia importa il file che scrive.
READER_VBS = "Plancia Outlook.vbs"
OUT_NAME = "outlook_calendario.json"
_state = {"mtime": None, "started_at": 0.0}


def _paths(data_dir):
    d = Path(data_dir)
    return {"out": d / OUT_NAME, "beat": d / "outlook_lettore.json", "request": d / "outlook_richiesta",
            "stop": d / "outlook_stop", "config": d / "outlook_config.json"}


def startup_dir():
    appdata = os.environ.get("APPDATA")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" if appdata else None


def reader_vbs(data_dir) -> str:
    out = _paths(data_dir)["out"]
    cmd = (f'powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden '
           f'-File ""{SCRIPT}"" -Ciclo -Out ""{out}""')
    return ("' Plancia: lettore del calendario di Outlook. Parte con Windows; lo crea e lo toglie Plancia\r\n"
            "' (Impostazioni > Calendario di Outlook). Legge soltanto, non modifica niente in Outlook.\r\n"
            'Set sh = CreateObject("WScript.Shell")\r\n'
            f'sh.Run "{cmd}", 0, False\r\n')


def reader_status(data_dir, now=None) -> dict:
    beat = _paths(data_dir)["beat"]
    try:
        info = json.loads(beat.read_text(encoding="utf-8-sig"))
        at = datetime.fromisoformat(info["at"])
    except (OSError, ValueError, KeyError, TypeError):
        return {"alive": False}
    age = ((now or datetime.now()) - at).total_seconds()
    return {"alive": age < 90, "pid": info.get("pid"), "last_ok": info.get("last_ok"), "age": round(age)}


def write_config(data_dir, settings):
    p = _paths(data_dir)["config"]
    p.parent.mkdir(parents=True, exist_ok=True)
    folders = [f for f in settings.get("outlook_folders") or [] if isinstance(f, str) and f]
    p.write_text(json.dumps({"days_back": 14, "days_ahead": int(settings.get("outlook_days_ahead") or 90), "minutes": 15,
                             "folders": folders}), encoding="utf-8")


def install_reader(data_dir, settings, launch=None) -> bool:
    """Mette il lettore nell'avvio automatico e lo fa partire (attraverso il desktop). False se non si può."""
    write_config(data_dir, settings)
    folder = startup_dir()
    if os.name != "nt" or folder is None:
        return start_reader(data_dir, launch) if launch else False
    folder.mkdir(parents=True, exist_ok=True)
    vbs = folder / READER_VBS
    content = reader_vbs(data_dir)
    try:
        if not vbs.exists() or vbs.read_text(encoding="mbcs", errors="replace") != content:
            vbs.write_text(content, encoding="mbcs", errors="replace", newline="")
    except OSError as e:
        log.warning("Lettore di Outlook non installato: %s", e)
        return False
    return start_reader(data_dir, launch)


def start_reader(data_dir, launch=None) -> bool:
    """Avvia il lettore se non è già attivo. Lo si chiede a explorer.exe: così parte come il desktop, non come il server."""
    if reader_status(data_dir)["alive"]:
        return True
    folder = startup_dir()
    vbs = folder / READER_VBS if folder else None
    if launch is None and (os.name != "nt" or not vbs or not vbs.exists()):
        return False
    now = time.monotonic()
    if now - _state["started_at"] < 60:  # appena chiesto: aspetta che parta
        return True
    _state["started_at"] = now
    stop = _paths(data_dir)["stop"]
    if stop.exists():
        stop.unlink(missing_ok=True)
    try:
        (launch or (lambda: subprocess.Popen(["explorer.exe", str(vbs)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))))()
        log.info("Lettore del calendario di Outlook avviato")
        return True
    except OSError as e:
        log.warning("Lettore di Outlook non avviato: %s", e)
        return False


def remove_reader(data_dir):
    """Ferma il lettore e lo toglie dall'avvio automatico (calendario disattivato)."""
    p = _paths(data_dir)
    try:
        p["stop"].parent.mkdir(parents=True, exist_ok=True)
        p["stop"].write_text("stop", encoding="utf-8")
    except OSError:
        pass
    folder = startup_dir()
    if folder and (folder / READER_VBS).exists():
        (folder / READER_VBS).unlink(missing_ok=True)


def import_file(conn, data_dir, today=None, only_if_new=True):
    """Importa il file del lettore se è cambiato. None se non c'è niente di nuovo."""
    out = _paths(data_dir)["out"]
    try:
        mtime = out.stat().st_mtime
    except OSError:
        return None
    if only_if_new and _state["mtime"] == mtime:
        return None
    try:
        payload = json.loads(out.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    _state["mtime"] = mtime
    if not payload.get("ok"):
        err = payload.get("error") or "errore sconosciuto"
        msg = explain(err, payload.get("diag"))
        log.warning("Calendario di Outlook: %s | diagnosi: %s", err, payload.get("diag"))
        ops.put_settings(conn, {"outlook_last_error": msg}, internal=True)
        return {"ok": False, "error": msg}
    stats = import_payload(conn, payload, today)
    _save_ok(conn, payload, stats)
    log.info("Calendario di Outlook: %s", stats)
    return {"ok": True, **stats}


MODES = {0: "senza Exchange", 100: "offline", 200: "in cache, offline", 300: "disconnesso", 400: "in cache, disconnesso",
         500: "in cache, solo intestazioni", 600: "in cache", 700: "in cache", 800: "online"}


def describe_source(src) -> tuple:
    """(da dove legge, avviso o None) a partire da «source» del lettore."""
    if not isinstance(src, dict) or not src:
        return None, None
    mode = src.get("mode")
    store = src.get("store") or "?"
    bits = [f"profilo «{src['profile']}»"] if src.get("profile") else []
    if mode in MODES:
        bits.append(f"Exchange {MODES[mode]}" if mode else MODES[mode])
    text = f"Letto da: {store}" + (f" ({', '.join(bits)})" if bits else "")
    accounts = [a for a in src.get("accounts") or [] if a]
    if accounts:
        text += " · account nel profilo: " + ", ".join(accounts)
    warn = None
    f = str(src.get("store_file") or "").lower()
    if src.get("offline") or mode in (100, 200, 300, 400):
        warn = ("Outlook classico è offline o disconnesso dal server di posta: il calendario che vede non si aggiorna. "
                "Aprilo, controlla in basso a destra che sia «Connesso» e che in Invio/ricezione non sia attivo «Lavora offline».")
    elif f.endswith(".pst"):
        warn = ("Outlook classico legge il calendario da un file .pst (un archivio o un account POP/IMAP), non dalla tua casella: "
                "per questo vedi appuntamenti vecchi. In Outlook classico, File → Impostazioni account → File di dati, "
                "imposta come predefinita la tua casella (Exchange/Microsoft 365).")
    elif mode == 0:
        warn = ("Il profilo di Outlook classico non ha una casella Exchange/Microsoft 365: probabilmente non è lo stesso account "
                "che usi nel nuovo Outlook.")
    return text, warn


def _save_ok(conn, payload, stats):
    text, warn = describe_source(payload.get("source"))
    cals = [{"id": str(c.get("id") or ""), "name": _text(c.get("name"), 200), "path": _text(c.get("path"), 400),
             "count": c.get("count") if isinstance(c.get("count"), int) else None, "default": bool(c.get("default")),
             "selected": bool(c.get("selected"))}
            for c in payload.get("calendars") or [] if isinstance(c, dict) and c.get("id")][:60]
    skipped = payload.get("skipped") if isinstance(payload.get("skipped"), int) else 0
    errors = [str(e)[:300] for e in payload.get("errors") or []][:5]
    skipped_text = (f"{skipped} appuntamenti non letti perché Outlook ha dato errore: " + " | ".join(errors)) if skipped else None
    ops.put_settings(conn, {"outlook_last_sync": now_iso(), "outlook_last_error": None, "outlook_count": stats["events"],
                            "outlook_source": text, "outlook_warning": warn, "outlook_calendars": cals,
                            "outlook_skipped": skipped_text}, internal=True)


def explain(err, diag=None) -> str:
    """Messaggio comprensibile per gli errori di Outlook (soprattutto COM 0x80080005)."""
    err = str(err or "errore sconosciuto")
    diag = diag if isinstance(diag, dict) else {}
    if "80080005" in err or "CO_E_SERVER_EXEC_FAILURE" in err or "80010001" in err:
        me = diag.get("user") or "?"
        owners = [o.get("owner") for o in diag.get("outlook") or [] if isinstance(o, dict) and o.get("owner")]
        sessions = {o.get("session") for o in diag.get("outlook") or [] if isinstance(o, dict)}
        if owners and all(_fold(o) != _fold(me) for o in owners):
            return (f"Outlook non risponde a Plancia perché girano con utenti diversi: Plancia come «{me}», Outlook come «{owners[0]}». "
                    "Probabilmente install.ps1 è stato lanciato da un PowerShell «come amministratore» con un altro account. "
                    "Rilancialo da un PowerShell normale (vedi README, «Calendario di Outlook: errore 80080005»).")
        if diag.get("elevated"):
            return ("Outlook non risponde a Plancia perché Plancia gira «come amministratore» e Outlook no. "
                    "Riavvia Plancia normalmente: esci da Windows e rientra (o riavvia il PC), oppure rilancia install.ps1 da un PowerShell normale.")
        if diag.get("session") is not None and sessions and diag.get("session") not in sessions:
            return ("Outlook non risponde a Plancia perché girano in sessioni di Windows diverse. "
                    "Esci da Windows e rientra (o riavvia il PC): Plancia ripartirà nella tua sessione.")
        if not diag.get("reader"):
            return ("Outlook non risponde a Plancia (errore 80080005): Windows non lascia aprire Outlook dal server di Plancia. "
                    "Plancia ora lo legge con il «lettore» che parte con il desktop: premi di nuovo «Aggiorna adesso»; "
                    "se resta, esci da Windows e rientra.")
        return ("Outlook non risponde al lettore del calendario (errore 80080005). Di solito Outlook classico è bloccato su una finestra "
                "(es. scelta del profilo o accesso all'account) oppure girano con utenti o permessi diversi. Apri Outlook classico una volta, "
                "chiudi eventuali finestre e riprova; se resta, esci da Windows e rientra.")
    if "8004010f" in err.lower() or "profil" in err.lower():
        return f"Outlook: profilo di posta non disponibile ({err})"
    return f"Outlook: {err}"



def sync(conn, data_dir: Path, force=False, runner=None, today=None, wait_s=120, launch=None) -> dict:
    """«Aggiorna adesso»: chiede al lettore una lettura subito, la aspetta e la importa.
    runner: lettura diretta (per le prove)."""
    if not _lock.acquire(blocking=False):
        return {"ok": False, "busy": True, "error": "Lettura del calendario già in corso"}
    try:
        if runner is not None:
            s = ops.get_settings(conn)
            payload = runner(_paths(data_dir)["out"], 14, s["outlook_days_ahead"], force)
            if not payload.get("ok"):
                msg = explain(payload.get("error"), payload.get("diag"))
                ops.put_settings(conn, {"outlook_last_error": msg}, internal=True)
                return {"ok": False, "error": msg}
            stats = import_payload(conn, payload, today)
            _save_ok(conn, payload, stats)
            return {"ok": True, **stats}
        if os.name != "nt" and launch is None:
            raise ValidationError("Il calendario di Outlook classico si legge solo su Windows")
        p = _paths(data_dir)
        write_config(data_dir, ops.get_settings(conn))
        before = p["out"].stat().st_mtime if p["out"].exists() else 0
        p["request"].write_text("1", encoding="utf-8")
        if not install_reader(data_dir, ops.get_settings(conn), launch) and launch is None:
            raise ValidationError("Non riesco ad avviare il lettore del calendario: esci da Windows e rientra, poi riprova")
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            if p["out"].exists() and p["out"].stat().st_mtime > before and not p["request"].exists():
                break
            time.sleep(0.5)
        else:
            msg = ("Il lettore del calendario non ha risposto. Se è la prima volta, Outlook classico si sta aprendo in background: "
                   "riprova tra un minuto. Se resta, esci da Windows e rientra.")
            ops.put_settings(conn, {"outlook_last_error": msg}, internal=True)
            return {"ok": False, "error": msg}
        r = import_file(conn, data_dir, today, only_if_new=False)
        return r or {"ok": False, "error": "Il lettore non ha scritto il calendario"}
    finally:
        _lock.release()


def start_thread(db_path, connect, interval_s=60, first_delay_s=20):
    """Ogni minuto: se il calendario di Outlook è attivo, tiene vivo il lettore e importa il file quando cambia."""
    stop = threading.Event()

    def loop():
        if stop.wait(first_delay_s):
            return
        data_dir = Path(db_path).parent
        while True:
            try:
                conn = connect(db_path)
                try:
                    s = ops.get_settings(conn)
                    if s["outlook_enabled"] and os.name == "nt":
                        if not reader_status(data_dir)["alive"]:
                            install_reader(data_dir, s)
                        if not _lock.locked():
                            import_file(conn, data_dir)
                finally:
                    conn.close()
            except ValidationError as e:
                log.warning("Calendario di Outlook: %s", e)
            except Exception:
                log.exception("Errore nella lettura del calendario di Outlook")
            if stop.wait(interval_s):
                return

    thread = threading.Thread(target=loop, name="outlook", daemon=True)
    thread.stop = stop
    thread.start()
    return thread
