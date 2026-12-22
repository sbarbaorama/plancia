"""Server HTTP di Plancia: API JSON + file dell'interfaccia (PWA). Solo libreria standard.

Risponde solo a questo PC (127.0.0.1): un solo utente, nessun login.
"""
import argparse
import json
import logging
import mimetypes
import os
import re
import socket
import sqlite3
import sys
import threading
from datetime import date, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import attachments, auth, avvio, backup, crud, esterni, giorni, importer, ops, outlook, ricorrenze, rubrica, versione
from .crud import Forbidden, NotFound, ValidationError
from .db import connect, open_db
from .schema import R, public_schema

VERSION = "1.1.0"
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PORT = 8770
MAX_JSON = 60 * 1024 * 1024
MAX_UPLOAD = attachments.MAX_FILE + 1024
LOOPBACK = ("127.0.0.1", "::1", "::ffff:127.0.0.1")
log = logging.getLogger("plancia")

MIME = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8", ".webmanifest": "application/manifest+json; charset=utf-8",
    ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8",
}
CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
       "connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
GENERIC = [n for n in R if n not in ("users", "subtasks", "consultations")]


class BadRequest(Exception):
    pass


class FileResponse:
    def __init__(self, path, name, mime, inline):
        self.path, self.name, self.mime, self.inline = path, name, mime, inline


class TextResponse:
    def __init__(self, text, mime, filename=None):
        self.text, self.mime, self.filename = text, mime, filename


class Config:
    def __init__(self, db_path, web_dir, port=DEFAULT_PORT):
        self.db_path, self.web_dir, self.port = Path(db_path), Path(web_dir).resolve(), port
        self.allowed_hosts = {"127.0.0.1", "localhost", "[::1]"}


class PlanciaServer(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(cfg: Config, host="127.0.0.1"):
    conn = open_db(cfg.db_path)
    try:
        auth.ensure_local_user(conn)
        ops.move_note_commands(conn)
        attachments.purge_orphans(conn)
        attachments.flush_trash(conn)
    finally:
        conn.close()

    class Handler(DeskHandler):
        pass

    Handler.cfg = cfg
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    PlanciaServer.address_family = family
    return PlanciaServer((host, cfg.port), Handler)


# ---------------------------------------------------------------- rotte

ROUTES = []


def route(method, pattern, *, admin=False, public=False, raw=False):
    def deco(fn):
        ROUTES.append((method, re.compile(pattern), fn, admin, public, raw))
        return fn
    return deco


def _int(v):
    return crud.as_int(v, "Id")


def _date(q, key, default=None):
    v = q.get(key)
    if not v:
        return default
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise ValidationError(f"Data non valida ({key})")


@route("GET", r"/api/static-files", public=True)
def r_static_files(h, conn, q, ctx):
    """I file dell'interfaccia, che il service worker conserva per aprire l'app anche col server spento."""
    web = ROOT / "web"
    files = sorted("/" + p.relative_to(web).as_posix() for p in web.rglob("*")
                   if p.is_file() and p.name != "sw.js" and p.suffix.lower() in MIME and not p.name.startswith("."))
    return {"files": ["/", *files]}


@route("GET", r"/api/session", public=True)
def r_session(h, conn, q, ctx):
    return {"mode": "personale", "user": auth.public_user(dict(conn.execute("SELECT * FROM users WHERE id = 1").fetchone())),
            "version": VERSION, "installed": versione.installed(ROOT, h.cfg.db_path.parent)}


# versione e aggiornamenti
@route("GET", r"/api/update/check")
def r_update_check(h, conn, q, ctx):
    return versione.check(ROOT, h.cfg.db_path.parent, refresh=q.get("refresh") == "1")


@route("POST", r"/api/update/run")
def r_update_run(h, conn, q, ctx):
    return versione.run_update(ROOT, h.cfg.db_path.parent)


@route("GET", r"/api/update/log")
def r_update_log(h, conn, q, ctx):
    return {"log": versione.update_log(h.cfg.db_path.parent)}


@route("GET", r"/api/schema")
def r_schema(h, conn, q, ctx):
    return public_schema()


@route("GET", r"/api/settings")
def r_settings(h, conn, q, ctx):
    s = ops.get_settings(conn)
    s["backup_dir_effective"] = str(backup.backup_dir(conn))
    for k in ops.SECRET_SETTINGS:
        s.pop(k, None)
    s["encryption_available"] = backup.cifratura.available()
    s["outlook_available"] = os.name == "nt"
    s["outlook_reader"] = outlook.reader_status(h.cfg.db_path.parent)
    return s


@route("GET", r"/api/prefs/home")
def r_home_get(h, conn, q, ctx):
    return ops.get_home_layout(conn, ctx)


@route("PUT", r"/api/prefs/home")
def r_home_put(h, conn, q, ctx):
    return ops.put_home_layout(conn, h.body(), ctx)


@route("DELETE", r"/api/prefs/home")
def r_home_reset(h, conn, q, ctx):
    return ops.reset_home_layout(conn, ctx)


@route("PUT", r"/api/settings", admin=True)
def r_settings_put(h, conn, q, ctx):
    body = h.body()
    ops.put_settings(conn, body)
    if os.name == "nt" and isinstance(body, dict) and any(k in body for k in ("outlook_enabled", "outlook_days_ahead", "outlook_folders")):
        # calendario di Outlook: il lettore parte con il desktop (avvio automatico) e si ferma quando lo si disattiva
        s = ops.get_settings(conn)
        if str(s.get("outlook_enabled")) in ("1", "True"):
            outlook.install_reader(h.cfg.db_path.parent, s)
        else:
            outlook.remove_reader(h.cfg.db_path.parent)
    return r_settings(h, conn, q, ctx)


@route("GET", r"/api/dashboard")
def r_dashboard(h, conn, q, ctx):
    d = ops.dashboard(conn, date.today(), ctx)
    t = date.today().isoformat()
    # appuntamenti di Outlook di oggi (quelli diventati consulenze ci sono già come consulenze)
    d["outlook_today"] = [e for e in outlook.events_between(conn, t, t, ctx) if not e["consultation_id"] and not e["cancelled"]] \
        if ops.get_settings(conn)["outlook_enabled"] else []
    return d


@route("GET", r"/api/plan")
def r_plan(h, conn, q, ctx):
    return ops.plan_day(conn, _date(q, "date", date.today()), ctx)


@route("PUT", r"/api/plan")
def r_plan_put(h, conn, q, ctx):
    b = h.body()
    return ops.set_plan(conn, _date(b, "date", date.today()), b.get("ids"), ctx)


@route("POST", r"/api/plan/close")
def r_plan_close(h, conn, q, ctx):
    return ops.close_day(conn, _date(h.body(), "date", date.today()), ctx)


@route("POST", r"/api/tasks/(\d+)/unplan")
def r_unplan(h, conn, q, ctx, tid):
    return ops.unplan(conn, _int(tid), ctx)


@route("GET", r"/api/tasks/(\d+)/subtasks")
def r_sub_get(h, conn, q, ctx, tid):
    crud.get_item(conn, "tasks", tid, ctx)
    return ops.list_subtasks(conn, _int(tid))


@route("PUT", r"/api/tasks/(\d+)/subtasks")
def r_sub_put(h, conn, q, ctx, tid):
    return ops.set_subtasks(conn, _int(tid), h.body().get("subtasks"), ctx)


@route("GET", r"/api/tasks/(\d+)/history")
def r_history(h, conn, q, ctx, tid):
    return ops.task_history(conn, _int(tid), ctx)


@route("GET", r"/api/meetings/series")
def r_series(h, conn, q, ctx):
    return ops.series_list(conn)


@route("GET", r"/api/meetings/(\d+)/actions")
def r_actions(h, conn, q, ctx, mid):
    crud.get_item(conn, "meetings", mid, ctx)
    return crud.list_items(conn, "tasks", {"meeting_id": mid}, ctx)


@route("PUT", r"/api/meetings/(\d+)/actions")
def r_actions_put(h, conn, q, ctx, mid):
    return ops.set_actions(conn, _int(mid), h.body().get("actions"), ctx)


@route("GET", r"/api/meetings/(\d+)/carried")
def r_carried(h, conn, q, ctx, mid):
    return ops.carried_actions(conn, _int(mid), ctx)


@route("POST", r"/api/deadlines/(\d+)/complete")
def r_deadline_done(h, conn, q, ctx, did):
    b = h.body()
    return ops.complete_deadline(conn, _int(did), _date(b, "done_date", date.today()), ctx)


@route("POST", r"/api/waiting_items/(\d+)/follow_up")
def r_follow_up(h, conn, q, ctx, wid):
    return ops.follow_up(conn, _int(wid), ctx)


@route("POST", r"/api/inbox_items/(\d+)/convert")
def r_convert(h, conn, q, ctx, iid):
    return ops.convert_inbox(conn, _int(iid), h.body().get("type"), ctx)


@route("POST", r"/api/checklist_templates/(\d+)/start")
def r_cl_start(h, conn, q, ctx, tid):
    b = h.body()
    return ops.start_checklist(conn, _int(tid), b.get("customer_id"), b.get("change_id"), ctx)


@route("PUT", r"/api/checklist_runs/(\d+)/steps/(\d+)")
def r_cl_step(h, conn, q, ctx, rid, idx):
    b = h.body()
    if not isinstance(b.get("done"), bool):
        raise ValidationError("Indicare done: true o false")
    return ops.set_checklist_step(conn, _int(rid), _int(idx), b["done"], ctx)


# consulenze
@route("GET", r"/api/consultations")
def r_cons_list(h, conn, q, ctx):
    return crud.list_items(conn, "consultations", q, ctx)


@route("POST", r"/api/consultations")
def r_cons_create(h, conn, q, ctx):
    return ops.create_consultation(conn, h.body(), ctx), 201


@route("GET", r"/api/consultations/(\d+)")
def r_cons_get(h, conn, q, ctx, cid):
    item = crud.get_item(conn, "consultations", cid, ctx)
    item["activities"] = ops.list_subtasks(conn, item["task_id"])
    item["linked_tasks"] = ops.linked_tasks(conn, item["id"], ctx)
    return item


@route("PUT", r"/api/consultations/(\d+)")
def r_cons_put(h, conn, q, ctx, cid):
    return ops.update_consultation(conn, _int(cid), h.body(), ctx)


@route("DELETE", r"/api/consultations/(\d+)")
def r_cons_del(h, conn, q, ctx, cid):
    ops.delete_consultation(conn, _int(cid), ctx)
    return None, 204


@route("POST", r"/api/consultations/(\d+)/close")
def r_cons_close(h, conn, q, ctx, cid):
    return ops.close_consultation(conn, _int(cid), h.body().get("closing_note"), ctx)


@route("POST", r"/api/consultations/(\d+)/reopen")
def r_cons_reopen(h, conn, q, ctx, cid):
    return ops.reopen_consultation(conn, _int(cid), ctx)


@route("POST", r"/api/consultations/(\d+)/move_activities")
def r_cons_move(h, conn, q, ctx, cid):
    return ops.move_activities(conn, cid, h.body(), ctx)


@route("POST", r"/api/consultations/(\d+)/duplicate")
def r_cons_dup(h, conn, q, ctx, cid):
    return ops.duplicate_consultation(conn, _int(cid), _date(h.body(), "date_start"), ctx), 201


# calendario di Outlook classico
@route("GET", r"/api/outlook/events")
def r_outlook_events(h, conn, q, ctx):
    today = date.today()
    d_from = (_date(q, "from") or today).isoformat()
    d_to = (_date(q, "to") or today).isoformat()
    return outlook.events_between(conn, d_from, d_to, ctx)


@route("POST", r"/api/outlook/sync")
def r_outlook_sync(h, conn, q, ctx):
    return outlook.sync(conn, h.cfg.db_path.parent)


@route("POST", r"/api/outlook/import")
def r_outlook_import(h, conn, q, ctx):
    payload = h.body()
    stats = outlook.import_payload(conn, payload, None, ctx)
    outlook._save_ok(conn, payload, stats)
    return {"ok": True, **stats}


@route("POST", r"/api/outlook/events/(\d+)/consultation")
def r_outlook_cons(h, conn, q, ctx, eid):
    return outlook.create_consultation_for(conn, eid, h.body().get("template_id"), ctx), 201


@route("POST", r"/api/outlook/events/(\d+)/link")
def r_outlook_link(h, conn, q, ctx, eid):
    return outlook.link_consultation(conn, eid, h.body().get("consultation_id"))


@route("POST", r"/api/outlook/events/(\d+)/hide")
def r_outlook_hide(h, conn, q, ctx, eid):
    return outlook.hide_event(conn, eid, bool(h.body().get("series")))


@route("GET", r"/api/outlook/hidden")
def r_outlook_hidden(h, conn, q, ctx):
    return outlook.hidden_list(conn)


@route("DELETE", r"/api/outlook/hidden")
def r_outlook_unhide_all(h, conn, q, ctx):
    return outlook.unhide(conn)


@route("DELETE", r"/api/outlook/hidden/(\d+)")
def r_outlook_unhide(h, conn, q, ctx, hid):
    return outlook.unhide(conn, hid)


@route("POST", r"/api/outlook/events/(\d+)/ignore")
def r_outlook_ignore(h, conn, q, ctx, eid):
    outlook.set_ignored(conn, eid, h.body().get("ignored", True) not in (False, 0, "0"))
    return {"ok": True}


@route("POST", r"/api/consultations/from_template")
def r_cons_from_tpl(h, conn, q, ctx):
    b = h.body()
    start = _date(b, "date_start")
    end = _date(b, "date_end")
    extra = {k: b.get(k) for k in ("customer_id", "location", "hours", "order_id")}
    return ops.consultation_from_template(conn, b.get("template_id"), start.isoformat() if start else None,
                                          end.isoformat() if end else None, extra, ctx), 201


@route("POST", r"/api/consultations/(\d+)/template")
def r_cons_to_tpl(h, conn, q, ctx, cid):
    return ops.template_from_consultation(conn, _int(cid), h.body().get("name"), ctx), 201


@route("GET", r"/api/workdays")
def r_workdays(h, conn, q, ctx):
    """Giornate tra due date per un consulente, con i giorni esclusi (festività, chiusure, ferie)."""
    cid = q.get("consultant_id")
    cal = giorni.calendar_for(giorni._key(conn))
    return giorni.detail(q.get("from"), q.get("to") or q.get("from"), _int(cid) if cid else None, cal)


@route("GET", r"/api/holidays")
def r_holidays(h, conn, q, ctx):
    year = _int(q.get("year")) if q.get("year") else date.today().year
    return {"year": year, "holidays": [{"date": d, "name": n} for d, n in giorni.holidays(year).items()],
            "closures": ops.get_settings(conn)["closure_days"]}


@route("GET", r"/api/consulting")
def r_consulting(h, conn, q, ctx):
    return ops.consulting_companies(conn, None, ctx)


@route("GET", r"/api/consulting/companies/(\d+)")
def r_consulting_company(h, conn, q, ctx, cid):
    return ops.company_summary(conn, _int(cid), None, ctx)


@route("GET", r"/api/consultants/(\d+)")
def r_consultant(h, conn, q, ctx, cid):
    return ops.consultant_summary(conn, _int(cid), None, ctx)


@route("GET", r"/api/consultant_orders/(\d+)/usage")
def r_order_usage(h, conn, q, ctx, oid):
    return ops.order_usage(conn, _int(oid), None, ctx)


# ore
@route("GET", r"/api/timer")
def r_timer(h, conn, q, ctx):
    return {"timer": ops.running_timer(conn, ctx)}


@route("POST", r"/api/timer/start")
def r_timer_start(h, conn, q, ctx):
    return {"timer": ops.start_timer(conn, h.body(), ctx)}


@route("POST", r"/api/timer/stop")
def r_timer_stop(h, conn, q, ctx):
    with crud.transaction(conn):
        entry = ops.stop_timer(conn, ctx)
    return {"timer": None, "entry": entry}


@route("GET", r"/api/time/summary")
def r_time_summary(h, conn, q, ctx):
    today = date.today()
    return ops.time_summary(conn, _date(q, "from", today.replace(day=1)), _date(q, "to", today), ctx, q.get("user", "me"))


@route("GET", r"/api/time/export\.csv")
def r_time_csv(h, conn, q, ctx):
    today = date.today()
    start, end = _date(q, "from", today.replace(day=1)), _date(q, "to", today)
    return TextResponse(ops.time_csv(conn, start, end, ctx, q.get("user", "me")), "text/csv; charset=utf-8",
                        f"ore_{start.isoformat()}_{end.isoformat()}.csv")


# meteo e notizie (pagina Oggi)
@route("GET", r"/api/weather")
def r_weather(h, conn, q, ctx):
    try:
        return esterni.weather(ops.get_settings(conn).get("weather_place"), refresh=q.get("refresh") == "1")
    except ValidationError:
        raise
    except Exception as e:
        return {"error": f"Meteo non raggiungibile ({e.__class__.__name__}). Controlla la connessione a internet."}


@route("GET", r"/api/weather/places")
def r_weather_places(h, conn, q, ctx):
    try:
        return esterni.search_places(q.get("q"))
    except Exception:
        raise ValidationError("Ricerca della località non riuscita: controlla la connessione a internet")


@route("GET", r"/api/news")
def r_news(h, conn, q, ctx):
    s = ops.get_settings(conn)
    return esterni.news(s.get("news_topics") or [], s.get("news_feeds") or [], refresh=q.get("refresh") == "1")


# appuntamenti ricorrenti
@route("PUT", r"/api/events/(\d+)/recurring")
def r_event_recurring_update(h, conn, q, ctx, eid):
    b = h.body()
    return ricorrenze.update(conn, eid, b.get("data") or {}, b.get("scope", "this"), ctx)


@route("DELETE", r"/api/events/(\d+)/recurring")
def r_event_recurring_delete(h, conn, q, ctx, eid):
    return ricorrenze.delete(conn, eid, q.get("scope", "this"), ctx)


# rubrica e aziende
@route("GET", r"/api/contacts/export\.csv")
def r_contacts_csv(h, conn, q, ctx):
    return TextResponse(rubrica.export_csv(conn, ctx), "text/csv; charset=utf-8", "contatti.csv")


@route("GET", r"/api/contacts/export\.vcf")
def r_contacts_vcf(h, conn, q, ctx):
    return TextResponse(rubrica.export_vcf(conn, ctx), "text/vcard; charset=utf-8", "contatti.vcf")


@route("POST", r"/api/contacts/import_vcf")
def r_contacts_import(h, conn, q, ctx):
    return rubrica.import_vcf(conn, h.body().get("content"), ctx)


@route("POST", r"/api/companies/(\d+)/merge")
def r_company_merge(h, conn, q, ctx, cid):
    return crud.merge_companies(conn, cid, h.body().get("into_id"))


# modifiche, clienti, riepilogo, ricerca
@route("GET", r"/api/changes/calendar")
def r_change_cal(h, conn, q, ctx):
    today = date.today()
    start = _date(q, "from", today - timedelta(days=today.weekday()))
    return ops.change_calendar(conn, start, _date(q, "to", start + timedelta(days=13)), q.get("customer_id") or None, ctx)


@route("GET", r"/api/changes/check")
def r_change_check(h, conn, q, ctx):
    return ops.freeze_conflicts(conn, q.get("customer_id") or None, q.get("planned_at"))


@route("GET", r"/api/customers/(\d+)/cockpit")
def r_cockpit(h, conn, q, ctx, cid):
    return ops.customer_cockpit(conn, _int(cid), date.today(), ctx)


@route("GET", r"/api/report")
def r_report(h, conn, q, ctx):
    today = date.today()
    start = _date(q, "from", today - timedelta(days=today.weekday()))
    return ops.weekly_report(conn, start, _date(q, "to", start + timedelta(days=6)), q.get("customer_id") or None, ctx)


@route("GET", r"/api/search")
def r_search(h, conn, q, ctx):
    return ops.search(conn, q.get("q", ""), ctx, limit=min(20, int(q.get("limit") or 8)))


@route("GET", r"/api/reminders")
def r_reminders(h, conn, q, ctx):
    return ops.reminders(conn, datetime.now(), ctx)



@route("GET", r"/api/attachments")
def r_att_list(h, conn, q, ctx):
    return attachments.list_for(conn, q.get("entity_type"), q.get("entity_id"), ctx)


@route("POST", r"/api/attachments/link")
def r_att_link(h, conn, q, ctx):
    b = h.body()
    return attachments.add_link(conn, b.get("entity_type"), b.get("entity_id"), b.get("url"), b.get("name"), ctx), 201


@route("POST", r"/api/attachments/upload", raw=True)
def r_att_upload(h, conn, q, ctx):
    data = h.raw_body(MAX_UPLOAD)
    return attachments.add_file(conn, q.get("entity_type"), q.get("entity_id"), q.get("name"), data, ctx), 201


@route("GET", r"/api/attachments/(\d+)/file")
def r_att_file(h, conn, q, ctx, aid):
    att = attachments.get(conn, aid, ctx)
    if att["kind"] != "file":
        raise NotFound("Questo allegato è un link")
    path = attachments.file_path(conn, att)
    if path is None or not path.is_file():
        raise NotFound("File non presente su questo PC")
    ext = path.suffix.lstrip(".").lower()
    return FileResponse(path, att["name"], attachments.MIME.get(ext, "application/octet-stream"), ext in attachments.INLINE_EXT)


@route("DELETE", r"/api/attachments/(\d+)")
def r_att_del(h, conn, q, ctx, aid):
    attachments.delete(conn, aid, ctx)
    return None, 204


# import/export
@route("POST", r"/api/import/parse")
def r_parse(h, conn, q, ctx):
    b = h.body()
    try:
        return importer.parse(b.get("kind"), b.get("content"), b.get("content_b64"))
    except importer.ImportError_ as e:
        raise ValidationError(str(e))


@route("GET", r"/api/export", admin=True)
def r_export(h, conn, q, ctx):
    return TextResponse(json.dumps(backup.export_data(conn), ensure_ascii=False, indent=1), "application/json; charset=utf-8",
                        f"plancia_{date.today().isoformat()}.json")


@route("POST", r"/api/import", admin=True)
def r_import(h, conn, q, ctx):
    data = h.body(MAX_JSON)
    safety = backup.ensure_daily_backup(conn, date.today(), force=True)
    if safety["error"]:
        raise ValidationError(f"Import annullato: il backup preliminare non è riuscito ({safety['error']})")
    return {"counts": backup.import_data(conn, data)}


@route("GET", r"/api/backups")
def r_backups(h, conn, q, ctx):
    return backup.list_backups(conn)


@route("POST", r"/api/backups/verify")
def r_backup_verify(h, conn, q, ctx):
    b = h.body()
    return backup.verify_backup(conn, b.get("name"), b.get("password") or None)


@route("POST", r"/api/backups/restore")
def r_backup_restore(h, conn, q, ctx):
    b = h.body()
    return backup.restore_backup(conn, h.cfg.db_path, b.get("name"), b.get("password") or None)


@route("POST", r"/api/backups/encryption")
def r_backup_encryption(h, conn, q, ctx):
    b = h.body()
    return backup.set_encryption(conn, b.get("password"), bool(b.get("enabled", True)))


@route("POST", r"/api/backups/delete_plain")
def r_backup_delete_plain(h, conn, q, ctx):
    return {"deleted": backup.delete_plain_backups(conn)}


@route("POST", r"/api/backup", admin=True)
def r_backup(h, conn, q, ctx):
    result = backup.ensure_daily_backup(conn, date.today(), force=True)
    if result["error"]:
        raise ValidationError(f"Backup non riuscito: {result['error']}")
    return result


# risorse generiche (in fondo: le rotte specifiche hanno la precedenza)
_RES = "(" + "|".join(GENERIC) + ")"


@route("GET", rf"/api/{_RES}")
def r_list(h, conn, q, ctx, res):
    return crud.list_items(conn, res, q, ctx)


def _with_freezes(conn, res, item):
    if res == "changes" and item.get("outcome") == "pianificata":
        item["freezes"] = ops.freeze_conflicts(conn, item.get("customer_id"), item.get("planned_at"))
    return item


@route("POST", rf"/api/{_RES}")
def r_create(h, conn, q, ctx, res):
    return _with_freezes(conn, res, crud.create_item(conn, res, h.body(), ctx)), 201


@route("GET", rf"/api/{_RES}/(\d+)")
def r_get(h, conn, q, ctx, res, iid):
    return _with_freezes(conn, res, crud.get_item(conn, res, iid, ctx))


@route("PUT", rf"/api/{_RES}/(\d+)")
def r_update(h, conn, q, ctx, res, iid):
    return _with_freezes(conn, res, crud.update_item(conn, res, iid, h.body(), ctx))


@route("DELETE", rf"/api/{_RES}/(\d+)")
def r_delete(h, conn, q, ctx, res, iid):
    crud.delete_item(conn, res, iid, ctx)
    return None, 204


# ---------------------------------------------------------------- gestore HTTP

class DeskHandler(BaseHTTPRequestHandler):
    cfg: Config
    server_version = "Plancia"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_DELETE(self):
        self._handle("DELETE")

    def log_message(self, fmt, *args):
        log.debug("%s - %s", self.address_string(), fmt % args)

    # ------------------------------------------------------------ utilità
    def is_loopback(self):
        return self.client_address[0] in LOOPBACK

    def _read(self, limit):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise BadRequest("Content-Length non valido")
        if length < 0 or length > limit:
            raise BadRequest("Richiesta troppo grande")
        self._consumed = True
        return self.rfile.read(length) if length else b""

    def body(self, limit=2 * 1024 * 1024):
        if self._body_cache is None:
            raw = self._read(limit)
            if not raw:
                self._body_cache = {}
            else:
                try:
                    self._body_cache = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    raise BadRequest("JSON non valido")
            if not isinstance(self._body_cache, dict):
                raise BadRequest("JSON non valido: serve un oggetto")
        return self._body_cache

    def raw_body(self, limit):
        return self._read(limit)

    # ------------------------------------------------------------ protezione
    def _refuse(self, raw_route):
        host = (self.headers.get("Host") or "").strip().lower()
        hostname = host.split("]")[0] + "]" if host.startswith("[") else host.rsplit(":", 1)[0]
        if hostname not in self.cfg.allowed_hosts:
            return HTTPStatus.FORBIDDEN, "Richiesta non consentita (indirizzo del server non autorizzato)"
        if self.command in ("GET", "HEAD"):
            return None
        origin = self.headers.get("Origin")
        if origin is not None and origin != "null":
            p = urlparse(origin)
            expected = ("http", host)
            if (p.scheme, p.netloc.lower()) != expected:
                return HTTPStatus.FORBIDDEN, "Richiesta non consentita: arriva da un altro sito"
        elif origin == "null":
            return HTTPStatus.FORBIDDEN, "Richiesta non consentita"
        if (self.headers.get("Sec-Fetch-Site") or "").lower() == "cross-site":
            return HTTPStatus.FORBIDDEN, "Richiesta non consentita: arriva da un altro sito"
        # Un'intestazione personalizzata non può essere inviata da un altro sito senza un permesso CORS
        # (che il server non concede mai): blocca le richieste falsificate.
        if self.headers.get("X-Plancia") != "1":
            return HTTPStatus.FORBIDDEN, "Richiesta non consentita"
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        length = self.headers.get("Content-Length") or "0"
        if length != "0":
            if raw_route and ctype != "application/octet-stream":
                return HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Formato non supportato"
            if not raw_route and ctype != "application/json":
                return HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Formato non supportato: serve JSON"
        return None

    # ------------------------------------------------------------ smistamento
    def _handle(self, method):
        self._extra_headers = []
        self._body_cache = None
        self._consumed = False
        url = urlparse(self.path)
        if url.path.startswith("/api/"):
            self._api(method, url)
        elif method == "GET":
            refusal = self._refuse(False)
            if refusal:
                self._json(refusal[0], {"error": refusal[1]})
            else:
                self._static(url.path)
        else:
            self._json(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "Metodo non consentito"})

    def _api(self, method, url):
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        conn = None
        try:
            for m, pattern, fn, admin, public, raw in ROUTES:
                if m != method:
                    continue
                match = pattern.fullmatch(url.path)
                if not match:
                    continue
                refusal = self._refuse(raw)
                if refusal:
                    # svuota il corpo per mantenere valida la connessione
                    self._json(refusal[0], {"error": refusal[1]})
                    return
                conn = connect(self.cfg.db_path)
                result = fn(self, conn, query, crud.LOCAL, *match.groups())
                status = HTTPStatus.OK
                if isinstance(result, tuple):
                    result, status = result
                if method != "GET":
                    self._flush_trash(conn)
                if isinstance(result, FileResponse):
                    self._file(result)
                elif isinstance(result, TextResponse):
                    self._text(result)
                else:
                    self._json(status, result)
                return
            raise NotFound("Risorsa non trovata")
        except (ValidationError, BadRequest) as e:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
        except Forbidden as e:
            self._json(HTTPStatus.FORBIDDEN, {"error": str(e) or "Non consentito"})
        except NotFound as e:
            self._json(HTTPStatus.NOT_FOUND, {"error": str(e) or "Non trovato"})
        except sqlite3.IntegrityError as e:
            log.warning("Vincolo non rispettato su %s %s: %s", method, url.path, e)
            self._json(HTTPStatus.BAD_REQUEST, {"error": "Dati non validi: manca un campo obbligatorio o un riferimento"})
        except Exception:
            log.exception("Errore su %s %s", method, url.path)
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Errore interno"})
        finally:
            if conn is not None:
                conn.close()

    @staticmethod
    def _flush_trash(conn):
        try:
            attachments.flush_trash(conn)
        except Exception:
            log.exception("Pulizia dei file allegati non riuscita")

    # ------------------------------------------------------------ risposte
    def _send(self, status, ctype, data, headers=()):
        self.send_response(status)
        if ctype:
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if not self._consumed and (self.headers.get("Content-Length") or "0") != "0" and not self.close_connection:
            # corpo non letto (richiesta rifiutata prima): si chiude la connessione per non confondere la successiva
            headers = list(headers) + [("Connection", "close")]
            self.close_connection = True
        for k, v in list(headers) + self._extra_headers:
            self.send_header(k, v)
        self.end_headers()
        if data and self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, status, payload):
        data = b"" if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = [("Cache-Control", "no-store")]
        self._send(status, "application/json; charset=utf-8" if payload is not None else None, data, headers)

    def _text(self, resp):
        headers = [("Cache-Control", "no-store")]
        if resp.filename:
            headers.append(("Content-Disposition", f'attachment; filename="{resp.filename}"'))
        self._send(HTTPStatus.OK, resp.mime, resp.text.encode("utf-8"), headers)

    def _file(self, resp):
        data = resp.path.read_bytes()
        ascii_name = "".join(c for c in resp.name if 32 <= ord(c) < 127 and c not in '"\\') or "allegato"
        disp = "inline" if resp.inline else "attachment"
        self._send(HTTPStatus.OK, resp.mime if resp.inline else "application/octet-stream", data, [
            ("Content-Disposition", f"{disp}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(resp.name, safe='')}"),
            ("Cache-Control", "no-store"), ("Content-Security-Policy", "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"),
        ])

    def _static(self, raw_path):
        path = unquote(raw_path).replace("\\", "/")
        if path in ("", "/"):
            path = "/index.html"
        target = (self.cfg.web_dir / path.lstrip("/")).resolve()
        if not target.is_relative_to(self.cfg.web_dir) or not target.is_file():
            self._json(HTTPStatus.NOT_FOUND, {"error": "Non trovato"})
            return
        ctype = MIME.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        headers = [("Cache-Control", "no-cache"), ("Content-Security-Policy", CSP), ("X-Frame-Options", "DENY")]
        if target.name == "sw.js":
            headers.append(("Service-Worker-Allowed", "/"))
        self._send(HTTPStatus.OK, ctype, target.read_bytes(), headers)


# ---------------------------------------------------------------- avvio

def start_backup_thread(db_path, interval_s=3600):
    stop = threading.Event()

    def loop():
        while True:
            try:
                conn = connect(db_path)
                try:
                    backup.ensure_daily_backup(conn, date.today())
                finally:
                    conn.close()
            except Exception:
                log.exception("Errore nel controllo del backup")
            if stop.wait(interval_s):
                return

    thread = threading.Thread(target=loop, name="backup", daemon=True)
    thread.stop = stop
    thread.start()
    return thread


def _setup_logging(log_file):
    handlers = [logging.StreamHandler(sys.stderr)] if sys.stderr else []
    if log_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers, force=True)


def main(argv=None):
    p = argparse.ArgumentParser(description="Plancia - server")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--db", default=str(ROOT / "data" / "plancia.db"))
    p.add_argument("--no-log-file", action="store_true")
    p.add_argument("--auto", action="store_true", help="avvio dall'attività pianificata: rispetta il fermo chiesto con install.ps1 -Stop")
    args = p.parse_args(argv)
    db_path = Path(args.db)
    _setup_logging(None if args.no_log_file else db_path.parent / "server.log")
    if args.auto and avvio.stopped_by_user(db_path.parent):
        log.info("Plancia è stata fermata con install.ps1 -Stop: non si riavvia da sola fino al prossimo riavvio del PC")
        raise SystemExit(0)
    if not args.auto:
        avvio.clear_stop(db_path.parent)  # un avvio a mano toglie il fermo
    cfg = Config(db_path, ROOT / "web", port=args.port)
    try:
        server = make_server(cfg)
    except OSError:
        log.warning("Plancia già in esecuzione sulla porta %s (oppure porta occupata)", args.port)
        raise SystemExit(0)
    start_backup_thread(db_path)
    outlook.start_thread(db_path, connect)
    log.info("Plancia %s avviata su http://127.0.0.1:%s", VERSION, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
