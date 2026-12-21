"""L'utente unico di Plancia (id 1): a lui appartengono task, ore e preferenze."""
from .crud import now_iso


def ensure_local_user(conn):
    """Crea l'utente al primo avvio."""
    if not conn.execute("SELECT 1 FROM users").fetchone():
        conn.execute("INSERT INTO users (id, name, username, role, created_at, updated_at) VALUES (1, 'Io', 'io', 'admin', ?, ?)",
                     (now_iso(), now_iso()))


def public_user(u: dict) -> dict:
    return {k: u.get(k) for k in ("id", "name", "username", "role", "color")}
