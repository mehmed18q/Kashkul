"""Which history entries have aged out.

Only plain copies age out; kept entries (pinned, titled, typed in, secrets) are
never touched. Two limits apply together: a count and an age; zero turns a
limit off.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

DAY = 86_400


@dataclass(frozen=True, slots=True)
class Candidate:
    """The little retention needs to know about an unkept entry."""

    id: str
    copied_at: float


def expired(candidates: Iterable[Candidate], *, limit: int, days: int, now: float) -> list[str]:
    """Ids beyond the newest ``limit`` entries or not copied within ``days``."""
    newest_first = sorted(candidates, key=lambda c: c.copied_at, reverse=True)
    cutoff = now - days * DAY if days > 0 else None
    doomed = []
    for position, candidate in enumerate(newest_first):
        over_limit = limit > 0 and position >= limit
        too_old = cutoff is not None and candidate.copied_at < cutoff
        if over_limit or too_old:
            doomed.append(candidate.id)
    return doomed
