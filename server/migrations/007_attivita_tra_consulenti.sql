-- Consulenze: le attività non chiuse possono passare a un altro consulente quando si chiude la giornata.
ALTER TABLE consultations ADD COLUMN carry_to_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL;
