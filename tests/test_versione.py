"""Aggiornamento dall'app: aggiorna.ps1 parte dal desktop (explorer.exe), non come figlio del server."""
import tempfile
import time
import unittest
from pathlib import Path

from server import crud, versione


class AggiornamentoTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "aggiorna.ps1").write_text("# finto", encoding="utf-8")
        self.data = self.root / "data"

    def test_parte_e_scrive_il_registro(self):
        calls = []

        def launch():
            calls.append(1)
            time.sleep(0.05)
            (self.data / "aggiornamento.log").write_text("Inizio trascrizione", encoding="utf-8")

        self.assertEqual(versione.run_update(self.root, self.data, launch=launch, wait_s=3), {"started": True})
        self.assertEqual(calls, [1])
        vbs = (self.data / "aggiorna.vbs").read_text(encoding="utf-8")
        self.assertIn("aggiorna.ps1", vbs)
        self.assertIn("-Silenzioso", vbs)
        self.assertIn(", 0, False", vbs)

    def test_non_parte(self):
        (self.data).mkdir()
        (self.data / "aggiornamento.log").write_text("vecchio", encoding="utf-8")
        with self.assertRaises(crud.ValidationError) as e:
            versione.run_update(self.root, self.data, launch=lambda: None, wait_s=1)
        self.assertIn("aggiorna.ps1", str(e.exception))


if __name__ == "__main__":
    unittest.main()
