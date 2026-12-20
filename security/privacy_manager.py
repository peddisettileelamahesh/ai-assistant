"""Privacy protection, secret redaction, secure deletion, and encrypted local storage."""

from __future__ import annotations

import base64
import ctypes
import os
import re
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from config.settings import ConfigManager
from memory.database import DatabaseManager
from security.secret_manager import SecretManager

# Patterns that must never enter conversational memory or plaintext logs
SENSITIVE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI API Key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("Bearer Token", re.compile(r"\bBearer\s+[A-Za-z0-9._-]{16,}\b", re.IGNORECASE)),
    ("Private Key Block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub Token", re.compile(r"\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}\b")),
]


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi_protect(raw: bytes) -> bytes:
    """Encrypt bytes using the current Windows user's DPAPI credentials."""
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_blob = _DATA_BLOB(len(raw), ctypes.create_string_buffer(raw, len(raw)))
    out_blob = _DATA_BLOB()
    if not crypt32.CryptProtectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        raise OSError("Windows DPAPI CryptProtectData failed.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(cipher: bytes) -> bytes:
    """Decrypt DPAPI-protected bytes for the current Windows user."""
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_blob = _DATA_BLOB(len(cipher), ctypes.create_string_buffer(cipher, len(cipher)))
    out_blob = _DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        raise OSError("Windows DPAPI CryptUnprotectData failed.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


@dataclass(frozen=True)
class SensitiveCheckResult:
    """Outcome of scanning user text for secrets or confidential markers."""

    contains_secret: bool
    matched_kinds: tuple[str, ...]
    redacted_text: str


class EncryptedLocalVault:
    """Stores sensitive local notes/records encrypted at rest with Fernet (key in Credential Manager or DPAPI)."""

    VAULT_KEY_ACCOUNT = "local_vault_master_key"

    def __init__(self, vault_path: Path, secret_manager: SecretManager) -> None:
        self.vault_path = Path(vault_path)
        self.vault_path.parent.mkdir(parents=True, exist_ok=True)
        self.key_backup_path = self.vault_path.with_suffix(".key.dpapi")
        self.secret_manager = secret_manager

    def _get_or_create_fernet(self) -> Fernet:
        # 1. Try Windows Credential Manager via SecretManager backend
        try:
            existing = self.secret_manager._backend.get_password(
                SecretManager.SERVICE_NAME, self.VAULT_KEY_ACCOUNT
            )
            if existing:
                return Fernet(existing.encode("ascii"))
        except Exception:
            pass

        # 2. Try DPAPI-protected key file
        if self.key_backup_path.exists():
            try:
                raw_key = _dpapi_unprotect(self.key_backup_path.read_bytes())
                return Fernet(raw_key)
            except Exception:
                pass

        # 3. Generate a fresh 32-byte Fernet key and store securely
        new_key = Fernet.generate_key()
        stored_in_cred = False
        try:
            self.secret_manager._backend.set_password(
                SecretManager.SERVICE_NAME, self.VAULT_KEY_ACCOUNT, new_key.decode("ascii")
            )
            stored_in_cred = True
        except Exception:
            pass

        if not stored_in_cred:
            protected = _dpapi_protect(new_key)
            self.key_backup_path.write_bytes(protected)

        return Fernet(new_key)

    def write_entries(self, entries: dict[str, str]) -> None:
        import json

        f = self._get_or_create_fernet()
        payload = json.dumps(entries, ensure_ascii=False).encode("utf-8")
        token = f.encrypt(payload)
        self.vault_path.write_bytes(token)

    def read_entries(self) -> dict[str, str]:
        import json

        if not self.vault_path.exists():
            return {}
        f = self._get_or_create_fernet()
        try:
            raw = f.decrypt(self.vault_path.read_bytes())
            data = json.loads(raw.decode("utf-8"))
            return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
        except (InvalidToken, ValueError, OSError):
            return {}

    def set_item(self, name: str, value: str) -> None:
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("Vault item name cannot be empty.")
        entries = self.read_entries()
        entries[cleaned] = value
        self.write_entries(entries)

    def delete_item(self, name: str) -> bool:
        entries = self.read_entries()
        if name not in entries:
            return False
        entries.pop(name)
        self.write_entries(entries)
        return True

    def wipe(self) -> None:
        """Overwrite and securely delete the encrypted vault file."""
        PrivacyManager.secure_delete_file(self.vault_path)


class PrivacyManager:
    """Enforces secret redaction, privacy mode, secure deletion, and encrypted local storage."""

    def __init__(
        self,
        config_manager: ConfigManager,
        db: DatabaseManager,
        secret_manager: SecretManager,
    ) -> None:
        self.config_manager = config_manager
        self.db = db
        self.secret_manager = secret_manager
        self.vault = EncryptedLocalVault(
            config_manager.data_dir / "vault.enc",
            secret_manager=secret_manager,
        )

    @staticmethod
    def scan_and_redact(text: str) -> SensitiveCheckResult:
        """Detect API keys/tokens/private keys and produce a safely redacted string."""
        if not text:
            return SensitiveCheckResult(False, (), text)
        redacted = text
        matched: list[str] = []
        for label, pattern in SENSITIVE_PATTERNS:
            if pattern.search(redacted):
                matched.append(label)
                redacted = pattern.sub(f"[REDACTED:{label}]", redacted)
        return SensitiveCheckResult(
            contains_secret=bool(matched),
            matched_kinds=tuple(matched),
            redacted_text=redacted,
        )

    @staticmethod
    def secure_delete_file(path: Path) -> bool:
        """Overwrite a file with random bytes + zeros before unlinking."""
        target = Path(path)
        if not target.exists() or not target.is_file():
            return False
        try:
            size = target.stat().st_size
            if size > 0:
                with open(target, "r+b") as fh:
                    fh.write(os.urandom(size))
                    fh.flush()
                    fh.seek(0)
                    fh.write(b"\x00" * size)
                    fh.flush()
            target.unlink()
            return not target.exists()
        except OSError:
            return False

    def is_privacy_mode(self) -> bool:
        return bool(self.config_manager.config.privacy_mode)

    def set_privacy_mode(self, enabled: bool) -> None:
        self.config_manager.update(privacy_mode=bool(enabled))
        self.db.log_activity(
            "Privacy",
            "Privacy Mode enabled" if enabled else "Privacy Mode disabled",
            "completed",
            "Conversation persistence paused" if enabled else "Conversation persistence active",
        )

    def wipe_all_sensitive_local_data(self) -> dict[str, int]:
        """Clear saved conversations, activity logs, and screenshots securely."""
        conv_count = self.db.clear_all_conversations()
        log_count = self.db.clear_activity_logs()
        shot_count = 0
        shots_dir = self.config_manager.data_dir / "screenshots"
        if shots_dir.exists():
            for p in shots_dir.glob("*.png"):
                if self.secure_delete_file(p):
                    shot_count += 1
        self.vault.wipe()
        self.db.log_activity(
            "Security",
            "Emergency local data wipe",
            "completed",
            f"Deleted {conv_count} conversations, {log_count} prior logs, {shot_count} screenshots",
        )
        return {
            "conversations": conv_count,
            "logs": log_count,
            "screenshots": shot_count,
        }
