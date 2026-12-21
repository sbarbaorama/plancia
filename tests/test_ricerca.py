"""Ricerca a testo pieno: parole in qualsiasi ordine, inizi di parola, accenti, evidenziazione, aggiornamento."""
import tempfile
import unittest
from pathlib import Path

from server import app, auth, crud, ops, ricerca

L = crud.LOCAL
ON, OFF = ricerca.MARK_ON, ricerca.MARK_OFF


@unittest.skipUnless(ricerca.fts_available(), "SQLite senza FTS5")
class RicercaTest(unittest.TestCase):
    def setUp(self):
        self.conn = app.open_db(Path(tempfile.mkdtemp()) / "p.db")
        auth.ensure_local_user(self.conn)
        self.addCleanup(self.conn.close)
        self.cu = crud.create_item(self.conn, "customers", {"name": "Comune di Verona", "code": "CVM"}, L)
        self.t1 = crud.create_item(self.conn, "tasks", {"title": "Verificare backup notturno", "customer_id": self.cu["id"],
                                                        "notes": "<p>Controllare il <b>nastro</b> e la città</p>"}, L)
        self.t2 = crud.create_item(self.conn, "tasks", {"title": "Rinnovo certificato", "notes": "dopo il backup"}, L)
        self.t3 = crud.create_item(self.conn, "tasks", {"title": "Backup vecchio", "status": "chiuso"}, L)

    def find(self, q, kind="tasks"):
        return [x["id"] for x in ops.search(self.conn, q, L, 20).get(kind, [])]

    def test_parole_inizi_accenti_cliente(self):
        self.assertEqual(self.find("notturno backup"), [self.t1["id"]])  # parole in qualsiasi ordine
        self.assertEqual(self.find("nastr"), [self.t1["id"]])  # inizio di parola, testo formattato
        self.assertEqual(self.find("citta"), [self.t1["id"]])  # senza accenti
        self.assertEqual(self.find("cvm backup"), [self.t1["id"]])  # sigla del cliente
        self.assertEqual(self.find("zzz backup"), [])

    def test_ordine_ed_evidenziazione(self):
        res = ops.search(self.conn, "backup", L, 20)
        ids = [x["id"] for x in res["tasks"]]
        self.assertEqual(ids[-1], self.t3["id"], "le cose chiuse vanno in fondo")
        self.assertLess(ids.index(self.t1["id"]), ids.index(self.t2["id"]), "prima chi ha la parola nel titolo")
        hit = {x["id"]: x["_hit"] for x in res["tasks"]}
        self.assertEqual(hit[self.t1["id"]]["title"], f"Verificare {ON}backup{OFF} notturno")
        self.assertEqual(hit[self.t2["id"]]["snippet"], f"dopo il {ON}backup{OFF}")

    def test_indice_si_aggiorna(self):
        self.assertEqual(self.find("verona"), [self.t1["id"]])
        crud.update_item(self.conn, "customers", self.cu["id"], {"name": "Comune di Vicenza"}, L)
        self.assertEqual(self.find("vicenza"), [self.t1["id"]])
        self.assertEqual(self.find("verona"), [])
        crud.update_item(self.conn, "tasks", self.t2["id"], {"title": "Rinnovo firma digitale"}, L)
        self.assertEqual(self.find("firma"), [self.t2["id"]])
        crud.delete_item(self.conn, "tasks", self.t2["id"], L)
        self.assertNotIn(self.t2["id"], self.find("backup"))
        self.conn.execute("INSERT INTO subtasks(task_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)", (self.t3["id"], "Smontare il rack", crud.now_iso(), crud.now_iso()))
        self.assertEqual(self.find("rack"), [self.t3["id"]])

    def test_indice_rifatto_se_manca(self):
        self.find("backup")
        self.conn.execute("DROP TABLE search_fts")  # es. dopo il ripristino di un backup vecchio
        self.assertEqual(self.find("nastro"), [self.t1["id"]])

    def test_senza_fts_ricerca_semplice(self):
        orig, ricerca._fts_ok = ricerca._fts_ok, False
        self.addCleanup(setattr, ricerca, "_fts_ok", orig)
        self.assertIn(self.t1["id"], self.find("backup"))


if __name__ == "__main__":
    unittest.main()
