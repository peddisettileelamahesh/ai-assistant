"""Secure secret storage backed by Windows Credential Manager and environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol

import keyring


class KeyringBackendProtocol(Protocol):
    """Minimal protocol for keyring operations (enables safe unit testing)."""

    def get_password(self, service_name: str, username: str) -> str | None: ...
    def set_password(self, service_name: str, username: str, password: str) -> None: ...
    def delete_password(self, service_name: str, username: str) -> None: ...


@dataclass(frozen=True)
class SecretStatus:
    """Non-sensitive summary of whether a secret is configured and where it comes from."""

    configured: bool
    source: str
    masked_preview: str


class SecretManager:
    """Stores and retrieves API keys securely without writing plaintext secrets to disk or logs."""

    SERVICE_NAME = "CossitoAI"
    OPENAI_KEY_ACCOUNT = "openai_api_key"
    GEMINI_KEY_ACCOUNT = "gemini_api_key"

    def __init__(self, backend: KeyringBackendProtocol | None = None) -> None:
        self._backend = backend or keyring

    def _get_secret(self, account: str, env_name: str) -> str | None:
        try:
            stored = self._backend.get_password(self.SERVICE_NAME, account)
            if stored and stored.strip():
                return stored.strip()
        except Exception:
            # Credential Manager can raise KeyringError or win32 pywintypes.error in restricted sessions
            pass
        env_key = os.getenv(env_name, "").strip()
        return env_key or None

    def _set_secret(self, account: str, env_name: str, api_key: str) -> None:
        cleaned = (api_key or "").strip()
        if not cleaned:
            raise ValueError("API key cannot be empty.")
        try:
            self._backend.set_password(self.SERVICE_NAME, account, cleaned)
        except Exception as exc:
            raise RuntimeError(
                f"Windows Credential Manager could not store the key ({exc}). "
                f"You can alternatively set {env_name} in .env."
            ) from exc

    def _delete_secret(self, account: str) -> bool:
        try:
            existing = self._backend.get_password(self.SERVICE_NAME, account)
            if existing is not None:
                self._backend.delete_password(self.SERVICE_NAME, account)
                return True
        except Exception:
            return False
        return False

    def _get_status(self, account: str, env_name: str) -> SecretStatus:
        try:
            stored = self._backend.get_password(self.SERVICE_NAME, account)
            if stored and stored.strip():
                return SecretStatus(
                    configured=True,
                    source="Windows Credential Manager",
                    masked_preview=self.mask_secret(stored.strip()),
                )
        except Exception:
            pass

        env_key = os.getenv(env_name, "").strip()
        if env_key:
            return SecretStatus(
                configured=True,
                source="Environment Variable (.env)",
                masked_preview=self.mask_secret(env_key),
            )

        return SecretStatus(
            configured=False,
            source="Not configured",
            masked_preview="Not set",
        )

    # --- OpenAI ---

    def get_openai_api_key(self) -> str | None:
        """Return the OpenAI API key from Windows Credential Manager or environment variables."""
        return self._get_secret(self.OPENAI_KEY_ACCOUNT, "OPENAI_API_KEY")

    def set_openai_api_key(self, api_key: str) -> None:
        """Validate and store the OpenAI API key in Windows Credential Manager."""
        self._set_secret(self.OPENAI_KEY_ACCOUNT, "OPENAI_API_KEY", api_key)

    def delete_openai_api_key(self) -> bool:
        """Remove the stored OpenAI API key from Windows Credential Manager."""
        return self._delete_secret(self.OPENAI_KEY_ACCOUNT)

    def get_openai_key_status(self) -> SecretStatus:
        """Return a safe, masked status of the OpenAI API key for UI display."""
        return self._get_status(self.OPENAI_KEY_ACCOUNT, "OPENAI_API_KEY")

    # --- Google Gemini ---

    def get_gemini_api_key(self) -> str | None:
        """Return the Google Gemini API key from Windows Credential Manager or environment variables."""
        return self._get_secret(self.GEMINI_KEY_ACCOUNT, "GEMINI_API_KEY")

    def set_gemini_api_key(self, api_key: str) -> None:
        """Validate and store the Google Gemini API key in Windows Credential Manager."""
        self._set_secret(self.GEMINI_KEY_ACCOUNT, "GEMINI_API_KEY", api_key)

    def delete_gemini_api_key(self) -> bool:
        """Remove the stored Google Gemini API key from Windows Credential Manager."""
        return self._delete_secret(self.GEMINI_KEY_ACCOUNT)

    def get_gemini_key_status(self) -> SecretStatus:
        """Return a safe, masked status of the Google Gemini API key for UI display."""
        return self._get_status(self.GEMINI_KEY_ACCOUNT, "GEMINI_API_KEY")

    def get_active_key_status(self, provider: str) -> SecretStatus:
        if provider == "gemini":
            return self.get_gemini_key_status()
        return self.get_openai_key_status()

    @staticmethod
    def mask_secret(secret: str) -> str:
        """Return a redacted preview safe for UI display (never full key)."""
        s = secret.strip()
        if len(s) <= 8:
            return "****"
        return f"{s[:5]}...{s[-4:]}"
