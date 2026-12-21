"""Export/import JSON e backup giornaliero su file."""
import json
import logging
import re
import shutil
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from . import attachments, cifratura, crud, ops
from .db import migrate
from .crud import ValidationError, now_iso
from .schema import R, TABLE_ORDER

ROOT = Path(__file__).resolve().parent.parent
EXPORT_VERSION = 1
FILE_RE = re.compile(r"^plancia_(\d{4}-\d{2}-\d{2})\.(db|json)(\.enc)?$")
# backup elencati e ripristinabili: giornalieri e «prima del ripristino»
DB_RE = re.compile(r"^plancia_(\d{4}-\d{2}-\d{2})(?:_prima-del-ripristino_(\d{4}))?\.db(\.enc)?$")
PLAIN_MIRROR, ENC_MIRROR = "allegati", "allegati-cifrati"
# Tabelle esportate per intero (tutte le colonne). Gli utenti senza password: le password non escono mai dal DB.
EXTRA_TABLES = ("service_manager_customers", "activity_log", "settings")
log = logging.getLogger("plancia.backup")


def _columns(conn, table):
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def export_data(conn) -> dict:
    data = {"app": "plancia", "version": EXPORT_VERSION, "exported_at": now_iso()}
    for table in TABLE_ORDER:
        cols = [c for c in _columns(conn, table) if c != "password_hash"]
        data[table] = [dict(zip(cols, r)) for r in conn.execute(f"SELECT {', '.join(f'[{c}]' for c in cols)} FROM {table} ORDER BY id")]
    data["service_manager_customers"] = [dict(r) for r in conn.execute("SELECT * FROM service_manager_customers")]
    data["activity_log"] = [dict(r) for r in conn.execute("SELECT * FROM activity_log ORDER BY id")]
    data["settings"] = [dict(r) for r in conn.execute(
        "SELECT * FROM settings WHERE key IN ({})".format(",".join("?" * len(ops.PUBLIC_SETTINGS))), ops.PUBLIC_SETTINGS)]
    data["attachments"] = [dict(r) for r in conn.execute(f"SELECT {attachments.FIELDS} FROM attachments ORDER BY id")]
    return data


def import_data(conn, data) -> dict:
    """Sostituisce TUTTI i dati con quelli dell'export (gli utenti con password restano)."""
    if not isinstance(data, dict) or data.get("app") != "plancia":
        raise ValidationError("Il file non è un export di Plancia")
    counts = {}
    with crud.transaction(conn):
        conn.execute("PRAGMA defer_foreign_keys = ON")
        for table in ("attachments", "activity_log", "service_manager_customers", *reversed(TABLE_ORDER)):
            if table == "users":
                continue
            conn.execute(f"DELETE FROM {table}")
        for table in (*TABLE_ORDER, "service_manager_customers", "activity_log", "attachments"):
            rows = data.get(table) or []
            if not isinstance(rows, list):
                raise ValidationError(f"Export non valido: {table}")
            cols = set(_columns(conn, table))
            n = 0
            for row in rows:
                if not isinstance(row, dict):
                    raise ValidationError(f"Export non valido: {table}")
                rec = {k: v for k, v in row.items() if k in cols and k != "password_hash"}
                if table == "users":
                    if conn.execute("SELECT 1 FROM users WHERE id = ?", (rec.get("id"),)).fetchone():
                        continue
                if table in ("checklist_templates", "checklist_runs") and isinstance(rec.get("steps"), list):
                    rec["steps"] = json.dumps(rec["steps"], ensure_ascii=False)
                if table == "attachments" and rec.get("kind") == "file" and not attachments.STORED_RE.fullmatch(str(row.get("stored_name") or "")):
                    continue
                if table == "attachments":
                    rec["stored_name"] = row.get("stored_name")
                try:
                    crud._insert(conn, table, rec)
                except sqlite3.Error as e:
                    raise ValidationError(f"Export non valido ({table}): {e}")
                n += 1
            counts[table] = n
        crud.sync_contacts(conn)
        for row in data.get("settings") or []:
            if isinstance(row, dict) and row.get("key") in ops.PUBLIC_SETTINGS:
                conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                             (row["key"], row.get("value")))
        bad = conn.execute("PRAGMA foreign_key_check").fetchall()
        if bad:
            raise ValidationError("Export non valido: riferimenti mancanti tra i dati")
        conn.execute("DELETE FROM attachment_trash")
    return counts


def backup_dir(conn) -> Path:
    return Path(ops.get_settings(conn)["backup_dir"] or ROOT / "backups")


def _key(conn):
    """(chiave, sale) dei backup cifrati, oppure (None, None) se i backup sono in chiaro."""
    s = ops.get_settings(conn)
    if not s.get("backup_encrypted") or not s.get("backup_key"):
        return None, None
    return s["backup_key"].encode(), bytes.fromhex(s["backup_salt"])


def _write(path: Path, data: bytes, key, salt):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(cifratura.encrypt(data, key, salt) if key else data)
    tmp.replace(path)


def _snapshot(conn) -> bytes:
    """Copia coerente del database (anche mentre si usa l'app)."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / "copia.db"
        target = sqlite3.connect(tmp)
        try:
            conn.backup(target)
        finally:
            target.close()
        return tmp.read_bytes()


def run_backup(conn, folder, today, stem=None, with_json=True) -> list:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem = stem or f"plancia_{today.isoformat()}"
    key, salt = _key(conn)
    ext = ".enc" if key else ""
    db_file = folder / f"{stem}.db{ext}"
    _write(db_file, _snapshot(conn), key, salt)
    files = [db_file]
    if with_json:
        json_file = folder / f"{stem}.json{ext}"
        _write(json_file, json.dumps(export_data(conn), ensure_ascii=False, indent=1).encode("utf-8"), key, salt)
        files.append(json_file)
    if key:
        sync_attachments_encrypted(conn, folder / ENC_MIRROR, key, salt)
    else:
        sync_attachments(conn, folder / PLAIN_MIRROR)
    return files


def sync_attachments_encrypted(conn, dest, key, salt) -> dict:
    """Come sync_attachments, ma ogni file allegato è cifrato (nome originale + «.enc»)."""
    dest = Path(dest)
    source = _stored_files(attachments.files_dir(conn))
    copied = 0
    for rel, f in source.items():
        out = dest / (rel + ".enc")
        try:
            if not out.exists():
                out.parent.mkdir(parents=True, exist_ok=True)
                _write(out, f.read_bytes(), key, salt)
                copied += 1
        except OSError as e:
            log.warning("Allegato non copiato nel backup cifrato: %s (%s)", f, e)
    for (rel,) in conn.execute("SELECT stored_name FROM attachment_mirror_deletions").fetchall():
        if not conn.execute("SELECT 1 FROM attachments WHERE stored_name = ?", (rel,)).fetchone():
            (dest / (rel + ".enc")).unlink(missing_ok=True)
    return {"copied": copied}


def _stored_files(base: Path) -> dict:
    found = {}
    if base.is_dir():
        for f in base.rglob("*"):
            rel = f.relative_to(base).as_posix()
            if attachments.STORED_RE.fullmatch(rel) and f.is_file():
                found[rel] = f
    return found


def sync_attachments(conn, dest) -> dict:
    """Copia nella cartella del backup i file allegati nuovi e toglie quelli eliminati. Non duplica nulla."""
    dest = Path(dest)
    source, target = _stored_files(attachments.files_dir(conn)), _stored_files(dest)
    copied = removed = 0
    for rel, f in source.items():
        try:
            if rel not in target or target[rel].stat().st_size != f.stat().st_size:
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dest / rel)
                copied += 1
        except OSError as e:
            log.warning("Allegato non copiato nel backup: %s (%s)", f, e)
    for (rel,) in conn.execute("SELECT stored_name FROM attachment_mirror_deletions").fetchall():
        if not conn.execute("SELECT 1 FROM attachments WHERE stored_name = ?", (rel,)).fetchone() and rel in target:
            try:
                target[rel].unlink()
                removed += 1
            except OSError as e:
                log.warning("Allegato non rimosso dal backup: %s (%s)", rel, e)
                continue
        conn.execute("DELETE FROM attachment_mirror_deletions WHERE stored_name = ?", (rel,))
    return {"copied": copied, "removed": removed}


def prune(folder, retention_days, today) -> list:
    limit = today - timedelta(days=int(retention_days))
    removed = []
    folder = Path(folder)
    if not folder.is_dir():
        return removed
    for f in folder.iterdir():
        m = FILE_RE.match(f.name)
        if m:
            try:
                if date.fromisoformat(m.group(1)) < limit:
                    f.unlink()
                    removed.append(f)
            except ValueError:
                continue
    return removed


def check_backup_file(path: Path, conn=None, password=None) -> dict:
    """Controlla che il backup si apra e sia integro; restituisce quanti elementi contiene."""
    import tempfile
    data = Path(path).read_bytes()
    if cifratura.is_encrypted(data):
        key, salt = _key(conn) if conn is not None else (None, None)
        data = cifratura.decrypt(data, key=key, salt=salt, password=password)
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / "verifica.db"
        tmp.write_bytes(data)
        try:
            c = sqlite3.connect(f"file:{tmp.as_posix()}?mode=ro", uri=True)
            try:
                result = c.execute("PRAGMA integrity_check").fetchone()[0]
                counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("customers", "tasks", "meetings", "consultations", "contacts")}
            finally:
                c.close()
        except sqlite3.Error as e:
            return {"ok": False, "detail": f"il file non è un database leggibile ({e})"}
    if result != "ok":
        return {"ok": False, "detail": f"database danneggiato ({result})"}
    return {"ok": True, "detail": "integro", "counts": counts}


def list_backups(conn) -> list:
    folder = backup_dir(conn)
    out = []
    if folder.is_dir():
        for f in folder.iterdir():
            m = DB_RE.match(f.name)
            if not m or not f.is_file():
                continue
            st = f.stat()
            out.append({"name": f.name, "date": m.group(1), "safety": bool(m.group(2)), "encrypted": bool(m.group(3)),
                        "size": st.st_size, "modified": st.st_mtime})
    return sorted(out, key=lambda x: x["modified"], reverse=True)


def _backup_path(conn, name) -> Path:
    if not isinstance(name, str) or not DB_RE.match(name):
        raise ValidationError("Backup non valido")
    path = backup_dir(conn) / name
    if not path.is_file():
        raise ValidationError("Backup non trovato")
    return path


def verify_backup(conn, name, password=None) -> dict:
    return check_backup_file(_backup_path(conn, name), conn, password)


def restore_backup(conn, db_path, name, password=None) -> dict:
    """Ripristina un backup del database. Prima salva lo stato attuale («prima del ripristino»).
    Le impostazioni di questo PC (cartella e cifratura dei backup) restano quelle attuali."""
    from datetime import datetime
    path = _backup_path(conn, name)
    check = check_backup_file(path, conn, password)
    if not check["ok"]:
        raise ValidationError(f"Il backup non si può ripristinare: {check['detail']}")
    data = path.read_bytes()
    if cifratura.is_encrypted(data):
        key, salt = _key(conn)
        data = cifratura.decrypt(data, key=key, salt=salt, password=password)
    keep = {k: v for k, v in conn.execute("SELECT key, value FROM settings WHERE key IN (?, ?, ?, ?, ?)",
                                          ("backup_dir", "retention_days", "backup_encrypted", "backup_key", "backup_salt"))}
    now = datetime.now()
    safety = run_backup(conn, backup_dir(conn), now.date(), stem=f"plancia_{now.date().isoformat()}_prima-del-ripristino_{now:%H%M}",
                        with_json=False)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / "ripristino.db"
        tmp.write_bytes(data)
        src = sqlite3.connect(tmp)
        dest = sqlite3.connect(db_path, timeout=30)
        try:
            src.backup(dest)
        finally:
            src.close()
            dest.close()
    # il backup può venire da una versione precedente: si applicano le migrazioni nuove
    from .db import connect
    c = connect(db_path)
    try:
        migrate(c)
        for k, v in keep.items():
            c.execute("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (k, v))
        restored = _restore_attachments(c, backup_dir(c))
    finally:
        c.close()
    return {"restored": name, "safety": [str(f) for f in safety], "counts": check.get("counts", {}), "attachments": restored}


def _restore_attachments(conn, folder: Path) -> int:
    """Rimette nella cartella degli allegati i file che il database ripristinato cita ma che mancano."""
    files = attachments.files_dir(conn)
    key, salt = _key(conn)
    n = 0
    for (rel,) in conn.execute("SELECT stored_name FROM attachments WHERE kind = 'file' AND stored_name IS NOT NULL").fetchall():
        if not rel or not attachments.STORED_RE.fullmatch(rel) or (files / rel).exists():
            continue
        plain, enc = folder / PLAIN_MIRROR / rel, folder / ENC_MIRROR / (rel + ".enc")
        try:
            if plain.is_file():
                data = plain.read_bytes()
            elif enc.is_file() and key:
                data = cifratura.decrypt(enc.read_bytes(), key=key, salt=salt)
            else:
                continue
            (files / rel).parent.mkdir(parents=True, exist_ok=True)
            (files / rel).write_bytes(data)
            n += 1
        except (OSError, ValidationError) as e:
            log.warning("Allegato non ripristinato: %s (%s)", rel, e)
    return n


def set_encryption(conn, password=None, enabled=True) -> dict:
    """Attiva (con una password) o spegne la cifratura dei backup."""
    if enabled:
        key, salt = cifratura.new_key(password)
        ops.put_settings(conn, {"backup_encrypted": 1, "backup_key": key.decode(), "backup_salt": salt.hex()}, internal=True)
    else:
        ops.put_settings(conn, {"backup_encrypted": 0, "backup_key": "", "backup_salt": ""}, internal=True)
    return {"encrypted": bool(enabled)}


def delete_plain_backups(conn) -> int:
    """Toglie i backup in chiaro (database, export e copia degli allegati) dalla cartella dei backup."""
    folder = backup_dir(conn)
    n = 0
    if folder.is_dir():
        for f in folder.iterdir():
            if f.is_file() and (FILE_RE.match(f.name) or DB_RE.match(f.name)) and not f.name.endswith(".enc"):
                f.unlink()
                n += 1
        if (folder / PLAIN_MIRROR).is_dir():
            shutil.rmtree(folder / PLAIN_MIRROR, ignore_errors=True)
    return n


def ensure_daily_backup(conn, today, force=False) -> dict:
    settings = ops.get_settings(conn)
    if not force and settings["last_backup"] == today.isoformat():
        return {"done": False, "files": [], "error": None}
    folder = backup_dir(conn)
    try:
        files = run_backup(conn, folder, today)
    except (OSError, sqlite3.Error) as e:
        error = f"{today.isoformat()}: {e}"
        log.error("Backup fallito: %s", error)
        ops.put_settings(conn, {"last_backup_error": error}, internal=True)
        return {"done": False, "files": [], "error": error}
    try:
        prune(folder, settings["retention_days"], today)
    except OSError as e:
        log.warning("Pulizia dei backup vecchi non riuscita: %s", e)
    # il backup appena fatto si controlla subito: un backup mai provato non dà certezze
    try:
        check = check_backup_file(files[0], conn)
        verdict = "ok" if check["ok"] else check["detail"]
    except (OSError, ValidationError) as e:
        verdict = str(e)
    ops.put_settings(conn, {"last_backup": today.isoformat(), "last_backup_error": None, "last_backup_check": verdict}, internal=True)
    log.info("Backup creato: %s (controllo: %s)", ", ".join(str(f) for f in files), verdict)
    return {"done": True, "files": [str(f) for f in files], "error": None}
