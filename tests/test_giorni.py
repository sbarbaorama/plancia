"""Giornate delle consulenze: festività italiane, chiusure di Impostazioni, ferie del consulente."""
import tempfile
import unittest
from datetime import date
from pathlib import Path

from server import app, auth, crud, giorni, ops

L = crud.LOCAL


class GiorniTest(unittest.TestCase):
    def setUp(self):
        self.conn = app.open_db(Path(tempfile.mkdtemp()) / "p.db")
        auth.ensure_local_user(self.conn)
        self.addCleanup(self.conn.close)
        self.sara = crud.create_item(self.conn, "contacts", {"name": "Sara Bianchi", "is_consultant": 1, "hours_per_day": 8}, L)

    def cons(self, start, end=None):
        return ops.create_consultation(self.conn, {"consultant_id": self.sara["id"], "date_start": start, "date_end": end}, L)

    def test_pasqua_e_feste(self):
        self.assertEqual(giorni.easter(2026), date(2026, 4, 5))
        self.assertEqual(giorni.easter(2027), date(2027, 3, 28))
        f = giorni.holidays(2027)
        self.assertIn("2027-03-29", f)          # Pasquetta
        self.assertIn("2027-12-08", f)
        self.assertNotIn("2025-10-04", giorni.holidays(2025))

    def test_festivita_escluse(self):
        c = self.cons("2026-12-21", "2026-12-27")   # lun-dom: 25 e 26 festivi, 26-27 weekend
        self.assertEqual((c["days"], c["hours_effective"]), (4, 32.0))
        self.assertEqual(self.cons("2026-12-25")["days"], 1)   # solo Natale: si è lavorato quel giorno
        d = giorni.detail("2026-12-24", "2026-12-28")
        self.assertEqual(d["days"], 2)
        self.assertEqual([x["name"] for x in d["excluded"]], ["Natale", "Santo Stefano", "domenica"])

    def test_chiusure(self):
        ops.put_settings(self.conn, {"closure_days": "21/05 San Zeno\n24/12/2026 Chiusura aziendale"})
        s = ops.get_settings(self.conn)
        self.assertEqual(s["closure_days"], [{"date": "05-21", "name": "San Zeno"}, {"date": "2026-12-24", "name": "Chiusura aziendale"}])
        self.assertEqual(self.cons("2026-12-21", "2026-12-24")["days"], 3)
        self.assertEqual(self.cons("2027-05-20", "2027-05-21")["days"], 1)   # San Zeno ogni anno
        self.assertEqual(self.cons("2027-12-23", "2027-12-24")["days"], 2)   # la chiusura del 2026 non vale nel 2027
        with self.assertRaises(crud.ValidationError):
            ops.put_settings(self.conn, {"closure_days": "31/02"})

    def test_ferie_del_consulente(self):
        c = self.cons("2027-01-11", "2027-01-15")
        self.assertEqual(c["days"], 5)
        ab = crud.create_item(self.conn, "consultant_absences", {"consultant_id": self.sara["id"], "date_from": "2027-01-13", "date_to": "2027-01-14"}, L)
        self.assertEqual(ab["kind"], "ferie")
        c = crud.get_item(self.conn, "consultations", c["id"])
        self.assertEqual((c["days"], c["hours_effective"], c["consultant_absence"]), (3, 24.0, "ferie"))
        # una consulenza tutta nelle ferie: 0 giornate (e l'avviso)
        self.assertEqual(self.cons("2027-01-13")["days"], 0)
        # le ferie di Sara non toccano un altro consulente
        luca = crud.create_item(self.conn, "contacts", {"name": "Luca", "is_consultant": 1}, L)
        self.assertEqual(ops.create_consultation(self.conn, {"consultant_id": luca["id"], "date_start": "2027-01-13"}, L)["days"], 1)
        crud.delete_item(self.conn, "consultant_absences", ab["id"], L)
        self.assertEqual(crud.get_item(self.conn, "consultations", c["id"])["days"], 5)
        with self.assertRaises(crud.ValidationError):
            crud.create_item(self.conn, "consultant_absences", {"consultant_id": self.sara["id"], "date_from": "2027-02-10", "date_to": "2027-02-01"}, L)


if __name__ == "__main__":
    unittest.main()
