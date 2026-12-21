-- Calendario di Outlook classico letto in Plancia (copia in sola lettura) e consulenze nate dagli appuntamenti.
CREATE TABLE outlook_events (
    id INTEGER PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,          -- id globale dell'appuntamento + giorno (le ripetizioni hanno lo stesso id)
    gid TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    start TEXT NOT NULL,
    end TEXT,
    all_day INTEGER NOT NULL DEFAULT 0,
    location TEXT NOT NULL DEFAULT '',
    organizer TEXT NOT NULL DEFAULT '',
    attendees TEXT NOT NULL DEFAULT '',
    categories TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    busy INTEGER NOT NULL DEFAULT 2,
    recurring INTEGER NOT NULL DEFAULT 0,
    cancelled INTEGER NOT NULL DEFAULT 0,
    ignored INTEGER NOT NULL DEFAULT 0,  -- da non trasformare in consulenza
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_outlook_events_start ON outlook_events(start);
CREATE INDEX idx_outlook_events_gid ON outlook_events(gid);

ALTER TABLE consultations ADD COLUMN outlook_key TEXT;
-- '' oppure 'sparito' (l'appuntamento non c'è più in Outlook)
ALTER TABLE consultations ADD COLUMN outlook_state TEXT NOT NULL DEFAULT '';
CREATE UNIQUE INDEX idx_consultations_outlook ON consultations(outlook_key) WHERE outlook_key IS NOT NULL;

-- parole che riconoscono gli appuntamenti di Outlook di questo modello (oggetto o partecipanti), separate da virgola
ALTER TABLE consultation_templates ADD COLUMN outlook_match TEXT NOT NULL DEFAULT '';
