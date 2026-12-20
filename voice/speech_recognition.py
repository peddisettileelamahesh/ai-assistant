"""Speech recognition (faster-whisper + sounddevice) with English/Telugu auto-detection & noise handling."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

SAMPLE_RATE = 16000


@dataclass(frozen=True)
class TranscriptionResult:
    """Outcome of recording and/or transcribing user speech."""

    ok: bool
    text: str = ""
    detected_language: str = "en"
    language_probability: float = 0.0
    cancelled: bool = False
    no_speech: bool = False
    error_message: str = ""


def compute_rms(audio: np.ndarray) -> float:
    """Compute root-mean-square energy of a float32 audio buffer."""
    if audio.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(audio, dtype=np.float64))))


def trim_silence(
    audio: np.ndarray,
    threshold: float,
    sample_rate: int = SAMPLE_RATE,
    pad_seconds: float = 0.2,
) -> tuple[np.ndarray, bool]:
    """Trim leading/trailing noise below `threshold` using windowed RMS energy.

    Returns (trimmed_audio, has_speech).
    """
    if audio.size == 0:
        return audio, False

    win = max(160, int(sample_rate * 0.03))  # 30ms windows
    num_windows = max(1, len(audio) // win)
    speech_indices: list[int] = []

    for i in range(num_windows):
        chunk = audio[i * win : (i + 1) * win]
        if compute_rms(chunk) >= threshold:
            speech_indices.append(i)

    if not speech_indices:
        return np.zeros((0,), dtype=np.float32), False

    pad_samples = int(pad_seconds * sample_rate)
    start = max(0, speech_indices[0] * win - pad_samples)
    end = min(len(audio), (speech_indices[-1] + 1) * win + pad_samples)
    return audio[start:end].astype(np.float32), True


class SpeechRecognizer:
    """Explicit-consent microphone capture, noise calibration, and faster-whisper STT."""

    def __init__(self) -> None:
        self._model: Any = None
        self._loaded_model_size: str = ""
        self._model_lock = threading.Lock()
        self._stop_recording_event = threading.Event()
        self._cancel_recording_event = threading.Event()
        self._mic_active = False

    @property
    def is_mic_active(self) -> bool:
        return self._mic_active

    def stop_listening(self) -> None:
        """Stop capturing and proceed to transcribe captured speech."""
        self._stop_recording_event.set()

    def cancel_listening(self) -> None:
        """Abort capture immediately and discard audio."""
        self._cancel_recording_event.set()
        self._stop_recording_event.set()

    def _get_whisper_model(
        self, model_size: str, on_status: Callable[[str], None] | None = None
    ) -> Any:
        with self._model_lock:
            if self._model is not None and self._loaded_model_size == model_size:
                return self._model

            from faster_whisper import WhisperModel

            if on_status:
                on_status(f"Loading faster-whisper '{model_size}' model (first run downloads weights)...")
            self._model = WhisperModel(model_size, device="cpu", compute_type="int8")
            self._loaded_model_size = model_size
            return self._model

    def calibrate_noise_floor(self, duration_sec: float = 1.2) -> tuple[bool, float, str]:
        """Measure ambient room noise over `duration_sec` and suggest a safe RMS threshold."""
        try:
            import sounddevice as sd

            frames = int(SAMPLE_RATE * duration_sec)
            self._mic_active = True
            audio = sd.rec(frames, samplerate=SAMPLE_RATE, channels=1, dtype="float32")
            sd.wait()
            flat = audio.reshape(-1)
            ambient_rms = compute_rms(flat)
            suggested = max(0.008, min(0.12, round(ambient_rms * 2.5 + 0.005, 4)))
            return (
                True,
                suggested,
                f"Calibrated ambient noise RMS={ambient_rms:.4f}. Threshold set to {suggested:.4f}.",
            )
        except Exception as exc:
            return False, 0.015, f"Microphone calibration failed: {exc}"
        finally:
            self._mic_active = False

    def record_utterance(
        self,
        *,
        noise_threshold: float = 0.015,
        silence_duration_sec: float = 1.4,
        max_duration_sec: float = 20.0,
        auto_stop_on_silence: bool = True,
        on_level: Callable[[float], None] | None = None,
    ) -> tuple[np.ndarray, bool, str]:
        """Capture 16kHz mono speech from the default microphone with visible level feedback.

        Returns (audio_float32, cancelled, error_message).
        """
        self._stop_recording_event.clear()
        self._cancel_recording_event.clear()

        chunks: list[np.ndarray] = []
        speech_started = False
        last_speech_time = time.monotonic()
        start_time = last_speech_time
        block_size = 1024  # ~64ms at 16kHz

        try:
            import sounddevice as sd

            def callback(indata, frames, time_info, status) -> None:  # noqa: ARG001
                nonlocal speech_started, last_speech_time
                mono = indata[:, 0].copy()
                rms = compute_rms(mono)
                if on_level:
                    on_level(min(1.0, rms * 10.0))
                chunks.append(mono)
                now = time.monotonic()
                if rms >= noise_threshold:
                    speech_started = True
                    last_speech_time = now

            self._mic_active = True
            with sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=block_size,
                callback=callback,
            ):
                while not self._stop_recording_event.is_set():
                    now = time.monotonic()
                    if now - start_time >= max_duration_sec:
                        break
                    if (
                        auto_stop_on_silence
                        and speech_started
                        and (now - last_speech_time) >= silence_duration_sec
                    ):
                        break
                    time.sleep(0.05)

            if self._cancel_recording_event.is_set():
                return np.zeros((0,), dtype=np.float32), True, ""

            if not chunks:
                return np.zeros((0,), dtype=np.float32), False, ""

            return np.concatenate(chunks).astype(np.float32), False, ""
        except Exception as exc:
            return np.zeros((0,), dtype=np.float32), False, f"Microphone capture error: {exc}"
        finally:
            self._mic_active = False
            if on_level:
                on_level(0.0)

    def transcribe_audio(
        self,
        audio: np.ndarray,
        *,
        language_pref: str = "auto",
        model_size: str = "small",
        noise_threshold: float = 0.015,
        on_status: Callable[[str], None] | None = None,
    ) -> TranscriptionResult:
        """Trim silence and transcribe audio using faster-whisper (English & Telugu)."""
        trimmed, has_speech = trim_silence(audio, threshold=noise_threshold)
        if not has_speech or trimmed.size < int(SAMPLE_RATE * 0.25):
            return TranscriptionResult(
                ok=True,
                text="",
                no_speech=True,
            )

        try:
            model = self._get_whisper_model(model_size, on_status=on_status)
            if on_status:
                on_status("Transcribing speech...")

            lang_arg = language_pref if language_pref in ("en", "te") else None
            segments, info = model.transcribe(
                trimmed,
                language=lang_arg,
                vad_filter=True,
                beam_size=5,
            )
            text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
            detected = getattr(info, "language", None) or (lang_arg or "en")
            prob = float(getattr(info, "language_probability", 1.0) or 0.0)

            if not text:
                return TranscriptionResult(
                    ok=True,
                    text="",
                    detected_language=detected,
                    language_probability=prob,
                    no_speech=True,
                )

            return TranscriptionResult(
                ok=True,
                text=text,
                detected_language=detected,
                language_probability=prob,
                no_speech=False,
            )
        except Exception as exc:
            return TranscriptionResult(
                ok=False,
                error_message=f"Speech recognition failed: {exc}",
            )
