"""Avvio automatico: l'attività pianificata di Windows avvia il server all'accesso e lo ricontrolla
ogni pochi minuti (si chiama con --auto). Se l'utente lo ha fermato con «install.ps1 -Stop»,
nella cartella dati c'è il file FERMO: finché il PC non viene riavviato i controlli non lo riaccendono.
Un avvio fatto a mano (collegamento «Avvia Plancia» o install.ps1) toglie il fermo.
"""
import ctypes
import sys
import time
from pathlib import Path

STOP_FILE = "FERMO"


def boot_time():
    """Ora (epoch) dell'ultimo avvio del PC, o None se non si riesce a saperla."""
    try:
        if sys.platform == "win32":
            uptime = ctypes.windll.kernel32.GetTickCount64() / 1000  # type: ignore[attr-defined]
        else:
            uptime = float(Path("/proc/uptime").read_text().split()[0])
        return time.time() - uptime
    except Exception:
        return None


def stopped_by_user(data_dir: Path, boot=None) -> bool:
    """C'è un fermo valido? (Creato dopo l'ultimo avvio del PC.)"""
    flag = Path(data_dir) / STOP_FILE
    if not flag.exists():
        return False
    boot = boot_time() if boot is None else boot
    return boot is None or flag.stat().st_mtime >= boot


def clear_stop(data_dir: Path):
    try:
        (Path(data_dir) / STOP_FILE).unlink(missing_ok=True)
    except OSError:
        pass
