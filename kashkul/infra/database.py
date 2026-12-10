"""The entry repository: one SQLite file (WAL), schema migrations and queries.

Images live in their own table so lists never load pixels, and secret values are
stored only as ciphertext produced by the vault. Deleting marks rows first
(``deleted_at``) so an Undo can restore them; ``purge_deleted`` removes them.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

from kashkul.core.entries import Entry, ImageInfo, Kind, Origin, SecretInfo
from kashkul.core.queries import VIEWS, EntryQuery, Filter, fold
from kashkul.core.retention import Candidate

SEARCH_SCAN_CHARS = 20_000  # longer texts are searched by their beginning only
ID_CHUNK = 500  # ids per statement; SQLite limits the parameters of one statement
_MIGRATIONS = (
    """
    CREATE TABLE entries (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        origin TEXT NOT NULL,
        text TEXT NOT NULL DEFAULT '',
        format TEXT NOT NULL DEFAULT 'text',
        format_locked INTEGER NOT NULL DEFAULT 0,
        title TEXT NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '',
        pinned INTEGER NOT NULL DEFAULT 0,
        copies INTEGER NOT NULL DEFAULT 1,
        digest TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL,
        copied_at REAL NOT NULL,
        deleted_at REAL,
        width INTEGER NOT NULL DEFAULT 0,
        height INTEGER NOT NULL DEFAULT 0,
        size INTEGER NOT NULL DEFAULT 0,
        username TEXT NOT NULL DEFAULT '',
        url TEXT NOT NULL DEFAULT '',
        secret BLOB
    );
    CREATE INDEX entries_copied ON entries (deleted_at, copied_at DESC);
    CREATE INDEX entries_digest ON entries (digest) WHERE digest != '';
    CREATE TABLE images (
        entry_id TEXT PRIMARY KEY REFERENCES entries (id) ON DELETE CASCADE,
        png BLOB NOT NULL,
        thumbnail BLOB NOT NULL
    );
    CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """,
)
_SORTS = {
    "recent": "copied_at DESC",
    "created": "created_at DESC",
    "copies": "copies DESC, copied_at DESC",
    "title": "CASE WHEN title = '' THEN 1 ELSE 0 END, title COLLATE NOCASE, copied_at DESC",
}
_SAVED = "(kind IN ('text', 'image') AND (origin = 'manual' OR title != '' OR note != ''))"
_COLUMNS = (
    "id, kind, origin, text, format, format_locked, title, note, pinned, copies, digest, "
    "created_at, copied_at, width, height, size, username, url"
)


def _chunks(ids: Iterable[str]) -> Iterator[list[str]]:
    ids = list(ids)
    for start in range(0, len(ids), ID_CHUNK):
        yield ids[start : start + ID_CHUNK]


def _marks(ids: list[str]) -> str:
    return ",".join("?" * len(ids))


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class EntryRepository:
    """All persistence of entries. Not thread-safe: use it from one thread."""

    def __init__(self, path: Path | str):
        self.path = Path(path) if path != ":memory:" else None
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.create_function("fold", 1, lambda value: fold(value or ""), deterministic=True)
        self._db.execute("PRAGMA foreign_keys = ON")
        if self.path:
            self._db.execute("PRAGMA journal_mode = WAL")
            self._db.execute("PRAGMA synchronous = NORMAL")
            self.path.chmod(0o600)
        self._migrate()

    def close(self):
        self._db.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield self._db
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def _migrate(self):
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        for number, script in enumerate(_MIGRATIONS[version:], start=version + 1):
            with self._transaction() as db:
                for statement in filter(str.strip, script.split(";")):
                    db.execute(statement)
                db.execute(f"PRAGMA user_version = {number}")

    # ------------------------------------------------------------ reading

    @staticmethod
    def _entry(row: sqlite3.Row) -> Entry:
        return Entry(
            id=row["id"],
            kind=Kind(row["kind"]),
            origin=Origin(row["origin"]),
            created_at=row["created_at"],
            copied_at=row["copied_at"],
            text=row["text"],
            format=row["format"],
            format_locked=bool(row["format_locked"]),
            title=row["title"],
            note=row["note"],
            pinned=bool(row["pinned"]),
            copies=row["copies"],
            digest=row["digest"],
            image=ImageInfo(row["width"], row["height"], row["size"]),
            secret=SecretInfo(row["username"], row["url"]),
        )

    def get(self, entry_id: str) -> Entry | None:
        row = self._db.execute(
            f"SELECT {_COLUMNS} FROM entries WHERE id = ? AND deleted_at IS NULL", (entry_id,)
        ).fetchone()
        return self._entry(row) if row else None

    def find_by_digest(self, digest: str) -> Entry | None:
        row = self._db.execute(
            f"SELECT {_COLUMNS} FROM entries WHERE digest = ? AND deleted_at IS NULL "
            "ORDER BY copied_at DESC LIMIT 1",
            (digest,),
        ).fetchone()
        return self._entry(row) if row else None

    def latest(self) -> Entry | None:
        row = self._db.execute(
            f"SELECT {_COLUMNS} FROM entries WHERE deleted_at IS NULL AND kind IN ('text', 'image') "
            "ORDER BY copied_at DESC LIMIT 1"
        ).fetchone()
        return self._entry(row) if row else None

    @staticmethod
    def _where(view_filter: Filter, terms: list[str]) -> tuple[str, list]:
        clauses, args = ["deleted_at IS NULL"], []
        if view_filter.kinds:
            clauses.append(f"kind IN ({','.join('?' * len(view_filter.kinds))})")
            args += [kind.value for kind in view_filter.kinds]
        if view_filter.formats:
            clauses.append(f"format IN ({','.join('?' * len(view_filter.formats))})")
            args += list(view_filter.formats)
        if view_filter.pinned is not None:
            clauses.append("pinned = ?")
            args.append(int(view_filter.pinned))
        if view_filter.saved is not None:
            clauses.append(_SAVED if view_filter.saved else f"NOT {_SAVED}")
        for term in terms:
            pattern = f"%{_escape_like(term)}%"
            clauses.append(
                "(fold(title) LIKE ? ESCAPE '\\' OR fold(note) LIKE ? ESCAPE '\\' "
                f"OR fold(substr(text, 1, {SEARCH_SCAN_CHARS})) LIKE ? ESCAPE '\\' "
                "OR fold(username) LIKE ? ESCAPE '\\' OR fold(url) LIKE ? ESCAPE '\\')"
            )
            args += [pattern] * 5
        return " AND ".join(clauses), args

    def query(self, query: EntryQuery) -> tuple[list[Entry], int]:
        """One page of the view in the query's order, and the number of matching entries."""
        where, args = self._where(VIEWS[query.view].filter, query.terms)
        total = self._db.execute(f"SELECT COUNT(*) FROM entries WHERE {where}", args).fetchone()[0]
        rows = self._db.execute(
            f"SELECT {_COLUMNS} FROM entries WHERE {where} ORDER BY {_SORTS[query.sort]} LIMIT ? OFFSET ?",
            [*args, query.limit, query.offset],
        ).fetchall()
        return [self._entry(row) for row in rows], total

    def counts(self) -> dict[str, int]:
        """Entries in every view, for the sidebar."""
        counts = {}
        for key, view in VIEWS.items():
            where, args = self._where(view.filter, [])
            counts[key] = self._db.execute(f"SELECT COUNT(*) FROM entries WHERE {where}", args).fetchone()[0]
        return counts

    def unkept(self) -> list[Candidate]:
        rows = self._db.execute(
            "SELECT id, copied_at FROM entries WHERE deleted_at IS NULL AND pinned = 0 "
            "AND kind != 'secret' AND origin = 'copied' AND title = '' AND note = ''"
        ).fetchall()
        return [Candidate(row["id"], row["copied_at"]) for row in rows]

    def image(self, entry_id: str, thumbnail: bool = False) -> bytes | None:
        column = "thumbnail" if thumbnail else "png"
        row = self._db.execute(f"SELECT {column} FROM images WHERE entry_id = ?", (entry_id,)).fetchone()
        return bytes(row[0]) if row else None

    def secret(self, entry_id: str) -> bytes | None:
        row = self._db.execute(
            "SELECT secret FROM entries WHERE id = ? AND kind = 'secret' AND deleted_at IS NULL",
            (entry_id,),
        ).fetchone()
        return bytes(row[0]) if row and row[0] is not None else None

    def secret_ids(self) -> list[str]:
        rows = self._db.execute("SELECT id FROM entries WHERE kind = 'secret' AND secret IS NOT NULL")
        return [row[0] for row in rows]

    # ------------------------------------------------------------ writing

    def add(self, entry: Entry, *, png: bytes = b"", thumbnail: bytes = b"", secret: bytes | None = None):
        with self._transaction() as db:
            db.execute(
                f"INSERT INTO entries ({_COLUMNS}, secret) VALUES ({','.join('?' * 19)})",
                (
                    entry.id,
                    entry.kind.value,
                    entry.origin.value,
                    entry.text,
                    entry.format,
                    int(entry.format_locked),
                    entry.title,
                    entry.note,
                    int(entry.pinned),
                    entry.copies,
                    entry.digest,
                    entry.created_at,
                    entry.copied_at,
                    entry.image.width,
                    entry.image.height,
                    entry.image.size,
                    entry.secret.username,
                    entry.secret.url,
                    secret,
                ),
            )
            if entry.kind is Kind.IMAGE:
                db.execute("INSERT INTO images VALUES (?, ?, ?)", (entry.id, png, thumbnail))

    def update(self, entry: Entry, *, secret: bytes | None = None):
        """Save the editable fields of ``entry`` (and a new secret value when given)."""
        with self._transaction() as db:
            db.execute(
                "UPDATE entries SET text = ?, format = ?, format_locked = ?, title = ?, note = ?, "
                "pinned = ?, copies = ?, digest = ?, copied_at = ?, username = ?, url = ? WHERE id = ?",
                (
                    entry.text,
                    entry.format,
                    int(entry.format_locked),
                    entry.title,
                    entry.note,
                    int(entry.pinned),
                    entry.copies,
                    entry.digest,
                    entry.copied_at,
                    entry.secret.username,
                    entry.secret.url,
                    entry.id,
                ),
            )
            if secret is not None:
                db.execute("UPDATE entries SET secret = ? WHERE id = ?", (secret, entry.id))

    def set_pinned(self, ids: Iterable[str], pinned: bool) -> int:
        changed = 0
        with self._transaction() as db:
            for chunk in _chunks(ids):
                cursor = db.execute(
                    f"UPDATE entries SET pinned = ? WHERE id IN ({_marks(chunk)})", [int(pinned), *chunk]
                )
                changed += cursor.rowcount
        return changed

    def mark_deleted(self, ids: Iterable[str], at: float | None = None) -> list[str]:
        """Mark entries deleted (restorable); returns the ids that existed."""
        at = at or time.time()
        found = []
        with self._transaction() as db:
            for chunk in _chunks(ids):
                rows = db.execute(
                    f"SELECT id FROM entries WHERE id IN ({_marks(chunk)}) AND deleted_at IS NULL", chunk
                )
                found += [row[0] for row in rows]
                db.execute(f"UPDATE entries SET deleted_at = ? WHERE id IN ({_marks(chunk)})", [at, *chunk])
        return found

    def restore(self, ids: Iterable[str]) -> int:
        restored = 0
        with self._transaction() as db:
            for chunk in _chunks(ids):
                cursor = db.execute(
                    f"UPDATE entries SET deleted_at = NULL WHERE id IN ({_marks(chunk)})", chunk
                )
                restored += cursor.rowcount
        return restored

    def purge_deleted(self, older_than: float) -> int:
        with self._transaction() as db:
            cursor = db.execute(
                "DELETE FROM entries WHERE deleted_at IS NOT NULL AND deleted_at < ?", (older_than,)
            )
        return cursor.rowcount

    def delete_now(self, ids: Iterable[str]) -> int:
        deleted = 0
        with self._transaction() as db:
            for chunk in _chunks(ids):
                deleted += db.execute(f"DELETE FROM entries WHERE id IN ({_marks(chunk)})", chunk).rowcount
        return deleted

    def replace_secrets(self, values: dict[str, bytes]):
        """Store re-encrypted secret values together (used when the vault key changes)."""
        with self._transaction() as db:
            db.executemany("UPDATE entries SET secret = ? WHERE id = ?", [(v, k) for k, v in values.items()])

    # ------------------------------------------------------------ metadata

    def meta(self, key: str) -> str | None:
        row = self._db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str):
        with self._transaction() as db:
            db.execute(
                "INSERT INTO meta VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
