"""Calendario di Outlook in Plancia: import, consulenze dai modelli, spostamenti, appuntamenti tolti."""
import tempfile
import unittest
from datetime import date
from pathlib import Path

from server import app, auth, crud, ops, outlook

L = crud.LOCAL
TODAY = date(2026, 12, 21)


def payload(items):
    return {"ok": True, "from": "2026-12-07", "to": "2027-03-21", "items": items}


class OutlookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.conn = app.open_db(self.tmp / "p.db")
        self.addCleanup(self.conn.close)
        auth.ensure_local_user(self.conn)
        self.conn.execute("INSERT INTO settings(key, value) VALUES ('outlook_since', '2026-12-21')")
        self.sara = crud.create_item(self.conn, "contacts", {"name": "Sara Bianchi", "is_consultant": 1, "hours_per_day": 8}, L)
        self.tpl = crud.create_item(self.conn, "consultation_templates", {
            "name": "Sara CVM", "consultant_id": self.sara["id"], "location": "Sede CVM", "activities": ["Patch", "Backup"],
            "outlook_match": "Consulenza Sara, sara.bianchi@", "next_mode": "settimana", "next_weeks": 2}, L)
        self.items = [
            {"id": "AAA", "subject": "Consulènza SARA - patching", "start": "2026-12-22T09:00", "end": "2026-12-22T17:00", "recurring": True},
            {"id": "AAA", "subject": "Consulenza Sara - patching", "start": "2027-01-05T09:00", "end": "2027-01-05T13:00", "recurring": True},
            {"id": "BBB", "subject": "Riunione", "start": "2026-12-22T14:00", "end": "2026-12-22T15:00", "attendees": "Sara Bianchi <sara.bianchi@ditta.it>"},
            {"id": "CCC", "subject": "Ferie", "start": "2026-12-24T00:00", "end": "2026-12-25T00:00", "all_day": True},
            {"id": "DDD", "subject": "Consulenza Sara vecchia", "start": "2026-12-10T09:00", "end": "2026-12-10T17:00"},
            {"id": "EEE", "subject": "Consulenza Sara", "start": "2027-01-19T09:00", "end": "2027-01-19T17:00", "meeting_status": 5},
        ]

    def imp(self):
        return outlook.import_payload(self.conn, payload(self.items), TODAY)

    def cons(self):
        return {c["date_start"]: c for c in crud.list_items(self.conn, "consultations", {}, L)}

    def test_consulenze_dai_modelli(self):
        st = self.imp()
        self.assertEqual((st["events"], st["created"]), (6, 3))  # 22/12, 5/1 e la riunione con Sara tra i partecipanti
        c = self.cons()
        self.assertNotIn("2026-12-10", c, "prima dell'attivazione: niente consulenze")
        self.assertNotIn("2027-01-19", c, "annullato: niente consulenza")
        a = c["2026-12-22"]
        self.assertEqual((a["location"], a["hours"], a["next_weeks"], a["template_id"]), ("Sede CVM", None, 2, self.tpl["id"]))
        self.assertEqual(c["2027-01-05"]["hours"], 4.0, "mezza giornata: 4 ore")
        self.assertEqual(self.imp()["created"], 0, "seconda lettura: nessun doppione")
        ferie = [e for e in outlook.events_between(self.conn, "2026-12-24", "2026-12-24") if e["subject"] == "Ferie"][0]
        self.assertEqual(ferie["end"], "2026-12-24T00:00")

    def test_spostato_e_tolto(self):
        self.imp()
        self.items[1] = {**self.items[1], "start": "2027-01-07T09:00", "end": "2027-01-07T13:00"}
        del self.items[0]
        st = self.imp()
        self.assertEqual((st["moved"], st["vanished"]), (1, 1))
        c = self.cons()
        self.assertIn("2027-01-07", c)
        self.assertNotIn("2027-01-05", c)
        self.assertEqual(c["2026-12-22"]["outlook_state"], "sparito")

    def test_collega_quella_che_esiste(self):
        ops.create_consultation(self.conn, {"consultant_id": self.sara["id"], "date_start": "2026-12-22"}, L)
        st = self.imp()
        self.assertEqual(st["linked"], 1)
        self.assertEqual(len([c for c in crud.list_items(self.conn, "consultations", {}, L) if c["date_start"] == "2026-12-22"]), 2)

    def test_eliminata_non_torna(self):
        self.imp()
        key = "AAA|2026-12-22"
        cid = self.conn.execute("SELECT id FROM consultations WHERE outlook_key = ?", (key,)).fetchone()[0]
        ops.delete_consultation(self.conn, cid, L)
        self.assertEqual(self.imp()["created"], 0)
        self.assertIsNone(self.conn.execute("SELECT id FROM consultations WHERE outlook_key = ?", (key,)).fetchone())

    def test_sync_con_outlook_chiuso_e_aperto(self):
        r = outlook.sync(self.conn, self.tmp, runner=lambda *a: {"ok": False, "error": "outlook_chiuso", "items": []})
        self.assertTrue(r["closed"])
        self.assertIn("chiuso", ops.get_settings(self.conn)["outlook_last_error"])
        r = outlook.sync(self.conn, self.tmp, runner=lambda *a: payload(self.items), today=TODAY)
        self.assertTrue(r["ok"])
        s = ops.get_settings(self.conn)
        self.assertEqual((s["outlook_count"], s["outlook_last_error"]), (6, None))


    def test_spiegazione_errore_com(self):
        err = "Recupero della class factory COM ... 80080005 Esecuzione del server non riuscito"
        m = outlook.explain(err, {"user": "DITTA\\admin.rossi", "elevated": True, "session": 1,
                                  "outlook": [{"session": 1, "owner": "DITTA\\rossi"}]})
        self.assertIn("utenti diversi", m)
        self.assertIn("admin.rossi", m)
        m = outlook.explain(err, {"user": "DITTA\\rossi", "elevated": True, "session": 1, "outlook": [{"session": 1, "owner": "ditta\\ROSSI"}]})
        self.assertIn("come amministratore", m)
        m = outlook.explain(err, {"user": "DITTA\\rossi", "elevated": False, "session": 0, "outlook": [{"session": 1, "owner": ""}]})
        self.assertIn("sessioni", m)
        self.assertIn("80080005", outlook.explain(err, None))
        r = outlook.sync(self.conn, self.tmp, runner=lambda *a: {"ok": False, "error": err, "diag": {"elevated": True}, "items": []})
        self.assertIn("amministratore", r["error"])

if __name__ == "__main__":
    unittest.main()
