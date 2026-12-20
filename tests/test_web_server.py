"""Tests for the COSSITO AI FastAPI local web companion server."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.startup import build_app_context
from app.web_server import create_web_app


class _FakeStream:
    def __init__(self, events: list[object]) -> None:
        self._events = events

    def __iter__(self):
        return iter(self._events)

    def close(self) -> None:
        pass


def test_web_companion_endpoints_and_secret_safety(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COSSITO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-web-test-1234567890")

    ctx = build_app_context(project_root=tmp_path)
    events = [SimpleNamespace(type="response.output_text.delta", delta="Web companion ready!")]
    fake_client = SimpleNamespace(responses=SimpleNamespace(create=lambda **_kw: _FakeStream(events)))
    ctx.ai_engine._custom_client_factory = lambda _k: fake_client

    app = create_web_app(ctx)
    client = TestClient(app)

    # 1. HTML dashboard page is English-only and includes Voice Assistant controls
    home = client.get("/")
    assert home.status_code == 200
    assert "COSSITO AI" in home.text
    assert "తెలుగు" not in home.text
    assert "Voice Assistant (English)" in home.text
    assert "toggleMic()" in home.text

    # 1b. TTS endpoint rejects empty text cleanly
    tts_bad = client.post("/api/tts", json={"text": "   "})
    assert tts_bad.status_code == 400

    # 2. Status endpoint returns masked key & live system telemetry, never full secret
    st = client.get("/api/status")
    assert st.status_code == 200
    body = st.json()
    assert body["api_key"]["configured"] is True
    assert "1234567890" not in body["api_key"]["masked_preview"]
    assert body["system"]["ram_total_gb"] > 0

    # 3. Config update & Emergency Stop toggle
    cfg_res = client.post("/api/config", json={"personality_mode": "learning", "language": "te"})
    assert cfg_res.status_code == 200
    assert cfg_res.json()["personality_mode"] == "learning"

    em1 = client.post("/api/emergency-stop")
    assert em1.status_code == 200
    assert em1.json()["emergency_locked"] is True

    em2 = client.post("/api/emergency-stop")
    assert em2.json()["emergency_locked"] is False

    # 4. Chat endpoint routes through Orchestrator
    chat = client.post("/api/chat", json={"message": "Hello from localhost"})
    assert chat.status_code == 200
    assert chat.json()["ok"] is True
    assert chat.json()["text"] == "Web companion ready!"

    # 5. Activity and tasks endpoints respond cleanly
    assert client.get("/api/activity").status_code == 200
    assert client.get("/api/tasks").status_code == 200
