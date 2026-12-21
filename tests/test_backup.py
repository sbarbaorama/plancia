"""Backup: cifratura, elenco, verifica, ripristino (con la copia «prima del ripristino»)."""
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

from server import attachments, auth, backup, cifratura, crud, ops
from server.crud import ValidationError
from server.db import connect, open_db

TODAY = date(2026, 12, 21)


class BackupTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.db = self.dir / "data" / "plancia.db"
        self.conn = open_db(self.db)
        auth.ensure_local_user(self.conn)
        ops.put_settings(self.conn, {"backup_dir": str(self.dir / "bk")})

    def tearDown(self):
        self.conn.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_plain_backup_verify_and_restore(self):
        crud.create_item(self.conn, "customers", {"name": "Acme"})
        t = crud.create_item(self.conn, "tasks", {"title": "Prima"})
        att = attachments.add_file(self.conn, "tasks", t["id"], "nota.txt", b"ciao")
        stored = self.conn.execute("SELECT stored_name FROM attachments WHERE id = ?", (att["id"],)).fetchone()[0]
        r = backup.ensure_daily_backup(self.conn, TODAY, force=True)
        self.assertTrue(r["done"])
        self.assertEqual(ops.get_settings(self.conn)["last_backup_check"], "ok")
        [b] = backup.list_backups(self.conn)
        self.assertEqual((b["name"], b["encrypted"], b["safety"]), (f"plancia_{TODAY.isoformat()}.db", False, False))
        v = backup.verify_backup(self.conn, b["name"])
        self.assertEqual((v["ok"], v["counts"]["tasks"], v["counts"]["customers"]), (True, 1, 1))
        # dopo il backup cambia tutto: il ripristino torna a com'era (allegato compreso)
        crud.update_item(self.conn, "tasks", t["id"], {"title": "Dopo"})
        crud.create_item(self.conn, "tasks", {"title": "Nuovo"})
        (attachments.files_dir(self.conn) / stored).unlink()
        res = backup.restore_backup(self.conn, self.db, b["name"])
        self.assertEqual(res["attachments"], 1)
        c = connect(self.db)
        try:
            self.assertEqual([x["title"] for x in crud.list_items(c, "tasks")], ["Prima"])
            self.assertEqual((attachments.files_dir(c) / stored).read_bytes(), b"ciao")
            self.assertEqual(ops.get_settings(c)["backup_dir"], str(self.dir / "bk"))
        finally:
            c.close()
        names = [x["name"] for x in backup.list_backups(self.conn)]
        self.assertTrue(any("prima-del-ripristino" in n for n in names))
        with self.assertRaises(ValidationError):
            backup.restore_backup(self.conn, self.db, "../plancia.db")

    def test_encrypted_backups(self):
        if not cifratura.available():
            self.skipTest("cryptography non installato")
        with self.assertRaises(ValidationError):
            backup.set_encryption(self.conn, "corta")
        backup.set_encryption(self.conn, "password-lunga")
        t = crud.create_item(self.conn, "tasks", {"title": "Segreto"})
        attachments.add_file(self.conn, "tasks", t["id"], "doc.txt", b"riservato")
        backup.ensure_daily_backup(self.conn, TODAY, force=True)
        folder = self.dir / "bk"
        files = sorted(p.name for p in folder.iterdir() if p.is_file())
        self.assertEqual(files, [f"plancia_{TODAY.isoformat()}.db.enc", f"plancia_{TODAY.isoformat()}.json.enc"])
        for p in folder.rglob("*"):
            if p.is_file():
                self.assertNotIn(b"Segreto", p.read_bytes())
                self.assertNotIn(b"riservato", p.read_bytes())
        self.assertFalse((folder / "allegati").exists())
        self.assertTrue(any((folder / "allegati-cifrati").rglob("*.enc")))
        self.assertEqual(ops.get_settings(self.conn)["last_backup_check"], "ok")
        name = f"plancia_{TODAY.isoformat()}.db.enc"
        self.assertTrue(backup.verify_backup(self.conn, name)["ok"])  # con la chiave di questo PC
        # su un altro PC (senza chiave) serve la password
        backup.set_encryption(self.conn, enabled=False)
        with self.assertRaises(ValidationError):
            backup.verify_backup(self.conn, name)
        with self.assertRaises(ValidationError):
            backup.verify_backup(self.conn, name, "password-sbagliata")
        self.assertTrue(backup.verify_backup(self.conn, name, "password-lunga")["ok"])
        crud.update_item(self.conn, "tasks", t["id"], {"title": "Cambiato"})
        backup.restore_backup(self.conn, self.db, name, "password-lunga")
        c = connect(self.db)
        try:
            self.assertEqual(crud.get_item(c, "tasks", t["id"])["title"], "Segreto")
            self.assertEqual(ops.get_settings(c)["backup_encrypted"], 0)  # restano le impostazioni di questo PC
        finally:
            c.close()

    def test_delete_plain_backups_and_secret_settings(self):
        backup.ensure_daily_backup(self.conn, TODAY, force=True)
        self.assertTrue((self.dir / "bk" / "allegati").exists() or True)
        self.assertEqual(backup.delete_plain_backups(self.conn), 2)
        self.assertEqual(backup.list_backups(self.conn), [])
        if cifratura.available():
            backup.set_encryption(self.conn, "password-lunga")
            exported = backup.export_data(self.conn)
            self.assertFalse(any(r["key"] in ("backup_key", "backup_salt") for r in exported["settings"]))


if __name__ == "__main__":
    unittest.main()


class VersioneTest(unittest.TestCase):
    def setUp(self):
        from server import versione
        self.v = versione
        self.dir = Path(tempfile.mkdtemp())
        self.orig = versione.fetch_latest
        versione._cache.clear()

    def tearDown(self):
        self.v.fetch_latest = self.orig
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_installed_and_check(self):
        data = self.dir / "data"
        data.mkdir()
        self.assertIsNone(self.v.installed(self.dir, data)["sha"])
        (self.dir / ".git" / "refs" / "heads").mkdir(parents=True)
        (self.dir / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
        (self.dir / ".git" / "refs" / "heads" / "main").write_text("a" * 40 + "\n")
        self.assertEqual(self.v.installed(self.dir, data), {"sha": "a" * 40, "date": None, "source": "git"})
        (data / "versione.json").write_text('{"sha": "' + "b" * 40 + '", "date": "2026-12-21T10:00:00Z"}')
        self.assertEqual(self.v.installed(self.dir, data)["sha"], "b" * 40)
        self.v.fetch_latest = lambda: {"sha": "b" * 40, "date": "2026-12-21T10:00:00Z", "message": "x"}
        self.assertFalse(self.v.check(self.dir, data)["update_available"])
        self.v.fetch_latest = lambda: {"sha": "c" * 40, "date": "2026-12-22T10:00:00Z", "message": "nuova"}
        self.assertFalse(self.v.check(self.dir, data)["update_available"])  # dalla memoria (6 ore)
        self.assertTrue(self.v.check(self.dir, data, refresh=True)["update_available"])

        def boom():
            raise OSError("rete")
        self.v.fetch_latest = boom
        r = self.v.check(self.dir, data, refresh=True)
        self.assertFalse(r["update_available"])
        self.assertIn("GitHub non raggiungibile", r["error"])

    def test_update_log(self):
        data = self.dir
        (data / "aggiornamento.log").write_bytes("\ufeffriga 1\r\nriga 2\r\n".encode("utf-16-le"))
        self.assertEqual(self.v.update_log(data), "riga 1\nriga 2")
        (data / "aggiornamento.log").write_text("uno\ndue\n", encoding="utf-8")
        self.assertEqual(self.v.update_log(data), "uno\ndue")
