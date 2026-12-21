"""Cifratura dei backup con una password (componente «cryptography», installato da install.ps1).

Formato dei file cifrati: «PLANCIA1» + sale (16 byte) + token Fernet (AES-128 in CBC con HMAC-SHA256).
La chiave nasce dalla password con scrypt e il sale scritto nel file: per ripristinare su un altro PC
basta la password. Su questo PC la chiave resta nelle impostazioni (non esportate), così i backup
giornalieri si cifrano da soli.
"""
import base64
import os

from .crud import ValidationError

MAGIC = b"PLANCIA1"
SALT_LEN = 16
MIN_PASSWORD = 8


def available() -> bool:
    try:
        import cryptography.fernet  # noqa: F401
        return True
    except ImportError:
        return False


def _need():
    if not available():
        raise ValidationError("Per i backup cifrati serve il componente «cryptography»: rilancia install.ps1, lo installa da solo")


def derive_key(password: str, salt: bytes) -> bytes:
    """Chiave Fernet (base64) dalla password: scrypt, costoso apposta contro i tentativi a raffica."""
    _need()
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    raw = Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode("utf-8"))
    return base64.urlsafe_b64encode(raw)


def new_key(password: str):
    """(chiave, sale) per una password nuova."""
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        raise ValidationError(f"La password dei backup deve avere almeno {MIN_PASSWORD} caratteri")
    salt = os.urandom(SALT_LEN)
    return derive_key(password, salt), salt


def is_encrypted(blob: bytes) -> bool:
    return blob[:len(MAGIC)] == MAGIC


def encrypt(data: bytes, key: bytes, salt: bytes) -> bytes:
    _need()
    from cryptography.fernet import Fernet
    return MAGIC + salt + Fernet(key).encrypt(data)


def decrypt(blob: bytes, key: bytes = None, salt: bytes = None, password: str = None) -> bytes:
    """Decifra con la chiave di questo PC (se il sale coincide) oppure con la password."""
    _need()
    from cryptography.fernet import Fernet, InvalidToken
    if not is_encrypted(blob):
        raise ValidationError("Il file non è un backup cifrato di Plancia")
    file_salt, token = blob[len(MAGIC):len(MAGIC) + SALT_LEN], blob[len(MAGIC) + SALT_LEN:]
    if password:
        use = derive_key(password, file_salt)
    elif key and salt == file_salt:
        use = key
    else:
        raise ValidationError("Questo backup è stato cifrato con un'altra password: scrivila per aprirlo")
    try:
        return Fernet(use).decrypt(token)
    except InvalidToken:
        raise ValidationError("Password sbagliata, oppure il file è danneggiato")
