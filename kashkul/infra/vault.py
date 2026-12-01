"""Encryption of secret values: AES-256-GCM with a key kept in the system keyring.

``Keychain`` finds the key through a chain of providers: the Secret Service
(GNOME Keyring, KWallet) first and a private key file as the fallback. The
provider that created the key is recorded, and only that one is consulted
later, so an unavailable keyring is reported instead of silently replaced by a
new key that could not open the existing secrets.

``Cipher`` binds every ciphertext to its entry id (associated data), so values
cannot be swapped between entries in the database file.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from kashkul import APP_ID
from kashkul.infra.files import write_private

log = logging.getLogger(__name__)
KEY_BYTES = 32
_FORMAT = b"\x01"
_NONCE_BYTES = 12


class VaultError(Exception):
    """A vault problem the interface can explain; ``code`` names it."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code
        self.detail = detail


class KeyProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    def load(self) -> bytes | None:
        """The stored key, or None if there is none yet. May block (keyring prompt)."""

    def store(self, key: bytes) -> None: ...


class SecretServiceKeys:
    """The key as an item of the default keyring collection (freedesktop Secret Service)."""

    name = "keyring"
    LABEL = "Kashkul vault key"
    ATTRIBUTES = {"application": APP_ID, "purpose": "vault-key"}

    def __init__(self):
        self._connection = None

    def _collection(self):
        import secretstorage  # imported lazily: D-Bus is only needed when secrets are used

        if self._connection is None:
            self._connection = secretstorage.dbus_init()
        collection = secretstorage.get_default_collection(self._connection)
        if collection.is_locked() and collection.unlock():
            raise VaultError("keyring-locked", "The keyring was not unlocked.")
        return collection

    def available(self) -> bool:
        try:
            import secretstorage

            if self._connection is None:
                self._connection = secretstorage.dbus_init()
            return secretstorage.check_service_availability(self._connection)
        except Exception as error:  # no D-Bus session, no service, no library
            log.info("Secret Service unavailable: %s", error)
            return False

    def load(self) -> bytes | None:
        for item in self._collection().search_items(self.ATTRIBUTES):
            return base64.b64decode(item.get_secret())
        return None

    def store(self, key: bytes) -> None:
        self._collection().create_item(self.LABEL, self.ATTRIBUTES, base64.b64encode(key), replace=True)


class FileKeys:
    """The key in a private file (mode 0600): only for desktops without a keyring."""

    name = "file"

    def __init__(self, path: Path):
        self.path = Path(path)

    def available(self) -> bool:
        return True

    def load(self) -> bytes | None:
        try:
            return base64.b64decode(self.path.read_bytes())
        except FileNotFoundError:
            return None

    def store(self, key: bytes) -> None:
        write_private(self.path, base64.b64encode(key))


@dataclass(frozen=True, slots=True)
class KeyResult:
    provider: str
    key: bytes
    created: bool


class Keychain:
    """Chain of key providers, in order of preference."""

    def __init__(self, providers: Sequence[KeyProvider]):
        self._providers = {provider.name: provider for provider in providers}

    def fetch(self, recorded: str | None) -> KeyResult:
        """Load the key from the recorded provider, or create one with the first available.

        Blocking (D-Bus, possibly a keyring prompt): run it off the interface thread.
        """
        try:
            if recorded:
                provider = self._providers.get(recorded)
                if provider is None or not provider.available():
                    raise VaultError("provider-missing", recorded)
                key = provider.load()
                if key is None:
                    raise VaultError("key-missing", recorded)
                return KeyResult(provider.name, key, created=False)
            for provider in self._providers.values():
                if not provider.available():
                    continue
                key = provider.load()
                if key is not None:
                    return KeyResult(provider.name, key, created=False)
                key = os.urandom(KEY_BYTES)
                provider.store(key)
                return KeyResult(provider.name, key, created=True)
        except VaultError:
            raise
        except Exception as error:
            raise VaultError("keyring-error", str(error)) from error
        raise VaultError("no-provider")


class Cipher:
    def __init__(self, key: bytes):
        if len(key) != KEY_BYTES:
            raise VaultError("key-invalid")
        self._key = key
        self._aead = AESGCM(key)

    @staticmethod
    def _context(entry_id: str) -> bytes:
        return f"kashkul:secret:{entry_id}".encode()

    def encrypt(self, entry_id: str, value: str) -> bytes:
        nonce = os.urandom(_NONCE_BYTES)
        sealed = self._aead.encrypt(nonce, value.encode("utf-8"), self._context(entry_id))
        return _FORMAT + nonce + sealed

    def decrypt(self, entry_id: str, blob: bytes) -> str:
        if not blob or blob[:1] != _FORMAT:
            raise VaultError("format")
        nonce, sealed = blob[1 : 1 + _NONCE_BYTES], blob[1 + _NONCE_BYTES :]
        try:
            return self._aead.decrypt(nonce, sealed, self._context(entry_id)).decode("utf-8")
        except InvalidTag as error:
            raise VaultError("tampered") from error

    def check_value(self) -> str:
        """A fingerprint of the key that reveals nothing about it, to detect a wrong key."""
        return hmac.new(self._key, b"kashkul vault check", hashlib.sha256).hexdigest()

    def matches(self, check: str) -> bool:
        return hmac.compare_digest(self.check_value(), check)
