-- Appuntamenti di Outlook tolti da Plancia (restano in Outlook): una sola occorrenza (key) o tutta la serie (key NULL).
CREATE TABLE outlook_hidden (
    id INTEGER PRIMARY KEY,
    gid TEXT NOT NULL,
    key TEXT,
    subject TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX outlook_hidden_gid ON outlook_hidden(gid);
ALTER TABLE outlook_events ADD COLUMN calendar TEXT;
