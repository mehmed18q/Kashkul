"""Deciding whether something that reached the clipboard belongs in the history.

``CapturePolicy`` runs a chain of rules; the first rule that objects names the
reason and the copy is ignored. Rules are independent and ordered, so adding a
new reason to skip a copy (an excluded pattern, say) is adding one rule.

Password managers mark what they copy with ``x-kde-passwordManagerHint:
secret``. GNOME keeps a copy of the clipboard when its owner exits and offers it
again *without* that mark, so a marked copy is also remembered here (as a keyed
hash that lives only in memory) and recognized when it comes back unmarked.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from kashkul.core.entries import Kind

SECRET_MEMORY_SECONDS = 15 * 60


@dataclass(frozen=True, slots=True)
class Captured:
    """Content read from the clipboard, before any decision about it."""

    kind: Kind
    digest: str
    text: str = ""
    image: bytes = b""  # PNG
    thumbnail: bytes = b""  # PNG, small enough for lists
    width: int = 0
    height: int = 0
    sensitive: bool = False  # marked as a secret by the program that copied it

    @property
    def size(self) -> int:
        return len(self.image) if self.kind is Kind.IMAGE else len(self.text.encode())


@dataclass(frozen=True, slots=True)
class CaptureContext:
    settings: dict
    last_digest: str  # the content captured (or copied by Kashkul) most recently


class SecretMemory:
    """Recently seen secrets, as keyed hashes that never leave this process."""

    def __init__(self, ttl: float = SECRET_MEMORY_SECONDS, clock: Callable[[], float] = time.monotonic):
        self._key = os.urandom(32)
        self._ttl = ttl
        self._clock = clock
        self._seen: dict[bytes, float] = {}

    def _fingerprint(self, text: str) -> bytes:
        return hmac.new(self._key, text.encode("utf-8", "surrogatepass"), hashlib.sha256).digest()

    def remember(self, text: str) -> None:
        self._forget_expired()
        self._seen[self._fingerprint(text)] = self._clock() + self._ttl

    def knows(self, text: str) -> bool:
        self._forget_expired()
        return self._fingerprint(text) in self._seen

    def _forget_expired(self) -> None:
        now = self._clock()
        for fingerprint in [f for f, until in self._seen.items() if until <= now]:
            del self._seen[fingerprint]


class CaptureRule(Protocol):
    def reason(self, content: Captured, context: CaptureContext) -> str | None:
        """Why ``content`` must not be recorded, or None when this rule has no objection."""


class RecordingPaused:
    def reason(self, content, context):
        return None if context.settings["recording"] else "paused"


class MarkedSecret:
    """Honor the password-manager mark, and remember the secret for its unmarked return."""

    def __init__(self, memory: SecretMemory):
        self._memory = memory

    def reason(self, content, context):
        if not (content.sensitive and context.settings["ignoreSensitive"]):
            return None
        if content.kind is Kind.TEXT:
            self._memory.remember(content.text)
        return "sensitive"


class RememberedSecret:
    def __init__(self, memory: SecretMemory):
        self._memory = memory

    def reason(self, content, context):
        known = content.kind is Kind.TEXT and self._memory.knows(content.text)
        return "sensitive" if known else None


class Blank:
    def reason(self, content, context):
        if content.kind is Kind.TEXT and not content.text.strip():
            return "empty"
        if content.kind is Kind.IMAGE and not content.image:
            return "empty"
        return None


class ImagesDisabled:
    def reason(self, content, context):
        disabled = content.kind is Kind.IMAGE and not context.settings["captureImages"]
        return "images-off" if disabled else None


class TooLarge:
    def reason(self, content, context):
        settings = context.settings
        limit = (
            settings["maxImageMB"] * 1024 * 1024
            if content.kind is Kind.IMAGE
            else settings["maxTextKB"] * 1024
        )
        return "too-large" if content.size > limit else None


class Repeated:
    """The same content again (GNOME re-offering it, or Kashkul's own copy) is not news."""

    def reason(self, content, context):
        return "repeat" if content.digest == context.last_digest else None


class CapturePolicy:
    def __init__(self, rules: Sequence[CaptureRule]):
        self._rules = tuple(rules)

    @classmethod
    def default(cls, memory: SecretMemory) -> CapturePolicy:
        return cls(
            (
                RecordingPaused(),
                MarkedSecret(memory),
                RememberedSecret(memory),
                Blank(),
                ImagesDisabled(),
                TooLarge(),
                Repeated(),
            )
        )

    def reason(self, content: Captured, context: CaptureContext) -> str | None:
        """None when ``content`` should be recorded, otherwise the first objection."""
        for rule in self._rules:
            objection = rule.reason(content, context)
            if objection:
                return objection
        return None
