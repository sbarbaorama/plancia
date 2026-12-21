"""Avvio automatico: il fermo chiesto con «install.ps1 -Stop» vale fino al riavvio del PC."""
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from server import app, avvio


class AvvioTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_stop_flag_until_reboot(self):
        self.assertFalse(avvio.stopped_by_user(self.dir))
        flag = self.dir / avvio.STOP_FILE
        flag.write_text("fermato")
        now = time.time()
        self.assertTrue(avvio.stopped_by_user(self.dir, boot=now - 3600))   # fermato dopo l'accensione
        os.utime(flag, (now - 7200, now - 7200))
        self.assertFalse(avvio.stopped_by_user(self.dir, boot=now - 3600))  # fermato prima: il PC è stato riavviato
        avvio.clear_stop(self.dir)
        self.assertFalse(flag.exists())
        self.assertIsNotNone(avvio.boot_time())

    def test_auto_start_respects_stop(self):
        db = self.dir / "plancia.db"
        (self.dir / avvio.STOP_FILE).write_text("fermato")
        with mock.patch.object(app, "make_server") as make:
            with self.assertRaises(SystemExit) as e:
                app.main(["--db", str(db), "--no-log-file", "--auto"])
            self.assertEqual(e.exception.code, 0)
            make.assert_not_called()
        # un avvio a mano toglie il fermo (qui la porta finta fa uscire subito)
        with mock.patch.object(app, "make_server", side_effect=OSError):
            with self.assertRaises(SystemExit):
                app.main(["--db", str(db), "--no-log-file"])
        self.assertFalse((self.dir / avvio.STOP_FILE).exists())


if __name__ == "__main__":
    unittest.main()
