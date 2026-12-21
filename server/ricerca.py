"""Ricerca a testo pieno (SQLite FTS5): veloce, senza accenti né maiuscole, per parole e inizi di parola,
con i risultati in ordine di pertinenza e le parole trovate evidenziate.

L'indice `search_fts` si aggiorna da solo: dei trigger segnano in `search_dirty` le schede cambiate e la
ricerca, prima di cercare, rifà solo quelle. Se SQLite non ha FTS5 si torna alla ricerca semplice (LIKE).
"""
import html
import logging
import re
import sqlite3

from . import crud
from .schema import R

log = logging.getLogger("plancia.ricerca")
INDEX_VERSION = "3"  # 3: ordini ricreati con la società (migrazione 011)
# numero fisso per tipo: rowid = numero * 1e9 + id (così si toglie una scheda dall'indice senza cercarla)
KINDS = {
    "tasks": 1, "events": 2, "meetings": 3, "projects": 4, "customers": 5, "contacts": 6, "changes": 7,
    "deadlines": 8, "waiting_items": 9, "consultations": 10, "sticky_notes": 11, "procedures": 12,
    "inbox_items": 13, "checklist_templates": 14, "change_freezes": 15, "time_entries": 16, "attachments": 17,
    "companies": 18, "consultant_orders": 19, "consultation_templates": 20,
}
STEP = 1_000_000_000
EXTRA_KEYS = ("customer_code", "customer_name", "project_name", "consultant_name", "consultant_company", "company", "company_name", "contact_name")
CLOSED = {"chiuso", "chiusa", "fatta", "annullata", "annullato", "ricevuto"}
# marcatori delle parole trovate (l'interfaccia li trasforma in <mark>)
MARK_ON, MARK_OFF = "\x02", "\x03"
TAG_RE = re.compile(r"<[^>]+>")
WORD_RE = re.compile(r"\w+", re.UNICODE)

_fts_ok = None


def fts_available() -> bool:
    global _fts_ok
    if _fts_ok is None:
        try:
            c = sqlite3.connect(":memory:")
            c.execute("CREATE VIRTUAL TABLE t USING fts5(a)")
            c.close()
            _fts_ok = True
        except sqlite3.Error:
            _fts_ok = False
    return _fts_ok


def _plain(value) -> str:
    if value is None:
        return ""
    text = str(value)
    if "<" in text:
        text = html.unescape(TAG_RE.sub(" ", text))
    return " ".join(text.split())


def _sources():
    """Tipo → (tabella, alias) delle schede indicizzate."""
    out = {name: (R[name].table, R[name].alias) for name in KINDS if name in R and R[name].search}
    out["attachments"] = ("attachments", None)
    return out


def _triggers():
    stmts = []
    for name, (table, _) in _sources().items():
        for when, ref in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
            body = f"INSERT OR IGNORE INTO search_dirty(kind, ref_id) VALUES ('{name}', {ref}.id);"
            if name in ("customers", "projects", "companies") and when != "INSERT":
                body = "INSERT OR IGNORE INTO search_dirty(kind, ref_id) VALUES ('*', 0);"  # nomi usati da altre schede
            if name == "tasks":
                body += f" INSERT OR IGNORE INTO search_dirty(kind, ref_id) SELECT 'consultations', id FROM consultations WHERE task_id = {ref}.id;"
            if name == "contacts" and when != "INSERT":
                body += f" INSERT OR IGNORE INTO search_dirty(kind, ref_id) SELECT 'consultations', id FROM consultations WHERE consultant_id = {ref}.id;"
            stmts.append(f"CREATE TRIGGER IF NOT EXISTS search_{table}_{when.lower()} AFTER {when} ON {table} BEGIN {body} END")
    for when, ref in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
        stmts.append(f"CREATE TRIGGER IF NOT EXISTS search_subtasks_{when.lower()} AFTER {when} ON subtasks BEGIN "
                     f"INSERT OR IGNORE INTO search_dirty(kind, ref_id) VALUES ('tasks', {ref}.task_id); END")
    return stmts


def ensure(conn) -> bool:
    """Crea indice e trigger se mancano (anche dopo un ripristino da un backup vecchio). False senza FTS5."""
    if not fts_available():
        return False
    have = conn.execute("SELECT value FROM settings WHERE key = 'search_index'").fetchone()
    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'search_fts'").fetchone()
    if exists and have and have[0] == INDEX_VERSION:
        return True
    with crud.transaction(conn):
        conn.execute("DROP TABLE IF EXISTS search_fts")
        conn.execute("CREATE VIRTUAL TABLE search_fts USING fts5(title, body, extra, "
                     "tokenize = 'unicode61 remove_diacritics 2')")
        conn.execute("CREATE TABLE IF NOT EXISTS search_dirty (kind TEXT NOT NULL, ref_id INTEGER NOT NULL, PRIMARY KEY (kind, ref_id))")
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'search\\_%' ESCAPE '\\'").fetchall():
            conn.execute(f"DROP TRIGGER [{row[0]}]")
        for stmt in _triggers():
            conn.execute(stmt)
        conn.execute("DELETE FROM search_dirty")
        conn.execute("INSERT INTO search_dirty(kind, ref_id) VALUES ('*', 0)")
        conn.execute("INSERT INTO settings(key, value) VALUES ('search_index', ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (INDEX_VERSION,))
    return True


def _docs(conn, name, ids=None):
    """Testi da indicizzare per le schede `ids` del tipo `name` (tutte se ids è None)."""
    if name == "attachments":
        sql = "SELECT id, name, url FROM attachments"
        if ids is not None:
            sql += f" WHERE id IN ({','.join('?' * len(ids))})"
        return [(r["id"], _plain(r["name"]), _plain(r["url"]), "") for r in conn.execute(sql, list(ids or []))]
    res = R[name]
    sql = res.select
    params = []
    if ids is not None:
        sql += f" WHERE {res.alias}.id IN ({','.join('?' * len(ids))})"
        params = list(ids)
    rows = [crud.row_dict(res, r) for r in conn.execute(sql, params)]
    subs = {}
    if name == "tasks" and rows:
        task_ids = [r["id"] for r in rows]
        for i in range(0, len(task_ids), 500):
            part = task_ids[i:i + 500]
            for s in conn.execute(f"SELECT task_id, title, outcome FROM subtasks WHERE task_id IN ({','.join('?' * len(part))})", part):
                subs.setdefault(s["task_id"], []).append(f"{s['title'] or ''} {s['outcome'] or ''}")
    out = []
    for r in rows:
        cols = list(res.search)
        title_col = next((c for c in ("title", "name", "text", "location", "note") if c in r), cols[0])
        title = _plain(r.get(title_col))
        body = " · ".join(x for x in (_plain(r.get(c)) for c in cols if c != title_col) if x)
        if subs.get(r["id"]):
            body = " · ".join(x for x in (body, _plain(" ".join(subs[r["id"]]))) if x)
        extra = " ".join(_plain(r.get(k)) for k in EXTRA_KEYS if r.get(k))
        out.append((r["id"], title, body, extra))
    return out


def refresh(conn):
    """Aggiorna l'indice con le schede cambiate dall'ultima ricerca."""
    dirty = conn.execute("SELECT kind, ref_id FROM search_dirty").fetchall()
    if not dirty:
        return
    full = any(k == "*" for k, _ in dirty)
    by_kind = {}
    for k, i in dirty:
        if k in KINDS:
            by_kind.setdefault(k, set()).add(i)
    with crud.transaction(conn):
        if full:
            conn.execute("DELETE FROM search_fts")
            for name in _sources():
                conn.executemany("INSERT INTO search_fts(rowid, title, body, extra) VALUES (?, ?, ?, ?)",
                                 [(KINDS[name] * STEP + d[0], *d[1:]) for d in _docs(conn, name)])
        else:
            for name, ids in by_kind.items():
                ids = sorted(ids)
                conn.executemany("DELETE FROM search_fts WHERE rowid = ?", [(KINDS[name] * STEP + i,) for i in ids])
                for j in range(0, len(ids), 500):
                    conn.executemany("INSERT INTO search_fts(rowid, title, body, extra) VALUES (?, ?, ?, ?)",
                                     [(KINDS[name] * STEP + d[0], *d[1:]) for d in _docs(conn, name, ids[j:j + 500])])
        conn.execute("DELETE FROM search_dirty")


def fts_query(q: str) -> str:
    """'Cvm backup!' → '"cvm"* AND "backup"*' (le parole devono esserci tutte, anche solo l'inizio)."""
    words = WORD_RE.findall(q or "")
    return " AND ".join(f'"{w}"*' for w in words)


def search(conn, q, ctx=crud.LOCAL, limit=8):
    """Risultati per tipo, in ordine di pertinenza (il tipo col risultato migliore per primo).
    Ogni scheda ha `_hit`: titolo con le parole evidenziate e, se la parola è nel testo, un estratto."""
    q = (q or "").strip()
    if len(q) < 2 or not ensure(conn):
        return None
    refresh(conn)
    match = fts_query(q)
    if not match:
        return {}
    rows = conn.execute(
        "SELECT rowid, bm25(search_fts, 10.0, 2.0, 4.0) AS score, "
        f"highlight(search_fts, 0, '{MARK_ON}', '{MARK_OFF}') AS t, "
        f"snippet(search_fts, 1, '{MARK_ON}', '{MARK_OFF}', '…', 14) AS b, "
        f"snippet(search_fts, 2, '{MARK_ON}', '{MARK_OFF}', '…', 8) AS x "
        "FROM search_fts WHERE search_fts MATCH ? ORDER BY score LIMIT 600", (match,)).fetchall()
    names = {v: k for k, v in KINDS.items()}
    hits = {}
    for r in rows:
        name = names.get(r["rowid"] // STEP)
        if not name:
            continue
        snip = r["b"] if MARK_ON in (r["b"] or "") else (r["x"] if MARK_ON in (r["x"] or "") and MARK_ON not in (r["t"] or "") else "")
        hits.setdefault(name, []).append({"id": r["rowid"] % STEP, "score": r["score"], "title": r["t"], "snippet": snip})
    out = []
    for name, found in hits.items():
        found = found[:max(limit * 3, 30)]
        by_id = {f["id"]: f for f in found}
        if name == "attachments":
            recs = [dict(x) for x in conn.execute(
                f"SELECT id, entity_type, entity_id, kind, name, url, created_at FROM attachments WHERE id IN ({','.join('?' * len(by_id))})",
                list(by_id))]
        else:
            res = R[name]
            sql = f"{res.select} WHERE {res.alias}.id IN ({','.join('?' * len(by_id))})"
            params = list(by_id)
            vis, vp = crud.visibility_clause(res, ctx)
            if vis:
                sql += f" AND {vis}"
                params += vp
            recs = [crud.row_dict(res, x) for x in conn.execute(sql, params)]
        for rec in recs:
            f = by_id[rec["id"]]
            score = f["score"]  # bm25: più è basso, meglio è
            if str(rec.get("status") or "") in CLOSED or rec.get("archived"):
                score *= 0.6  # le cose chiuse o archiviate dopo quelle aperte
            rec["_hit"] = {"title": f["title"], "snippet": f["snippet"], "score": round(score, 4)}
        recs.sort(key=lambda x: x["_hit"]["score"])
        if recs:
            out.append((name, recs[:limit]))
    out.sort(key=lambda kv: kv[1][0]["_hit"]["score"])
    return dict(out)
