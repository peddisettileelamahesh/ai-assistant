"""Wake-word detection via openWakeWord (optional neural models) and 'Hey Cossito' phrase matching."""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

from voice.speech_recognition import SAMPLE_RATE, compute_rms

# Built-in pre-trained models bundled/supported by openWakeWord
OPENWAKEWORD_MODELS: list[tuple[str, str]] = [
    ("hey_jarvis", "Hey Jarvis (openWakeWord neural model)"),
    ("alexa", "Alexa (openWakeWord neural model)"),
    ("hey_mycroft", "Hey Mycroft (openWakeWord neural model)"),
    ("hey_rhasspy", "Hey Rhasspy (openWakeWord neural model)"),
]

WAKE_PHRASE_PATTERNS = [
    re.compile(r"^\s*(?:hey|hi|hello|ok|okay)?\s*coss?it+o[\s,.:!?]*(.*)$", re.IGNORECASE),
    re.compile(r"^\s*(?:హే|హాయ్|నమస్కారం)?\s*కోసిటో[\s,.:!?]*(.*)$"),
]


@dataclass(frozen=True)
class WakeMatch:
    """Result of checking a transcript for a wake phrase."""

    matched: bool
    remainder_command: str = ""


def match_wake_phrase(transcript: str) -> WakeMatch:
    """Check if transcript starts with 'Hey Cossito' / 'Cossito' / 'కోసిటో' and extract command."""
    text = (transcript or "").strip()
    if not text:
        return WakeMatch(matched=False)

    for pattern in WAKE_PHRASE_PATTERNS:
        m = pattern.match(text)
        if m:
            remainder = (m.group(1) or "").strip()
            return WakeMatch(matched=True, remainder_command=remainder)

    # Also match if 'cossito' appears right at start with minor Whisper phonetic variants
    lowered = text.lower()
    for alias in ("cosito", "cossito", "kasito", "coseto", "కోసిటో"):
        if alias in lowered[:24]:
            idx = lowered.find(alias) + len(alias)
            remainder = text[idx:].lstrip(" ,.:!?")
            return WakeMatch(matched=True, remainder_command=remainder)

    return WakeMatch(matched=False)


class WakeWordDetector:
    """Optional openWakeWord acoustic listener with visible mic lifecycle."""

    def __init__(self) -> None:
        self._stop_event = threading.Event()
        self._model: Any = None
        self._loaded_name: str = ""

    def stop(self) -> None:
        self._stop_event.set()

    def _ensure_model(self, model_name: str, on_status: Callable[[str], None] | None = None) -> Any:
        if self._model is not None and self._loaded_name == model_name:
            return self._model

        import openwakeword
        from openwakeword.model import Model

        if on_status:
            on_status(f"Loading openWakeWord '{model_name}' model...")
        # Ensure pre-trained model weights exist if openwakeword provides download helper
        download_fn = getattr(openwakeword.utils, "download_models", None)
        if callable(download_fn):
            try:
                download_fn(model_names=[model_name])
            except Exception:
                # Proceed if already cached locally; Model() will validate
                pass

        self._model = Model(wakeword_models=[model_name], inference_framework="onnx")
        self._loaded_name = model_name
        return self._model

    def wait_for_wake_word(
        self,
        *,
        model_name: str = "hey_jarvis",
        threshold: float = 0.5,
        on_level: Callable[[float], None] | None = None,
        on_status: Callable[[str], None] | None = None,
    ) -> tuple[bool, str]:
        """Listen on mic for an openWakeWord trigger. Returns (triggered, error_message)."""
        self._stop_event.clear()
        try:
            oww = self._ensure_model(model_name, on_status=on_status)
        except Exception as exc:
            return False, f"openWakeWord initialization failed: {exc}"

        triggered = False
        chunk_samples = 1280  # 80ms frame expected by openWakeWord at 16kHz

        try:
            import sounddevice as sd

            if on_status:
                on_status(f"Listening for wake word '{model_name}'...")

            with sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=chunk_samples,
            ) as stream:
                while not self._stop_event.is_set():
                    data, _overflowed = stream.read(chunk_samples)
                    mono_i16 = data[:, 0]
                    if on_level:
                        rms = compute_rms(mono_i16.astype(np.float32) / 32768.0)
                        on_level(min(1.0, rms * 10.0))

                    preds = oww.predict(mono_i16)
                    for score in preds.values():
                        if float(score) >= threshold:
                            triggered = True
                            break
                    if triggered:
                        break
                    time.sleep(0.005)
            return triggered, ""
        except Exception as exc:
            return False, f"Wake-word audio error: {exc}"
        finally:
            if on_level:
                on_level(0.0)
