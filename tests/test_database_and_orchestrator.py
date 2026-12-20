"""Tests for SQLite persistence, AIEngine streaming/cancellation/errors, and Orchestrator."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

try:
    import httpx2 as httpx
except ImportError:  # pragma: no cover
    import httpx
import pytest
from openai import APIConnectionError, AuthenticationError, RateLimitError

from config.settings import ConfigManager
from core.ai_engine import AIEngine, ChatTurn
from core.orchestrator import Orchestrator
from memory.database import DatabaseManager
from security.secret_manager import SecretManager


class _FakeKeyring:
    def __init__(self, key: str | None = "sk-test-1234567890") -> None:
        self.key = key

    def get_password(self, service_name: str, username: str) -> str | None:
        return self.key

    def set_password(self, service_name: str, username: str, password: str) -> None:
        self.key = password

    def delete_password(self, service_name: str, username: str) -> None:
        self.key = None


class _FakeStream:
    def __init__(self, events: list[object]) -> None:
        self._events = events
        self.closed = False

    def __iter__(self):
        return iter(self._events)

    def close(self) -> None:
        self.closed = True


def test_database_conversation_crud_and_cascade(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    conv = db.create_conversation(title="Study Plan", mode="learning", language="en")
    db.add_message(conv.id, "user", "Teach me SQL joins")
    db.add_message(conv.id, "assistant", "Here is how INNER JOIN works...", model="gpt-4.1-mini")

    msgs = db.get_messages(conv.id)
    assert len(msgs) == 2
    assert msgs[0].role == "user"
    assert msgs[1].model == "gpt-4.1-mini"

    db.delete_conversation(conv.id)
    assert db.get_conversation(conv.id) is None
    assert db.get_messages(conv.id) == []


def test_ai_engine_missing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    sm = SecretManager(backend=_FakeKeyring(key=None))
    engine = AIEngine(secret_manager=sm)
    res = engine.generate_response(
        model="gpt-4.1-mini",
        instructions="Be helpful",
        history=[ChatTurn(role="user", content="Hi")],
    )
    assert res.ok is False
    assert res.error_code == "missing_api_key"


def test_ai_engine_streaming_and_cancellation() -> None:
    events = [
        SimpleNamespace(type="response.output_text.delta", delta="Hello "),
        SimpleNamespace(type="response.output_text.delta", delta="world!"),
        SimpleNamespace(type="response.completed"),
    ]
    fake_client = SimpleNamespace(
        responses=SimpleNamespace(create=lambda **_kwargs: _FakeStream(events))
    )
    sm = SecretManager(backend=_FakeKeyring())
    engine = AIEngine(secret_manager=sm, client_factory=lambda _k: fake_client)

    chunks: list[str] = []
    res = engine.generate_response(
        model="gpt-4.1-mini",
        instructions="sys",
        history=[ChatTurn(role="user", content="Hi")],
        on_delta=chunks.append,
    )
    assert res.ok is True
    assert res.cancelled is False
    assert res.text == "Hello world!"
    assert chunks == ["Hello ", "world!"]

    # Now verify cooperative cancellation stops mid-stream
    stream = _FakeStream(events)
    fake_client_cancel = SimpleNamespace(
        responses=SimpleNamespace(create=lambda **_kwargs: stream)
    )
    engine_cancel = AIEngine(secret_manager=sm, client_factory=lambda _k: fake_client_cancel)
    calls = 0

    def cancel_after_one() -> bool:
        nonlocal calls
        calls += 1
        return calls >= 2

    res_cancelled = engine_cancel.generate_response(
        model="gpt-4.1-mini",
        instructions="sys",
        history=[ChatTurn(role="user", content="Hi")],
        should_cancel=cancel_after_one,
    )
    assert res_cancelled.ok is True
    assert res_cancelled.cancelled is True
    assert stream.closed is True
    assert res_cancelled.text == "Hello"


def test_ai_engine_maps_openai_errors() -> None:
    sm = SecretManager(backend=_FakeKeyring())
    req = httpx.Request("POST", "https://api.openai.com/v1/responses")
    resp_401 = httpx.Response(401, request=req)
    resp_429 = httpx.Response(429, request=req)

    def raise_auth(**_kw):
        raise AuthenticationError("bad key", response=resp_401, body=None)

    def raise_rate(**_kw):
        raise RateLimitError("slow down", response=resp_429, body=None)

    def raise_conn(**_kw):
        raise APIConnectionError(request=req)

    for fn, expected_code in [
        (raise_auth, "auth_error"),
        (raise_rate, "rate_limit"),
        (raise_conn, "connection_error"),
    ]:
        client = SimpleNamespace(responses=SimpleNamespace(create=fn))
        engine = AIEngine(secret_manager=sm, client_factory=lambda _k, c=client: c)
        res = engine.generate_response(
            model="gpt-4.1-mini",
            instructions="sys",
            history=[ChatTurn(role="user", content="Hi")],
        )
        assert res.ok is False
        assert res.error_code == expected_code


def test_orchestrator_persistence_and_private_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COSSITO_DATA_DIR", str(tmp_path / "data"))
    cfg_mgr = ConfigManager(project_root=tmp_path)
    db = DatabaseManager(cfg_mgr.data_dir / "cossito.db")
    sm = SecretManager(backend=_FakeKeyring())

    events = [SimpleNamespace(type="response.output_text.delta", delta="Namaskaram!")]
    fake_client = SimpleNamespace(
        responses=SimpleNamespace(create=lambda **_kw: _FakeStream(events))
    )
    engine = AIEngine(secret_manager=sm, client_factory=lambda _k: fake_client)
    orch = Orchestrator(cfg_mgr, db, engine)

    # Normal persisted turn
    reply1 = orch.handle_user_message("Hello Cossito, help me learn Python")
    assert reply1.persisted is True
    assert reply1.conversation_id is not None
    assert reply1.ai_result.text == "Namaskaram!"
    assert len(db.get_messages(reply1.conversation_id)) == 2

    # Private session turn does not write messages to SQLite
    convs_before = len(db.list_conversations())
    reply2 = orch.handle_user_message("Secret question", private_session=True)
    assert reply2.persisted is False
    assert reply2.conversation_id is None
    assert len(db.list_conversations()) == convs_before
