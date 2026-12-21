-- Consulenti: ore fisse per giornata, ordini/contratti con budget, modelli di consulenza, ogni N settimane.
ALTER TABLE contacts ADD COLUMN hours_per_day REAL;

CREATE TABLE consultant_orders (
    id INTEGER PRIMARY KEY,
    consultant_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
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
CREATE INDEX idx_consultant_orders_consultant ON consultant_orders(consultant_id);

CREATE TABLE consultation_templates (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    consultant_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    title TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    activities TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    next_mode TEXT NOT NULL DEFAULT 'nessuna' CHECK (next_mode IN ('nessuna', 'settimana', 'mese')),
    next_weeks INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- ore della consulenza: NULL = giornate lavorative × ore fisse del consulente
ALTER TABLE consultations ADD COLUMN hours REAL;
-- ordine su cui contano le ore: NULL = quello del consulente che copre la data
ALTER TABLE consultations ADD COLUMN order_id INTEGER REFERENCES consultant_orders(id) ON DELETE SET NULL;
ALTER TABLE consultations ADD COLUMN template_id INTEGER REFERENCES consultation_templates(id) ON DELETE SET NULL;
-- con next_mode = 'settimana': ogni quante settimane (2 = settimane alterne)
ALTER TABLE consultations ADD COLUMN next_weeks INTEGER NOT NULL DEFAULT 1;
