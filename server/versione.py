"""Versione installata e aggiornamenti.

La versione installata si legge da data/versione.json (lo scrive aggiorna.ps1) oppure, se la cartella
è un clone git, da .git. L'ultima versione pubblicata si chiede a GitHub. L'aggiornamento dall'app
avvia aggiorna.ps1 in un processo separato, che ferma il server, aggiorna il codice e lo riavvia.
"""
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen

from .crud import ValidationError

REPO = "sbarbaorama/plancia"
BRANCH = "main"
CHECK_TTL = 6 * 3600
_cache = {}
_lock = threading.Lock()


def _git_sha(root: Path):
    head = root / ".git" / "HEAD"
    try:
        ref = head.read_text().strip()
        if ref.startswith("ref: "):
            name = ref[5:]
            f = root / ".git" / name
            if f.is_file():
                return f.read_text().strip()
            packed = root / ".git" / "packed-refs"
            for line in packed.read_text().splitlines() if packed.is_file() else []:
                if line.endswith(" " + name):
                    return line.split()[0]
            return None
        return ref or None
    except OSError:
        return None


def installed(root: Path, data_dir: Path) -> dict:
    """{"sha", "date", "source"}; sha None se non si sa (cartella copiata a mano)."""
    f = Path(data_dir) / "versione.json"
    if f.is_file():
        try:
            v = json.loads(f.read_text(encoding="utf-8"))
            if v.get("sha"):
                return {"sha": v["sha"], "date": v.get("date"), "source": "aggiorna.ps1"}
        except (OSError, ValueError):
            pass
    sha = _git_sha(Path(root))
    return {"sha": sha, "date": None, "source": "git" if sha else None}


def _fetch_latest():
    req = Request(f"https://api.github.com/repos/{REPO}/commits/{BRANCH}",
                  headers={"User-Agent": "Plancia", "Accept": "application/vnd.github+json"})
    with urlopen(req, timeout=8) as r:  # noqa: S310 (indirizzo fisso https)
        c = json.loads(r.read(2_000_000))
    return {"sha": c["sha"], "date": c["commit"]["committer"]["date"],
            "message": c["commit"]["message"].splitlines()[0][:200]}


fetch_latest = _fetch_latest  # le prove la sostituiscono


def check(root: Path, data_dir: Path, refresh=False) -> dict:
    inst = installed(root, data_dir)
    now = time.time()
    with _lock:
        hit = _cache.get("latest")
    if hit and not refresh and now - hit[0] < CHECK_TTL:
        latest = hit[1]
    else:
        try:
            latest = fetch_latest()
        except Exception as e:  # senza internet: si dice e basta
            return {"installed": inst, "latest": None, "update_available": False,
                    "error": f"GitHub non raggiungibile ({e.__class__.__name__})"}
        with _lock:
            _cache["latest"] = (now, latest)
    available = inst["sha"] is None or inst["sha"] != latest["sha"]
    return {"installed": inst, "latest": latest, "update_available": available, "error": None}


def run_update(root: Path):
    """Avvia aggiorna.ps1 staccato dal server (che verrà fermato e riavviato dallo script)."""
    script = Path(root) / "aggiorna.ps1"
    if sys.platform != "win32":
        raise ValidationError("L'aggiornamento dall'app funziona su Windows: altrove usa git pull o aggiorna.ps1")
    if not script.is_file():
        raise ValidationError("aggiorna.ps1 non trovato nella cartella di Plancia")
    flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Silenzioso"],
                     cwd=str(root), creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"started": True}


def update_log(data_dir: Path, lines=60) -> str:
    f = Path(data_dir) / "aggiornamento.log"
    if not f.is_file():
        return ""
    raw = f.read_bytes()[-40000:]
    # Start-Transcript di Windows PowerShell può scrivere in UTF-16: lo si riconosce dagli zeri
    text = raw.decode("utf-16-le", "replace") if raw.count(b"\x00") > len(raw) // 4 else raw.decode("utf-8", "replace")
    return "\n".join(text.replace("\ufeff", "").splitlines()[-lines:])
