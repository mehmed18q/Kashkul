"""The entry: one thing Kashkul keeps, whether copied, typed in, secret or a card.

An entry is *kept* (never trimmed by retention) when it is pinned, a secret,
added by hand, or given a title or note: anything the user cared about. Plain
copies are history and age out according to the settings.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field, replace
from enum import StrEnum

from kashkul.core import cards, formats

PREVIEW_CHARS = 360
PREVIEW_LINES = 8
TITLE_LIMIT = 200
NOTE_LIMIT = 4000


class Kind(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    SECRET = "secret"
    CARD = "card"  # named fields; see kashkul.core.cards


CLIPS = (Kind.TEXT, Kind.IMAGE)  # what the clipboard gives; the history lists only these


class Origin(StrEnum):
    COPIED = "copied"
    MANUAL = "manual"


@dataclass(frozen=True, slots=True)
class ImageInfo:
    width: int = 0
    height: int = 0
    size: int = 0  # bytes of the stored PNG


@dataclass(frozen=True, slots=True)
class SecretInfo:
    """The visible part of a secret; the value itself only exists encrypted."""

    username: str = ""
    url: str = ""


@dataclass(frozen=True, slots=True)
class Entry:
    id: str
    kind: Kind
    origin: Origin
    created_at: float
    copied_at: float
    text: str = ""
    format: str = formats.TEXT
    format_locked: bool = False  # chosen by the user, so detection must not change it
    title: str = ""
    note: str = ""
    pinned: bool = False
    copies: int = 1
    digest: str = ""
    image: ImageInfo = field(default_factory=ImageInfo)
    secret: SecretInfo = field(default_factory=SecretInfo)

    @property
    def kept(self) -> bool:
        return (
            self.pinned
            or self.kind is Kind.SECRET
            or self.origin is Origin.MANUAL
            or bool(self.title or self.note)
        )

    @property
    def saved(self) -> bool:
        """Curated by the user: typed in, titled or annotated (secrets and cards have their own views)."""
        return self.kind in CLIPS and (self.origin is Origin.MANUAL or bool(self.title or self.note))

    def with_changes(self, **changes) -> Entry:
        return replace(self, **changes)


def new_id() -> str:
    return uuid.uuid4().hex


def text_digest(text: str) -> str:
    return hashlib.sha256(b"text\0" + text.encode("utf-8", "surrogatepass")).hexdigest()


def image_digest(pixels: bytes, width: int, height: int) -> str:
    """Identify an image by its pixels, so a re-encoded copy is still the same image."""
    header = f"image\0{width}x{height}\0".encode()
    return hashlib.sha256(header + pixels).hexdigest()


def clean_title(value) -> str:
    return " ".join(str(value or "").split())[:TITLE_LIMIT]


def clean_note(value) -> str:
    return str(value or "").strip()[:NOTE_LIMIT]


def preview(text: str) -> tuple[str, bool]:
    """A short excerpt for lists and whether the text was shortened."""
    lines = text.splitlines()
    excerpt = "\n".join(lines[:PREVIEW_LINES])
    shortened = len(lines) > PREVIEW_LINES
    if len(excerpt) > PREVIEW_CHARS:
        excerpt, shortened = excerpt[:PREVIEW_CHARS].rstrip(), True
    return excerpt, shortened


def summary(entry: Entry) -> dict:
    """The list representation: everything except long content and secret values."""
    data = {
        "id": entry.id,
        "kind": entry.kind.value,
        "origin": entry.origin.value,
        "format": entry.format,
        "title": entry.title,
        "note": entry.note,
        "pinned": entry.pinned,
        "kept": entry.kept,
        "saved": entry.saved,
        "copies": entry.copies,
        "created": int(entry.created_at * 1000),
        "copied": int(entry.copied_at * 1000),
    }
    if entry.kind is Kind.TEXT:
        excerpt, shortened = preview(entry.text)
        data.update(
            preview=excerpt,
            shortened=shortened,
            length=len(entry.text),
            lines=entry.text.count("\n") + 1,
        )
    elif entry.kind is Kind.IMAGE:
        data.update(width=entry.image.width, height=entry.image.height, size=entry.image.size)
    elif entry.kind is Kind.CARD:
        groups = cards.load(entry.text)
        data.update(groups=cards.as_dicts(groups), fields=cards.count(groups))
    else:
        data.update(username=entry.secret.username, url=entry.secret.url)
    return data


def details(entry: Entry) -> dict:
    """The full representation for viewing and editing (still without secret values)."""
    data = summary(entry)
    if entry.kind is Kind.TEXT:
        data["text"] = entry.text
        data["formatLocked"] = entry.format_locked
    return data
