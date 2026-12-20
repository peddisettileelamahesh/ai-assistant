"""Tests for ConfigManager and SecretManager."""

from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import ConfigManager
from security.secret_manager import SecretManager


class _FakeKeyringBackend:
    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}

    def get_password(self, service_name: str, username: str) -> str | None:
        return self.store.get((service_name, username))

    def set_password(self, service_name: str, username: str, password: str) -> None:
        self.store[(service_name, username)] = password

    def delete_password(self, service_name: str, username: str) -> None:
        self.store.pop((service_name, username), None)


def test_config_defaults_and_persistence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COSSITO_MODEL", raising=False)
    monkeypatch.delenv("COSSITO_LANGUAGE", raising=False)
    monkeypatch.delenv("COSSITO_MODE", raising=False)
    monkeypatch.setenv("COSSITO_DATA_DIR", str(tmp_path / "data"))

    mgr = ConfigManager(project_root=tmp_path)
    assert mgr.config.ai_model == "gpt-4.1-mini"
    assert mgr.config.language == "auto"
    assert mgr.config.personality_mode == "friend"

    mgr.update(ai_model="gpt-4.1", language="te", personality_mode="learning", voice_speed=5.0)
    reloaded = ConfigManager(project_root=tmp_path)
    assert reloaded.config.ai_model == "gpt-4.1"
    assert reloaded.config.language == "te"
    assert reloaded.config.personality_mode == "learning"
    assert reloaded.config.voice_speed == 2.0  # clamped safely


def test_secret_manager_keyring_and_env_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    backend = _FakeKeyringBackend()
    sm = SecretManager(backend=backend)

    assert sm.get_openai_api_key() is None
    assert sm.get_openai_key_status().configured is False

    # Env fallback works when keyring is empty
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env-1234567890")
    assert sm.get_openai_api_key() == "sk-env-1234567890"
    status = sm.get_openai_key_status()
    assert status.configured is True
    assert "Environment" in status.source
    assert status.masked_preview == "sk-en...7890"

    # Keyring overrides env and never exposes full secret in status
    sm.set_openai_api_key("sk-wincred-abcdef9876")
    assert sm.get_openai_api_key() == "sk-wincred-abcdef9876"
    assert "Windows Credential Manager" in sm.get_openai_key_status().source
    assert "abcdef" not in sm.get_openai_key_status().masked_preview

    assert sm.delete_openai_api_key() is True
    assert sm.get_openai_api_key() == "sk-env-1234567890"


def test_secret_manager_rejects_empty_key() -> None:
    sm = SecretManager(backend=_FakeKeyringBackend())
    with pytest.raises(ValueError):
        sm.set_openai_api_key("   ")
