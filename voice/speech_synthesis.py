"""Text-to-Speech synthesis using Edge TTS with instant interruption and speed control."""

from __future__ import annotations

import asyncio
import io
import re
import threading
from dataclasses import dataclass
from typing import Callable

import numpy as np

from language.language_manager import LanguageManager

ENGLISH_VOICES: list[tuple[str, str]] = [
    ("en-US-AriaNeural", "English (US) — Aria (Warm, Natural)"),
    ("en-US-GuyNeural", "English (US) — Guy (Clear, Friendly)"),
    ("en-IN-NeerjaNeural", "English (India) — Neerja (Natural)"),
    ("en-IN-PrabhatNeural", "English (India) — Prabhat (Natural)"),
]

TELUGU_VOICES: list[tuple[str, str]] = [
    ("te-IN-ShrutiNeural", "Telugu (తెలుగు) — Shruti (Natural)"),
    ("te-IN-MohanNeural", "Telugu (తెలుగు) — Mohan (Natural)"),
]


@dataclass(frozen=True)
class TTSResult:
    """Outcome of a speech synthesis + playback operation."""

    ok: bool
    interrupted: bool = False
    voice_used: str = ""
    error_message: str = ""


def clean_text_for_speech(text: str) -> str:
    """Strip markdown symbols and URLs so spoken responses sound natural."""
    cleaned = re.sub(r"```[\s\S]*?```", " code snippet omitted. ", text)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"https?://\S+", "", cleaned)
    cleaned = re.sub(r"[#*_~>|]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def speed_to_edge_rate(speed: float) -> str:
    """Convert numeric multiplier (0.5..2.0) to Edge TTS percentage string."""
    clamped = max(0.5, min(2.0, float(speed)))
    pct = int(round((clamped - 1.0) * 100))
    return f"+{pct}%" if pct >= 0 else f"{pct}%"


def decode_mp3_bytes_to_pcm(mp3_bytes: bytes) -> tuple[np.ndarray, int]:
    """Decode in-memory MP3 audio into mono/stereo float32 numpy array using PyAV."""
    import av

    container = av.open(io.BytesIO(mp3_bytes), format="mp3")
    stream = container.streams.audio[0]
    sample_rate = int(stream.rate or 24000)
    resampler = av.audio.resampler.AudioResampler(format="flt", layout="mono", rate=sample_rate)

    frames: list[np.ndarray] = []
    for packet in container.demux(stream):
        for frame in packet.decode():
            for resampled in resampler.resample(frame):
                arr = resampled.to_ndarray()
                frames.append(arr.reshape(-1))
    container.close()

    if not frames:
        return np.zeros((0,), dtype=np.float32), sample_rate
    pcm = np.concatenate(frames).astype(np.float32)
    return pcm, sample_rate


class SpeechSynthesizer:
    """Synthesizes natural English & Telugu speech via Edge TTS with instant barge-in stop."""

    def __init__(self) -> None:
        self._stop_event = threading.Event()
        self._speaking_lock = threading.Lock()
        self._is_speaking = False

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking

    def stop(self) -> None:
        """Immediately interrupt any ongoing synthesis or audio playback."""
        self._stop_event.set()
        try:
            import sounddevice as sd

            sd.stop()
        except Exception:
            pass

    @staticmethod
    def select_voice(
        text: str,
        language_pref: str = "auto",
        voice_en: str = "en-US-AriaNeural",
        voice_te: str = "te-IN-ShrutiNeural",
    ) -> str:
        lang = LanguageManager.resolve_response_language(language_pref, text)
        return voice_te if lang == "te" else voice_en

    async def _synthesize_mp3(self, text: str, voice: str, rate: str) -> bytes:
        import edge_tts

        communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
        chunks: list[bytes] = []
        async for msg in communicate.stream():
            if self._stop_event.is_set():
                break
            if msg.get("type") == "audio":
                chunks.append(msg["data"])
        return b"".join(chunks)

    def speak(
        self,
        text: str,
        *,
        language_pref: str = "auto",
        voice_en: str = "en-US-AriaNeural",
        voice_te: str = "te-IN-ShrutiNeural",
        speed: float = 1.0,
        on_start: Callable[[str], None] | None = None,
    ) -> TTSResult:
        """Synthesize and play speech synchronously; call `stop()` from another thread to interrupt."""
        spoken = clean_text_for_speech(text)
        if not spoken:
            return TTSResult(ok=False, error_message="Nothing speakable in text.")

        voice = self.select_voice(spoken, language_pref, voice_en, voice_te)
        rate = speed_to_edge_rate(speed)

        with self._speaking_lock:
            self._stop_event.clear()
            self._is_speaking = True
            try:
                if on_start:
                    on_start(voice)

                mp3_bytes = asyncio.run(self._synthesize_mp3(spoken, voice, rate))
                if self._stop_event.is_set():
                    return TTSResult(ok=True, interrupted=True, voice_used=voice)
                if not mp3_bytes:
                    return TTSResult(
                        ok=False,
                        voice_used=voice,
                        error_message="Edge TTS returned no audio data.",
                    )

                pcm, sample_rate = decode_mp3_bytes_to_pcm(mp3_bytes)
                if pcm.size == 0:
                    return TTSResult(
                        ok=False,
                        voice_used=voice,
                        error_message="Failed to decode synthesized audio stream.",
                    )

                interrupted = self._play_pcm_cancellable(pcm, sample_rate)
                return TTSResult(ok=True, interrupted=interrupted, voice_used=voice)

            except Exception as exc:
                return TTSResult(
                    ok=False,
                    voice_used=voice,
                    error_message=f"Speech synthesis error ({voice}): {exc}",
                )
            finally:
                self._is_speaking = False

    def _play_pcm_cancellable(self, pcm: np.ndarray, sample_rate: int) -> bool:
        import sounddevice as sd

        chunk_size = max(512, int(sample_rate * 0.05))  # 50ms chunks for fast interruption
        idx = 0
        total = pcm.shape[0]
        interrupted = False

        with sd.OutputStream(samplerate=sample_rate, channels=1, dtype="float32") as stream:
            while idx < total:
                if self._stop_event.is_set():
                    interrupted = True
                    stream.abort()
                    break
                end = min(total, idx + chunk_size)
                block = pcm[idx:end].reshape(-1, 1)
                stream.write(block)
                idx = end
        return interrupted
