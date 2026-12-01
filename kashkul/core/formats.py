"""What a piece of text looks like: a link, a command, a color, plain prose…

Each format is a small detector; ``detect`` asks them in order and the first
that recognizes the text wins. A new format is one more ``Format`` in
``FORMATS``, nothing else changes (the interface maps names to icons).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass

TEXT = "text"

_COLOR = re.compile(
    r"^(#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})"
    r"|(?:rgb|hsl)a?\(\s*[\d.]+%?\s*,?\s*[\d.]+%?\s*,?\s*[\d.]+%?\s*(?:[,/]\s*[\d.]+%?\s*)?\))$",
    re.IGNORECASE,
)
_LINK = re.compile(r"^(?:(?:https?|ftp|file)://|www\.)\S+$", re.IGNORECASE)
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PATH = re.compile(r"^(?:~|\.{1,2})?/[^\0\n]*$")
_NUMBER = re.compile(r"^[+-]?(?:\d{1,3}(?:[,_ ]\d{3})+|\d+)(?:\.\d+)?%?$")
_SHELL_OPERATORS = re.compile(r"(?:\s\|\s|\s&&\s|\s\|\|\s|\s--?[a-z][\w-]*|\$\(|\s>>?\s)")
_CODE_HINTS = re.compile(
    r"(?:^\s*(?:def|class|import|from|function|const|let|var|return|package|func|fn|pub|"
    r"public|private|SELECT|INSERT|UPDATE|DELETE|CREATE)\b|=>|[{};]\s*$|^\s*[}\])]\s*$|</?\w+[^>]*>)",
    re.MULTILINE | re.IGNORECASE,
)
# Programs whose name starting a line marks it as a shell command.
COMMANDS = frozenset(
    """
    ansible apt apt-get awk bash brew cargo cat cd chmod chown cp curl dig dnf docker
    docker-compose dotnet echo export find flatpak gcc gh git go gradle grep gsettings gzip head
    helm htop journalctl jq kill kubectl kubectx less ln ls make man mkdir mv mvn mysql nano nc
    node npm npx nslookup pacman pg_dump ping pip pip3 pipx pkill podman poetry ps psql python
    python3 redis-cli rm rsync ruby scp sed snap ssh ssh-keygen sudo systemctl tail tar telnet
    terraform top touch traceroute uv vim wget which xargs yarn yum zip unzip
    """.split()  # noqa: SIM905 - a word list reads best as words
)


@dataclass(frozen=True)
class Format:
    """A named kind of text and the predicate that recognizes it."""

    name: str
    matches: Callable[[str, list[str]], bool]


def _single_line(lines: list[str]) -> bool:
    return len(lines) == 1


def _is_json(text: str, _lines: list[str]) -> bool:
    if len(text) > 200_000 or text[:1] not in "{[" or text[-1:] not in "}]":
        return False
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


def _is_command(text: str, lines: list[str]) -> bool:
    if len(lines) > 6 or len(text) > 2000:
        return False
    first = lines[0].removeprefix("$ ").removeprefix("# ").strip()
    word = first.split(maxsplit=1)[0] if first else ""
    if lines[0].startswith("$ ") or word in COMMANDS:
        return True
    return _single_line(lines) and "/" not in word and bool(_SHELL_OPERATORS.search(first))


def _is_code(text: str, lines: list[str]) -> bool:
    return len(lines) >= 2 and len(_CODE_HINTS.findall(text)) >= 2


FORMATS: tuple[Format, ...] = (
    Format("color", lambda text, lines: _single_line(lines) and bool(_COLOR.match(text))),
    Format("link", lambda text, lines: _single_line(lines) and bool(_LINK.match(text))),
    Format("email", lambda text, lines: _single_line(lines) and bool(_EMAIL.match(text))),
    Format("number", lambda text, lines: _single_line(lines) and bool(_NUMBER.match(text))),
    Format("json", _is_json),
    Format("command", _is_command),
    Format(
        "path",
        lambda text, lines: _single_line(lines) and "://" not in text and bool(_PATH.match(text)),
    ),
    Format("code", _is_code),
)
NAMES = frozenset({TEXT, *(f.name for f in FORMATS)})


def detect(text: str) -> str:
    """The format name of ``text``; ``"text"`` when nothing more specific fits."""
    stripped = text.strip()
    if not stripped:
        return TEXT
    lines = stripped.splitlines()
    for candidate in FORMATS:
        if candidate.matches(stripped, lines):
            return candidate.name
    return TEXT
