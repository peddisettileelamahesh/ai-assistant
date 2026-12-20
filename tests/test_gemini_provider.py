"""Tests for Google Gemini provider support in SecretManager, AIEngine, and Local Web Companion."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.startup import build_app_context
from app.web_server import create_web_app
from core.ai_engine import AIEngine, ChatTurn
from security.secret_manager import SecretManager


class _FakeKeyring:
    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}

    def get_password(self, service_name: str, username: str) -> str | None:
        return self.store.get((service_name, username))

    def set_password(self, service_name: str, username: str, password: str) -> None:
        self.store[(service_name, username)] = password

    def delete_password(self, service_name: str, username: str) -> None:
        self.store.pop((service_name, username), None)


class _FakeChatStream:
    def __init__(self, chunks: list[object]) -> None:
        self._chunks = chunks
        self.closed = False

    def __iter__(self):
        return iter(self._chunks)

    def close(self) -> None:
        self.closed = True


def test_gemini_secret_manager_slot_isolated_from_openai(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    sm = SecretManager(backend=_FakeKeyring())

    sm.set_gemini_api_key("AIzaSyFakeTestKey0000123456")
    assert sm.get_openai_api_key() is None
    assert sm.get_gemini_api_key() == "AIzaSyFakeTestKey0000123456"
    st = sm.get_active_key_status("gemini")
    assert st.configured is True
    assert "FakeTest" not in st.masked_preview
    assert sm.delete_gemini_api_key() is True
    assert sm.get_gemini_api_key() is None


def test_ai_engine_gemini_streaming_and_cancellation() -> None:
    sm = SecretManager(backend=_FakeKeyring())
    sm.set_gemini_api_key("AIzaSyFakeTestKey0000123456")

    chunks = [
        SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Hello "))]),
        SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="from Gemini!"))]),
    ]
    fake_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(create=lambda **_kw: _FakeChatStream(chunks))
        )
    )
    engine = AIEngine(secret_manager=sm, client_factory=lambda _k: fake_client)

    collected: list[str] = []
    res = engine.generate_response(
        model="gemini-2.5-flash",
        instructions="Be friendly",
        history=[ChatTurn(role="user", content="Hi")],
        provider="gemini",
        on_delta=collected.append,
    )
    assert res.ok is True
    assert res.cancelled is False
    assert res.text == "Hello from Gemini!"
    assert collected == ["Hello ", "from Gemini!"]


def test_web_companion_gemini_provider_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COSSITO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyWebTest0000987654321")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    ctx = build_app_context(project_root=tmp_path)
    app = create_web_app(ctx)
    client = TestClient(app)

    res = client.post("/api/config", json={"ai_provider": "gemini", "gemini_model": "gemini-2.5-flash"})
    assert res.status_code == 200
    assert res.json()["provider"] == "gemini"

    st = client.get("/api/status").json()
    assert st["provider"] == "gemini"
    assert st["model"] == "gemini-2.5-flash"
    assert st["api_key"]["configured"] is True
    assert "987654321" not in st["api_key"]["masked_preview"]
