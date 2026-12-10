"""Views and queries: what the interface asks the repository for.

A view is a declarative ``Filter`` (a specification); the repository translates
it into storage queries, so the domain never sees SQL. Adding a view to the
sidebar is adding one entry to ``VIEWS``.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from kashkul.core.entries import CLIPS, Kind

MAX_PAGE = 500
SORTS = ("recent", "created", "copies", "title")


@dataclass(frozen=True, slots=True)
class Filter:
    kinds: tuple[Kind, ...] = ()  # empty: any kind
    formats: tuple[str, ...] = ()  # empty: any format
    pinned: bool | None = None
    saved: bool | None = None


@dataclass(frozen=True, slots=True)
class View:
    key: str
    filter: Filter


VIEWS: dict[str, View] = {
    view.key: view
    for view in (
        View("all", Filter(kinds=CLIPS)),
        View("pinned", Filter(pinned=True)),
        View("saved", Filter(kinds=CLIPS, saved=True)),
        View("secrets", Filter(kinds=(Kind.SECRET,))),
        View("cards", Filter(kinds=(Kind.CARD,))),
        View("text", Filter(kinds=(Kind.TEXT,), formats=("text", "number", "email"))),
        View("links", Filter(kinds=(Kind.TEXT,), formats=("link",))),
        View("commands", Filter(kinds=(Kind.TEXT,), formats=("command", "code", "json", "path"))),
        View("colors", Filter(kinds=(Kind.TEXT,), formats=("color",))),
        View("images", Filter(kinds=(Kind.IMAGE,))),
    )
}


@dataclass(frozen=True, slots=True)
class EntryQuery:
    view: str = "all"
    search: str = ""
    sort: str = "recent"
    limit: int = 200
    offset: int = 0

    @classmethod
    def from_params(cls, params: dict) -> EntryQuery:
        """Build a query from untrusted interface parameters, clamping every field."""
        view = params.get("view") if params.get("view") in VIEWS else "all"
        sort = params.get("sort") if params.get("sort") in SORTS else "recent"
        limit = _bounded(params.get("limit"), 200, 1, MAX_PAGE)
        offset = _bounded(params.get("offset"), 0, 0, 10_000_000)
        return cls(view, str(params.get("search") or "")[:500], sort, limit, offset)

    @property
    def terms(self) -> list[str]:
        return [fold(term) for term in self.search.split()]


def _bounded(value, default: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


_FOLD = str.maketrans(
    {
        "ي": "ی",
        "ى": "ی",
        "ك": "ک",
        "ة": "ه",
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ۀ": "ه",
        "‌": "",  # zero-width non-joiner: "می‌شود" and "میشود" are the same word
        "‏": "",
        "‎": "",
    }
)


def fold(text: str) -> str:
    """Normalize for matching: case, Arabic/Persian letter variants, diacritics, digits."""
    decomposed = unicodedata.normalize("NFKD", text.casefold().translate(_FOLD))
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c for c in stripped)
