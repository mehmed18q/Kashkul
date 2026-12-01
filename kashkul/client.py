"""Talking to the running instance with the standard library only.

The global shortcut runs ``kashkul --popup`` on every press. Sending that one
command must not wait for Qt to load, so this module (and the code path in
``desktop.main`` that uses it) imports nothing heavier than ``socket``.

Single instance: the first process to lock ``<socket>.lock`` owns the socket.
The kernel releases the lock when that process ends, so a crash leaves no
stale lock behind.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import socket
from pathlib import Path


def send_command(path: Path, message: dict, timeout: float = 3.0) -> dict | None:
    """Send one command to the running instance; None if no instance answers."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(timeout)
            client.connect(str(path))
            client.sendall(json.dumps(message).encode() + b"\n")
            reply = b""
            while not reply.endswith(b"\n"):
                chunk = client.recv(65536)
                if not chunk:
                    break
                reply += chunk
    except OSError:
        return None
    try:
        return json.loads(reply)
    except ValueError:
        return None


class InstanceLock:
    """An exclusive lock beside the socket, held for the life of the owning process."""

    def __init__(self, socket_path: Path):
        self.path = socket_path.with_name(socket_path.name + ".lock")
        self._descriptor = None

    def acquire(self) -> bool:
        descriptor = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(descriptor)
            return False
        self._descriptor = descriptor
        return True

    def release(self):
        if self._descriptor is not None:
            with contextlib.suppress(OSError):
                fcntl.flock(self._descriptor, fcntl.LOCK_UN)
                os.close(self._descriptor)
            self._descriptor = None
