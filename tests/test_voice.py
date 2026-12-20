"""Unit tests for Phase 2 voice modules: noise trimming, wake-phrase matching, TTS formatting, and VoiceManager."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from config.settings import ConfigManager
from core.ai_engine import AIEngine
from core.orchestrator import Orchestrator
from memory.database import DatabaseManager
from security.secret_manager import SecretManager
from voice.speech_recognition import SAMPLE_RATE, TranscriptionResult, compute_rms, trim_silence
from voice.speech_synthesis import (
    SpeechSynthesizer,
    TTSResult,
    clean_text_for_speech,
    speed_to_edge_rate,
)
from voice.voice_manager import VoiceManager
from voice.wake_word import match_wake_phrase


class _FakeKeyring:
    def get_password(self, service_name: str, username: str) -> str | None:
        return "sk-test-1234567890"

    def set_password(self, service_name: str, username: str, password: str) -> None:
        pass

    def delete_password(self, service_name: str, username: str) -> None:
        pass


class _FakeStream:
    def __init__(self, events: list[object]) -> None:
        self._events = events

    def __iter__(self):
        return iter(self._events)

    def close(self) -> None:
        pass


def test_noise_rms_and_silence_trimming() -> None:
    silence = np.zeros(SAMPLE_RATE, dtype=np.float32)
    assert compute_rms(silence) == 0.0
    trimmed_empty, has_speech_empty = trim_silence(silence, threshold=0.015)
    assert has_speech_empty is False
    assert trimmed_empty.size == 0

    # 0.5s noise + 0.5s loud tone + 0.5s noise
    noise = np.random.default_rng(42).normal(0.0, 0.002, SAMPLE_RATE // 2).astype(np.float32)
    tone = (0.2 * np.sin(2 * np.pi * 440 * np.arange(SAMPLE_RATE // 2) / SAMPLE_RATE)).astype(
        np.float32
    )
    combined = np.concatenate([noise, tone, noise])
    trimmed, has_speech = trim_silence(combined, threshold=0.02, pad_seconds=0.05)
    assert has_speech is True
    assert 0.45 * SAMPLE_RATE < trimmed.size < 0.75 * SAMPLE_RATE


def test_tts_text_cleanup_rate_and_voice_selection() -> None:
    cleaned = clean_text_for_speech("Hello **friend**, check `print(1)` and [link](https://example.com)!")
    assert "**" not in cleaned
    assert "`" not in cleaned
    assert "https://" not in cleaned
    assert "friend" in cleaned

    assert speed_to_edge_rate(1.0) == "+0%"
    assert speed_to_edge_rate(1.25) == "+25%"
    assert speed_to_edge_rate(0.75) == "-25%"

    assert SpeechSynthesizer.select_voice("Hello there", "auto") == "en-US-AriaNeural"
    assert SpeechSynthesizer.select_voice("నమస్కారం కోసిటో", "auto") == "te-IN-ShrutiNeural"
    assert SpeechSynthesizer.select_voice("Hello", "te") == "te-IN-ShrutiNeural"


def test_wake_phrase_matching_english_and_telugu() -> None:
    m1 = match_wake_phrase("Hey Cossito, open Chrome")
    assert m1.matched is True
    assert m1.remainder_command == "open Chrome"

    m2 = match_wake_phrase("హే కోసిటో, జావా ట్యుటోరియల్స్ చూపించు")
    assert m2.matched is True
    assert "జావా" in m2.remainder_command

    m3 = match_wake_phrase("Cossito")
    assert m3.matched is True
    assert m3.remainder_command == ""

    m4 = match_wake_phrase("What is the weather today?")
    assert m4.matched is False


def test_voice_manager_full_turn_and_wake_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COSSITO_DATA_DIR", str(tmp_path / "data"))
    cfg_mgr = ConfigManager(project_root=tmp_path)
    db = DatabaseManager(cfg_mgr.data_dir / "cossito.db")
    sm = SecretManager(backend=_FakeKeyring())

    events = [SimpleNamespace(type="response.output_text.delta", delta="Sure! Ready to help.")]
    fake_client = SimpleNamespace(
        responses=SimpleNamespace(create=lambda **_kw: _FakeStream(events))
    )
    engine = AIEngine(secret_manager=sm, client_factory=lambda _k: fake_client)
    orch = Orchestrator(cfg_mgr, db, engine)

    spoken_texts: list[str] = []

    class _FakeRecognizer:
        def __init__(self, transcript: str, lang: str = "en") -> None:
            self.transcript = transcript
            self.lang = lang

        def record_utterance(self, **_kw):
            return np.ones(SAMPLE_RATE, dtype=np.float32) * 0.1, False, ""

        def transcribe_audio(self, _audio, **_kw):
            return TranscriptionResult(
                ok=True,
                text=self.transcript,
                detected_language=self.lang,
                language_probability=0.98,
            )

        def stop_listening(self) -> None:
            pass

        def cancel_listening(self) -> None:
            pass

    class _FakeSynthesizer:
        is_speaking = False

        def speak(self, text: str, **_kw) -> TTSResult:
            spoken_texts.append(text)
            return TTSResult(ok=True, voice_used="en-US-AriaNeural")

        def stop(self) -> None:
            pass

    # 1. Standard voice turn with wake phrase disabled
    vm = VoiceManager(
        cfg_mgr,
        db,
        orch,
        recognizer=_FakeRecognizer("Explain Python lists"),
        synthesizer=_FakeSynthesizer(),
    )
    mic_events: list[bool] = []
    outcome = vm.run_voice_turn(on_mic_active=mic_events.append)
    assert outcome.ok is True
    assert outcome.transcript == "Explain Python lists"
    assert outcome.reply_text == "Sure! Ready to help."
    assert spoken_texts == ["Sure! Ready to help."]
    assert mic_events == [True, False]

    # 2. Wake-word gate ignores utterance without "Hey Cossito"
    vm_wake = VoiceManager(
        cfg_mgr,
        db,
        orch,
        recognizer=_FakeRecognizer("Random background talk"),
        synthesizer=_FakeSynthesizer(),
    )
    outcome_ignored = vm_wake.run_voice_turn(require_wake_phrase=True)
    assert outcome_ignored.ok is True
    assert outcome_ignored.waiting_wake_word is True
