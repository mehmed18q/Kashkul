"""Cards: named values kept together, such as the IDs and handles of one account.

A card is an entry whose content is a list of groups; a group is an optional
heading over fields, and a field is a name the user chose and its value. Every
value can be copied on its own.

The groups are stored in the entry's text as compact JSON arrays,
``[["Basalam", [["User Id", "26335642"], ...]], ...]``, so searching the text
finds names and values (and no structural words such as "key" or "value").

A card can also be written as plain text, which is how it is typed or pasted
in the editor and what copying the whole card puts on the clipboard::

    * Basalam:
    - User Id: 26335642
    - Username: @salamgold
    * Salam Gold:
    - User Id: 6866681
"""

from __future__ import annotations

import json
import re

MAX_GROUPS = 50
MAX_FIELDS = 300  # in the whole card
NAME_LIMIT = 200
VALUE_LIMIT = 1000

Field = tuple[str, str]  # (name, value)
Group = tuple[str, tuple[Field, ...]]  # (title, fields)

_BULLET = re.compile(r"^(?:[-–+*]\s+|•\s*)")
# The first ":" that is not the start of "://", or a tab, separates a name from its value.
_SEPARATOR = re.compile(r":(?!//)|\t")


def _name(value) -> str:
    return " ".join(str(value or "").split())[:NAME_LIMIT]


def _value(value) -> str:
    """One line: a value is something to paste into a single field."""
    return " ".join(str(value or "").splitlines()).strip()[:VALUE_LIMIT]


def _plain(text: str) -> str:
    """A heading without markdown emphasis or its trailing colon: "**Bank:**" is "Bank"."""
    return _name(text.strip().strip("*_").strip().removesuffix(":").strip("*_"))


def clean(groups) -> list[Group]:
    """Groups from untrusted interface data: [{"title", "fields": [{"name", "value"}]}].

    Fields with neither a name nor a value are dropped, then groups without
    fields; the totals are capped.
    """
    cleaned: list[Group] = []
    budget = MAX_FIELDS
    for group in groups if isinstance(groups, list) else []:
        if not isinstance(group, dict) or len(cleaned) >= MAX_GROUPS or budget <= 0:
            continue
        fields = []
        for field in group.get("fields") if isinstance(group.get("fields"), list) else []:
            if not isinstance(field, dict):
                continue
            name, value = _name(field.get("name")), _value(field.get("value"))
            if (name or value) and budget > 0:
                fields.append((name, value))
                budget -= 1
        if fields:
            cleaned.append((_name(group.get("title")), tuple(fields)))
    return cleaned


def as_dicts(groups: list[Group]) -> list[dict]:
    """The interface representation, the inverse of ``clean``."""
    return [
        {"title": title, "fields": [{"name": name, "value": value} for name, value in fields]}
        for title, fields in groups
    ]


def dump(groups: list[Group]) -> str:
    return json.dumps(
        [[title, [list(field) for field in fields]] for title, fields in groups], ensure_ascii=False
    )


def load(text: str) -> list[Group]:
    """The groups stored in an entry's text; nothing when it is not a card's."""
    try:
        data = json.loads(text)
    except ValueError:
        return []
    groups = []
    for item in data if isinstance(data, list) else []:
        if isinstance(item, list) and len(item) == 2 and isinstance(item[1], list):
            fields = tuple(
                (str(field[0]), str(field[1]))
                for field in item[1]
                if isinstance(field, list) and len(field) == 2
            )
            groups.append((str(item[0]), fields))
    return groups


def count(groups: list[Group]) -> int:
    return sum(len(fields) for _, fields in groups)


def field(groups: list[Group], group, index) -> Field | None:
    """The field at a position the interface sent, or None when there is none."""
    try:
        g, f = int(group), int(index)
    except (TypeError, ValueError):
        return None
    if 0 <= g < len(groups) and 0 <= f < len(groups[g][1]):
        return groups[g][1][f]
    return None


def format_text(groups: list[Group], title: str = "") -> str:
    """The card as plain text (see the module docstring); ``parse`` reads it back."""
    lines = [title, ""] if title else []
    for heading, fields in groups:
        if heading:
            lines.append(f"* {heading}:")
        for name, value in fields:
            lines.append(f"- {name}: {value}" if name else f"- {value}")
    return "\n".join(lines).strip("\n")


def parse(text: str) -> tuple[str, list[Group]]:
    """Read a card written as text: its title (a first plain line, if any) and groups.

    A line starting with ``#``, a ``*`` line without a value (``* Bank:``,
    ``**Bank**``) and a plain line ending in a colon start a group. Other lines
    are fields: ``name: value`` (a tab may stand for the colon), or a value
    without a name. A first plain line before anything else is the title.
    """
    title = ""
    groups: list[list] = []
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            groups.append([_plain(line.lstrip("#")), []])
            continue
        star = line.startswith("*")
        bullet = _BULLET.match(line)
        body = line[bullet.end() :] if bullet else line.lstrip("*")
        separator = _SEPARATOR.search(body)
        name, value = (body[: separator.start()], body[separator.end() :]) if separator else ("", body)
        plain = not star and not bullet
        if (star and not (separator and value.strip())) or (plain and separator and not value.strip()):
            groups.append([_plain(body), []])
        elif plain and not separator and not groups and not title:
            title = _name(body)
        else:
            if not groups:
                groups.append(["", []])
            groups[-1][1].append({"name": name, "value": value})
    return title, clean([{"title": heading, "fields": fields} for heading, fields in groups])
