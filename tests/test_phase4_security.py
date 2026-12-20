"""Unit and integration tests for Phase 4 Privacy, Security, Encrypted Vault, and Emergency Stop."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication

from app.startup import build_app_context
from config.settings import ConfigManager
from core.ai_engine import AIEngine
from core.command_parser import CommandParser
from core.orchestrator import Orchestrator
from core.task_planner import TaskPlanner
from memory.database import DatabaseManager
from security.permission_manager import PermissionManager
from security.privacy_manager import EncryptedLocalVault, PrivacyManager
from security.risk_checker import RiskChecker
from security.secret_manager import SecretManager
from ui.main_window import MainWindow


class _FakeKeyring:
    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}

    def get_password(self, service_name: str, username: str) -> str | None:
        return self.store.get((service_name, username))

    def set_password(self, service_name: str, username: str, password: str) -> None:
        self.store[(service_name, username)] = password

    def delete_password(self, service_name: str, username: str) -> None:
        self.store.pop((service_name, username), None)


class _FakeStream:
    def __init__(self, events: list[object]) -> None:
        self._events = events

    def __iter__(self):
        return iter(self._events)

    def close(self) -> None:
        pass


def test_secret_scan_and_orchestrator_prevents_secret_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COSSITO_DATA_DIR", str(tmp_path / "data"))
    cfg_mgr = ConfigManager(project_root=tmp_path)
    db = DatabaseManager(cfg_mgr.data_dir / "cossito.db")
    sm = SecretManager(backend=_FakeKeyring())
    sm.set_openai_api_key("sk-valid-key-1234567890abcdef")

    events = [SimpleNamespace(type="response.output_text.delta", delta="Please keep keys private.")]
    fake_client = SimpleNamespace(responses=SimpleNamespace(create=lambda **_kw: _FakeStream(events)))
    ai_engine = AIEngine(secret_manager=sm, client_factory=lambda _k: fake_client)
    orch = Orchestrator(cfg_mgr, db, ai_engine)

    # User accidentally pastes an OpenAI key in chat -> must NOT be saved to SQLite conversations
    leaked_msg = "Here is my key sk-proj-ABCDEF1234567890abcdef, check it"
    scan = PrivacyManager.scan_and_redact(leaked_msg)
    assert scan.contains_secret is True
    assert "sk-proj-" not in scan.redacted_text

    reply = orch.handle_user_message(leaked_msg)
    assert reply.persisted is False
    assert db.list_conversations() == []


def test_encrypted_vault_dpapi_or_keyring_and_secure_delete(tmp_path: Path) -> None:
    sm = SecretManager(backend=_FakeKeyring())
    vault = EncryptedLocalVault(tmp_path / "vault.enc", secret_manager=sm)

    vault.set_item("github_note", "ghp_super_secret_value_12345")
    raw_bytes = (tmp_path / "vault.enc").read_bytes()
    assert b"ghp_super_secret_value_12345" not in raw_bytes

    entries = vault.read_entries()
    assert entries["github_note"] == "ghp_super_secret_value_12345"

    assert vault.delete_item("github_note") is True
    assert vault.read_entries() == {}

    # Secure file wipe removes file cleanly
    tmp_file = tmp_path / "secret.txt"
    tmp_file.write_text("confidential", encoding="utf-8")
    assert PrivacyManager.secure_delete_file(tmp_file) is True
    assert not tmp_file.exists()


def test_permission_manager_emergency_stop_domains_and_roots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COSSITO_DATA_DIR", str(tmp_path / "data"))
    cfg_mgr = ConfigManager(project_root=tmp_path)
    db = DatabaseManager(cfg_mgr.data_dir / "cossito.db")
    pm = PermissionManager(db=db, config_manager=cfg_mgr)

    # Blocked domain check
    cfg_mgr.update(blocked_domains=["evil.example.com"])
    d_dom = pm.check_step("browser", "open_url", {"url": "https://sub.evil.example.com/page"})
    assert d_dom.permitted is False

    # Allowed file roots restriction
    allowed_dir = tmp_path / "safe_workspace"
    allowed_dir.mkdir()
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    cfg_mgr.update(allowed_file_roots=[str(allowed_dir)])

    assert pm.check_step("files", "read_file", {"path": str(allowed_dir / "a.txt")}).permitted is True
    assert pm.check_step("files", "read_file", {"path": str(outside_dir / "b.txt")}).permitted is False

    # Emergency stop locks all autonomous steps until cleared
    pm.engage_emergency_stop()
    assert pm.emergency_locked is True
    locked_decision = pm.check_step("browser", "launch", {})
    assert locked_decision.permitted is False

    pm.clear_emergency_stop()
    assert pm.emergency_locked is False
    assert pm.check_step("browser", "launch", {}).permitted is True


def test_security_center_ui_emergency_stop_and_vault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("COSSITO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    ctx = build_app_context(project_root=tmp_path)
    win = MainWindow(ctx)
    win.navigate_to("security")

    # Top bar Emergency Stop locks & unlocks cleanly
    win._on_top_emergency_clicked()
    assert ctx.permission_manager.emergency_locked is True
    assert "LOCKED" in win.top_badges_lbl.text()

    win._on_top_emergency_clicked()
    assert ctx.permission_manager.emergency_locked is False

    # Vault add + refresh renders encrypted entry in UI list
    win.security_view.vault_key_input.setText("API Note")
    win.security_view.vault_val_input.setText("secret-token-value")
    win.security_view._add_vault_entry()
    assert win.security_view.vault_list.count() == 1
    assert "secret-token-value" not in win.security_view.vault_list.item(0).text()

    win.close()
    app.processEvents()
