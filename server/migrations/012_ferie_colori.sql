-- Ferie e assenze dei consulenti (giorni che non contano nelle ore delle consulenze); colore delle procedure.
CREATE TABLE consultant_absences (
    id INTEGER PRIMARY KEY,
    consultant_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    date_from TEXT NOT NULL,
    date_to TEXT,
    kind TEXT NOT NULL DEFAULT 'ferie' CHECK (kind IN ('ferie', 'malattia', 'permesso', 'altro')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_consultant_absences ON consultant_absences(consultant_id, date_from);
ALTER TABLE procedures ADD COLUMN color TEXT NOT NULL DEFAULT 'nessuno';
