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

    def test_sync_errore_poi_riuscito(self):
        r = outlook.sync(self.conn, self.tmp, runner=lambda *a: {"ok": False, "error": "profilo non trovato", "items": []})
        self.assertFalse(r["ok"])
        self.assertIn("profilo", ops.get_settings(self.conn)["outlook_last_error"])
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

    def test_lettore_aggiorna_adesso(self):
        """«Aggiorna adesso» chiede una lettura al lettore (che gira sul desktop) e importa il file che scrive."""
        import json, threading, time
        from datetime import datetime, timedelta
        p = outlook._paths(self.tmp)
        launched = []

        def fake_reader():
            launched.append(1)
            def run():
                for _ in range(100):
                    if p["request"].exists():
                        time.sleep(0.05)
                        p["out"].write_text(json.dumps(payload(self.items)), encoding="utf-8")
                        p["request"].unlink()
                        return
                    time.sleep(0.02)
            threading.Thread(target=run, daemon=True).start()

        outlook._state["started_at"] = -1e9
        r = outlook.sync(self.conn, self.tmp, today=TODAY, wait_s=5, launch=fake_reader)
        self.assertTrue(r["ok"], r)
        self.assertEqual(launched, [1])
        self.assertEqual(ops.get_settings(self.conn)["outlook_count"], 6)
        cfg = json.loads(p["config"].read_text(encoding="utf-8"))
        self.assertEqual(cfg["days_ahead"], 90)
        # file invariato: niente da importare; errore del lettore: messaggio spiegato
        self.assertIsNone(outlook.import_file(self.conn, self.tmp, TODAY))
        p["out"].write_text(json.dumps({"ok": False, "error": "0x80080005", "diag": {"reader": True}}), encoding="utf-8")
        import os
        st = p["out"].stat()
        os.utime(p["out"], (st.st_atime, st.st_mtime + 5))
        r = outlook.import_file(self.conn, self.tmp, TODAY)
        self.assertFalse(r["ok"])
        self.assertIn("lettore", ops.get_settings(self.conn)["outlook_last_error"])
        # battito del lettore
        self.assertFalse(outlook.reader_status(self.tmp)["alive"])
        p["beat"].write_text(json.dumps({"pid": 7, "at": datetime.now().isoformat(timespec="seconds")}), encoding="utf-8")
        self.assertTrue(outlook.reader_status(self.tmp)["alive"])
        old = (datetime.now() - timedelta(minutes=5)).isoformat(timespec="seconds")
        p["beat"].write_text(json.dumps({"pid": 7, "at": old}), encoding="utf-8")
        self.assertFalse(outlook.reader_status(self.tmp)["alive"])

    def test_lettore_che_non_risponde(self):
        outlook._state["started_at"] = -1e9
        r = outlook.sync(self.conn, self.tmp, wait_s=0.5, launch=lambda: None)
        self.assertFalse(r["ok"])
        self.assertIn("non ha risposto", r["error"])

    def test_script_del_lettore(self):
        vbs = outlook.reader_vbs(Path("C:/plancia/data"))
        self.assertIn("-Ciclo", vbs)
        self.assertIn("outlook_calendario.json", vbs)
        self.assertIn("\r\n", vbs)
        self.assertIn(", 0, False", vbs)

    def test_fonte_del_calendario(self):
        src = {"profile": "Outlook", "mode": 700, "store": "rossi@ditta.it", "store_file": "C:\\x\\rossi.ost", "accounts": ["rossi@ditta.it"]}
        text, warn = outlook.describe_source(src)
        self.assertIn("rossi@ditta.it", text)
        self.assertIsNone(warn)
        self.assertIn("offline", outlook.describe_source({**src, "mode": 400})[1])
        self.assertIn(".pst", outlook.describe_source({**src, "store_file": "D:\\Archivio.PST"})[1])
        self.assertEqual(outlook.describe_source(None), (None, None))
        outlook.sync(self.conn, self.tmp, runner=lambda *a: {**payload(self.items), "source": {**src, "offline": True}}, today=TODAY)
        s = ops.get_settings(self.conn)
        self.assertIn("rossi@ditta.it", s["outlook_source"])
        self.assertIn("offline", s["outlook_warning"])

    def test_togli_da_plancia(self):
        self.imp()
        evs = outlook.events_between(self.conn, "2026-12-01", "2027-02-28")
        riunione = next(e for e in evs if e["subject"] == "Riunione")
        outlook.hide_event(self.conn, riunione["id"])
        evs = outlook.events_between(self.conn, "2026-12-01", "2027-02-28")
        self.assertNotIn("Riunione", [e["subject"] for e in evs])
        self.imp()  # alla lettura successiva non ricompare
        self.assertNotIn("Riunione", [e["subject"] for e in outlook.events_between(self.conn, "2026-12-01", "2027-02-28")])
        # tutta la serie
        serie = next(e for e in evs if e["gid"] == "AAA")
        outlook.hide_event(self.conn, serie["id"], series=True)
        left = [e["gid"] for e in outlook.events_between(self.conn, "2026-12-01", "2027-02-28")]
        self.assertNotIn("AAA", left)
        hidden = outlook.hidden_list(self.conn)
        self.assertEqual(len(hidden), 2)
        outlook.unhide(self.conn, hidden[0]["id"])
        self.assertIn("AAA", [e["gid"] for e in outlook.events_between(self.conn, "2026-12-01", "2027-02-28")])
        outlook.unhide(self.conn)
        self.assertIn("Riunione", [e["subject"] for e in outlook.events_between(self.conn, "2026-12-01", "2027-02-28")])

    def test_tolto_non_diventa_consulenza(self):
        self.conn.execute("INSERT INTO outlook_events(key, gid, subject, start, end, updated_at) VALUES ('EEE|2027-01-19', 'EEE', 'x', '2027-01-19T09:00', '2027-01-19T17:00', '')")
        eid = self.conn.execute("SELECT id FROM outlook_events WHERE gid = 'EEE'").fetchone()[0]
        outlook.hide_event(self.conn, eid, series=True)
        self.items[5]["meeting_status"] = 0
        self.imp()
        self.assertNotIn("2027-01-19", self.cons())

    def test_calendari_scelti(self):
        import json
        cals = [{"id": "A1", "store_id": "S", "name": "Calendario", "path": "\\\\rossi@ditta.it\\Calendario", "count": 791, "default": True, "selected": True},
                {"id": "B2", "store_id": "S", "name": "Progetti", "path": "\\\\rossi@ditta.it\\Calendario\\Progetti", "count": 40, "default": False, "selected": False}]
        items = [{**self.items[2], "calendar": "Progetti"}]
        outlook.sync(self.conn, self.tmp, runner=lambda *a: {**payload(items), "calendars": cals, "skipped": 2, "errors": ["Calendario: x - errore"]}, today=TODAY)
        s = ops.get_settings(self.conn)
        self.assertEqual([c["name"] for c in s["outlook_calendars"]], ["Calendario", "Progetti"])
        self.assertIn("2 appuntamenti non letti", s["outlook_skipped"])
        self.assertEqual(outlook.events_between(self.conn, "2026-12-22", "2026-12-22")[0]["calendar"], "Progetti")
        ops.put_settings(self.conn, {"outlook_folders": ["A1", "B2"]})
        outlook.write_config(self.tmp, ops.get_settings(self.conn))
        cfg = json.loads(outlook._paths(self.tmp)["config"].read_text(encoding="utf-8"))
        self.assertEqual(cfg["folders"], ["A1", "B2"])
        with self.assertRaises(Exception):
            ops.put_settings(self.conn, {"outlook_folders": "A1"})

if __name__ == "__main__":
    unittest.main()
