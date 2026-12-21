-- Contratti di una società: un ordine può essere di un consulente oppure della sua società
-- (vale per tutti i consulenti di quella società). consultant_id diventa facoltativo.
CREATE TABLE consultant_orders_new (
    id INTEGER PRIMARY KEY,
    consultant_id INTEGER REFERENCES contacts(id) ON DELETE CASCADE,
    company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    date_from TEXT,
    date_to TEXT,
    budget_kind TEXT NOT NULL DEFAULT 'ore' CHECK (budget_kind IN ('ore', 'euro')),
    hours_total REAL,
    amount_total REAL,
    hourly_rate REAL,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
INSERT INTO consultant_orders_new (id, consultant_id, company_id, customer_id, title, date_from, date_to, budget_kind,
                                   hours_total, amount_total, hourly_rate, notes, created_at, updated_at)
    SELECT o.id, o.consultant_id,
           (SELECT cm.id FROM companies cm JOIN contacts co ON casefold(cm.name) = casefold(trim(co.company)) WHERE co.id = o.consultant_id),
           o.customer_id, o.title, o.date_from, o.date_to, o.budget_kind, o.hours_total, o.amount_total, o.hourly_rate, o.notes,
           o.created_at, o.updated_at
    FROM consultant_orders o;
-- eliminare la vecchia tabella azzera consultations.order_id (ON DELETE SET NULL): lo si rimette dopo
CREATE TEMP TABLE _order_links AS SELECT id, order_id FROM consultations WHERE order_id IS NOT NULL;
DROP TABLE consultant_orders;
ALTER TABLE consultant_orders_new RENAME TO consultant_orders;
CREATE INDEX idx_consultant_orders_consultant ON consultant_orders(consultant_id);
CREATE INDEX idx_consultant_orders_company ON consultant_orders(company_id);
UPDATE consultations SET order_id = (SELECT l.order_id FROM _order_links l WHERE l.id = consultations.id)
    WHERE id IN (SELECT id FROM _order_links);
DROP TABLE _order_links;
