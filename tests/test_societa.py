"""Società dei consulenti: contratti di un consulente o unici per la società (più consulenti sullo stesso contratto)."""
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from server import app, auth, crud, db, ops

L = crud.LOCAL
TODAY = date(2026, 12, 21)


class SocietaTest(unittest.TestCase):
    def setUp(self):
        self.conn = app.open_db(Path(tempfile.mkdtemp()) / "p.db")
        auth.ensure_local_user(self.conn)
        self.addCleanup(self.conn.close)
        mk = lambda name, company, hpd=8: crud.create_item(self.conn, "contacts", {"name": name, "company": company, "is_consultant": 1, "hours_per_day": hpd}, L)  # noqa: E731
        self.anna, self.bruno, self.carla = mk("Anna Neri", "Alfa Srl"), mk("Bruno Blu", "Alfa Srl", 4), mk("Carla Rosa", "Beta Spa")
        self.alfa = self.conn.execute("SELECT id FROM companies WHERE name = 'Alfa Srl'").fetchone()[0]
        self.beta = self.conn.execute("SELECT id FROM companies WHERE name = 'Beta Spa'").fetchone()[0]

    def cons(self, who, day, **kw):
        return ops.create_consultation(self.conn, {"consultant_id": who["id"], "date_start": day, **kw}, L)

    def test_contratto_unico_con_piu_consulenti(self):
        o = crud.create_item(self.conn, "consultant_orders", {"title": "Contratto Alfa", "company_id": self.alfa, "hours_total": 100,
                                                               "date_from": "2026-01-01", "date_to": "2027-12-31"}, L)
        a = self.cons(self.anna, "2026-12-01")
        b = self.cons(self.bruno, "2026-12-02")
        self.cons(self.bruno, "2027-01-11")
        self.assertEqual((a["order_effective_id"], b["order_effective_id"]), (o["id"], o["id"]))
        s = ops.company_summary(self.conn, self.alfa, TODAY)
        self.assertEqual([c["name"] for c in s["consultants"]], ["Anna Neri", "Bruno Blu"])
        u = s["orders"][0]["usage"]
        self.assertEqual((u["hours_done"], u["hours_planned"], u["hours_residual"]), (12.0, 4.0, 88.0))
        self.assertEqual({p["name"]: p["hours_done"] for p in u["by_consultant"]}, {"Anna Neri": 8.0, "Bruno Blu": 4.0})
        # dalla scheda del consulente il contratto della società si vede, con la sua parte
        mine = ops.consultant_summary(self.conn, self.bruno["id"], TODAY)["orders"]
        self.assertEqual([(x["title"], x["shared"], x["usage"]["mine_done"]) for x in mine], [("Contratto Alfa", True, 4.0)])

    def test_contratti_per_consulente_e_precedenza(self):
        unico = crud.create_item(self.conn, "consultant_orders", {"title": "Quadro Alfa", "company_id": self.alfa, "hours_total": 50}, L)
        suo = crud.create_item(self.conn, "consultant_orders", {"title": "Ordine Anna", "consultant_id": self.anna["id"], "hours_total": 20}, L)
        self.assertEqual(suo["company_id"], self.alfa)  # la società si ricava dal consulente
        self.assertEqual(self.cons(self.anna, "2026-12-01")["order_effective_id"], suo["id"])   # prima il contratto del consulente
        self.assertEqual(self.cons(self.bruno, "2026-12-01")["order_effective_id"], unico["id"])
        self.assertIsNone(self.cons(self.carla, "2026-12-01")["order_effective_id"])           # altra società
        titles = [o["title"] for o in ops.company_summary(self.conn, self.alfa, TODAY)["orders"]]
        self.assertEqual(titles, ["Quadro Alfa", "Ordine Anna"])
        with self.assertRaises(crud.ValidationError):
            crud.create_item(self.conn, "consultant_orders", {"title": "senza nessuno"}, L)
        ov = ops.consulting_companies(self.conn, TODAY)
        self.assertEqual([x["company"]["name"] for x in ov["companies"]], ["Alfa Srl", "Beta Spa"])
        self.assertEqual(ov["without_company"], [])

    def test_migrazione_mantiene_gli_ordini(self):
        path = Path(tempfile.mkdtemp()) / "vecchio.db"
        old = [m for m in db._migrations() if m[0] <= 10]
        with mock.patch.object(db, "_migrations", return_value=old):
            conn = app.open_db(path)
        auth.ensure_local_user(conn)
        anna = crud.create_item(conn, "contacts", {"name": "Anna", "company": "Alfa Srl", "is_consultant": 1}, L)
        conn.execute("INSERT INTO consultant_orders(consultant_id, title, hours_total, created_at, updated_at) VALUES (?, 'Vecchio', 10, '', '')", (anna["id"],))
        oid = conn.execute("SELECT id FROM consultant_orders").fetchone()[0]
        tid = conn.execute("INSERT INTO tasks(title, created_at, updated_at) VALUES ('Consulenza', '', '')").lastrowid
        conn.execute("INSERT INTO consultations(task_id, consultant_id, date_start, order_id, created_at, updated_at) "
                     "VALUES (?, ?, '2026-12-01', ?, '', '')", (tid, anna["id"], oid))
        conn.commit()
        conn.close()
        conn = app.open_db(path)
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT order_id FROM consultations").fetchone()[0], oid)
        o = crud.get_item(conn, "consultant_orders", oid)
        self.assertEqual((o["consultant_id"], o["company_name"]), (anna["id"], "Alfa Srl"))
        self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
