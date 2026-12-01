"""Password generation and a rough strength estimate for the password editor."""

from __future__ import annotations

import math
import secrets
import string

SYMBOLS = "!@#$%^&*()-_=+[]{};:,.?/"
AMBIGUOUS = set("Il1O0o")


def generate(length: int = 20, *, symbols: bool = True, digits: bool = True) -> str:
    """A random password with at least one character from every chosen class."""
    length = max(8, min(128, int(length)))
    classes = [string.ascii_lowercase, string.ascii_uppercase]
    if digits:
        classes.append(string.digits)
    if symbols:
        classes.append(SYMBOLS)
    classes = ["".join(c for c in chars if c not in AMBIGUOUS) for chars in classes]
    alphabet = "".join(classes)
    while True:
        candidate = "".join(secrets.choice(alphabet) for _ in range(length))
        if all(any(c in chars for c in candidate) for chars in classes):
            return candidate


def strength(password: str) -> dict:
    """Estimated entropy in bits and a 0–4 score (weak … excellent)."""
    pools = (
        (string.ascii_lowercase, 26),
        (string.ascii_uppercase, 26),
        (string.digits, 10),
    )
    pool = sum(size for chars, size in pools if any(c in chars for c in password))
    if any(not c.isascii() or (not c.isalnum()) for c in password):
        pool += 33
    unique = len(set(password))
    bits = round(min(len(password), unique * 2) * math.log2(pool), 1) if pool else 0.0
    score = 0 if bits < 28 else 1 if bits < 45 else 2 if bits < 64 else 3 if bits < 90 else 4
    return {"bits": bits, "score": score}
