"""Consulenti: ore per giornata, ore a mano, ordini con residuo (ore o euro), ogni 2 settimane, modelli."""
import tempfile
import unittest
from datetime import date
from pathlib import Path

from server import app, auth, crud, ops
from server.db import workdays

L = crud.LOCAL


class ConsulentiTest(unittest.TestCase):
    def setUp(self):
        self.conn = app.open_db(Path(tempfile.mkdtemp()) / "p.db")
        auth.ensure_local_user(self.conn)
        self.addCleanup(self.conn.close)
        self.sara = crud.create_item(self.conn, "contacts", {"name": "Sara Bianchi", "is_consultant": 1, "hours_per_day": 7.5}, L)

    def cons(self, **kw):
        return ops.create_consultation(self.conn, {"consultant_id": self.sara["id"], **kw}, L)

    def test_giornate(self):
        self.assertEqual(workdays("2026-12-14", "2026-12-18"), 5)
        self.assertEqual(workdays("2026-12-18", "2026-12-21"), 2)  # ven + lun
        self.assertEqual(workdays("2026-12-19", "2026-12-19"), 1)  # sabato: conta il giorno

    def test_ore_automatiche_e_a_mano(self):
        c = self.cons(date_start="2026-12-14", date_end="2026-12-15")
        self.assertEqual((c["days"], c["hours_effective"]), (2, 15.0))
        c = ops.update_consultation(self.conn, c["id"], {"hours": 11}, L)
        self.assertEqual(c["hours_effective"], 11)
        c = ops.update_consultation(self.conn, c["id"], {"hours": None}, L)
        self.assertEqual(c["hours_effective"], 15.0)
        other = crud.create_item(self.conn, "contacts", {"name": "Luca Verdi", "is_consultant": 1}, L)
        c2 = ops.create_consultation(self.conn, {"consultant_id": other["id"], "date_start": "2026-12-14"}, L)
        self.assertEqual(c2["hours_effective"], 8)  # senza ore fisse: 8

    def test_ordini_residuo(self):
        o = crud.create_item(self.conn, "consultant_orders", {"consultant_id": self.sara["id"], "title": "Ordine 2026",
                                                             "date_from": "2026-01-01", "date_to": "2026-12-31", "hours_total": 100}, L)
        e = crud.create_item(self.conn, "consultant_orders", {"consultant_id": self.sara["id"], "title": "Ordine 2027", "date_from": "2027-01-01",
                                                             "budget_kind": "euro", "amount_total": 10000, "hourly_rate": 80}, L)
        self.cons(date_start="2026-12-14", date_end="2026-12-15")  # 15 h fatte
        self.cons(date_start="2026-12-28", hours=4)  # 4 h pianificate
        c3 = self.cons(date_start="2027-01-11")
        self.assertEqual(c3["order_effective_id"], e["id"])
        s = ops.consultant_summary(self.conn, self.sara["id"], date(2026, 12, 21))
        u = {x["id"]: x["usage"] for x in s["orders"]}
        self.assertEqual((u[o["id"]]["hours_done"], u[o["id"]]["hours_planned"], u[o["id"]]["hours_residual"],
                          u[o["id"]]["hours_residual_after_planned"]), (15, 4, 85, 81))
        self.assertEqual((u[e["id"]]["hours_total"], u[e["id"]]["amount_residual"], u[e["id"]]["state"]), (125, 10000, "futuro"))
        # ordine scelto a mano
        c3 = ops.update_consultation(self.conn, c3["id"], {"order_id": o["id"]}, L)
        self.assertEqual(c3["order_title"], "Ordine 2026")
        self.assertEqual(s["totals"]["without_order"], 0)

    def test_settimane_alterne_e_modelli(self):
        c = self.cons(date_start="2027-01-11", next_mode="settimana", next_weeks=2, location="Sede", activities=[{"title": "Patch"}])
        r = ops.close_consultation(self.conn, c["id"], "", L)
        self.assertEqual((r["next"]["date_start"], r["next"]["next_weeks"], r["next"]["next_mode"]), ("2027-01-25", 2, "settimana"))
        t = ops.template_from_consultation(self.conn, c["id"], "Sara · sede", L)
        self.assertEqual((t["activities"], t["next_weeks"], t["location"]), (["Patch"], 2, "Sede"))
        n = ops.consultation_from_template(self.conn, t["id"], "2027-03-01", None, {}, L)
        self.assertEqual((n["consultant_id"], n["location"], n["template_id"], n["next_weeks"]), (self.sara["id"], "Sede", t["id"], 2))
        self.assertEqual([a["title"] for a in ops.list_subtasks(self.conn, n["task_id"])], ["Patch"])
        empty = crud.create_item(self.conn, "consultation_templates", {"name": "Vuoto"}, L)
        self.assertEqual(empty["activities"], [])
        with self.assertRaises(crud.ValidationError):
            ops.consultation_from_template(self.conn, empty["id"], "2027-03-01", None, {}, L)


if __name__ == "__main__":
    unittest.main()
