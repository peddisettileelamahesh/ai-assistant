"""High-level VoiceManager coordinating STT, Wake Word, Orchestrator AI turns, TTS, and Interruption."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable

from config.settings import ConfigManager
from core.ai_engine import ChatTurn
from core.orchestrator import OrchestratedReply, Orchestrator
from memory.database import DatabaseManager
from voice.speech_recognition import SpeechRecognizer, TranscriptionResult
from voice.speech_synthesis import SpeechSynthesizer, TTSResult
from voice.wake_word import WakeWordDetector, match_wake_phrase


@dataclass(frozen=True)
class VoiceTurnOutcome:
    """Complete result of a single voice interaction cycle."""

    ok: bool
    transcript: str = ""
    detected_language: str = "en"
    reply_text: str = ""
    conversation_id: int | None = None
    interrupted: bool = False
    no_speech: bool = False
    waiting_wake_word: bool = False
    error_message: str = ""


class VoiceManager:
    """Coordinates voice capture, wake word, AI orchestration, speech output, and interruption."""

    def __init__(
        self,
        config_manager: ConfigManager,
        db: DatabaseManager,
        orchestrator: Orchestrator,
        recognizer: SpeechRecognizer | None = None,
        synthesizer: SpeechSynthesizer | None = None,
        wake_detector: WakeWordDetector | None = None,
    ) -> None:
        self.config_manager = config_manager
        self.db = db
        self.orchestrator = orchestrator
        self.recognizer = recognizer or SpeechRecognizer()
        self.synthesizer = synthesizer or SpeechSynthesizer()
        self.wake_detector = wake_detector or WakeWordDetector()
        self._cancel_ai_event = threading.Event()

    def interrupt(self) -> None:
        """Immediately stop TTS playback and cancel any in-flight AI generation or recording."""
        self._cancel_ai_event.set()
        self.synthesizer.stop()
        self.recognizer.cancel_listening()
        self.wake_detector.stop()

    def stop_speaking(self) -> None:
        """Stop only TTS playback immediately."""
        self.synthesizer.stop()

    def stop_listening(self) -> None:
        """Finish recording early and transcribe what was spoken so far."""
        self.recognizer.stop_listening()

    def run_voice_turn(
        self,
        *,
        conversation_id: int | None = None,
        private_session: bool = False,
        session_history: list[ChatTurn] | None = None,
        require_wake_phrase: bool = False,
        on_state: Callable[[str, str], None] | None = None,
        on_mic_active: Callable[[bool], None] | None = None,
        on_level: Callable[[float], None] | None = None,
        on_transcript: Callable[[str, str], None] | None = None,
        on_ai_delta: Callable[[str], None] | None = None,
    ) -> VoiceTurnOutcome:
        """Execute one full Listen -> Transcribe -> AI Reply -> Speak cycle."""
        self._cancel_ai_event.clear()
        cfg = self.config_manager.config

        def emit_state(state: str, detail: str) -> None:
            if on_state:
                on_state(state, detail)

        # Optional openWakeWord pre-trigger
        if require_wake_phrase and cfg.wake_word_mode == "openwakeword":
            emit_state("wake_wait", f"Microphone active — waiting for '{cfg.wake_word_model}'...")
            if on_mic_active:
                on_mic_active(True)
            triggered, wake_err = self.wake_detector.wait_for_wake_word(
                model_name=cfg.wake_word_model,
                on_level=on_level,
                on_status=lambda s: emit_state("wake_wait", s),
            )
            if on_mic_active:
                on_mic_active(False)
            if wake_err:
                return VoiceTurnOutcome(ok=False, error_message=wake_err)
            if not triggered:
                return VoiceTurnOutcome(ok=True, interrupted=True)

        # Capture user utterance with visible mic indicator
        emit_state("listening", "Microphone active — listening...")
        if on_mic_active:
            on_mic_active(True)
        self.db.log_activity("Voice", "Microphone activated", "completed", "User-initiated capture")

        audio, cancelled, cap_err = self.recognizer.record_utterance(
            noise_threshold=cfg.noise_threshold,
            on_level=on_level,
        )
        if on_mic_active:
            on_mic_active(False)

        if cap_err:
            return VoiceTurnOutcome(ok=False, error_message=cap_err)
        if cancelled:
            return VoiceTurnOutcome(ok=True, interrupted=True)

        emit_state("transcribing", "Transcribing speech...")
        stt: TranscriptionResult = self.recognizer.transcribe_audio(
            audio,
            language_pref=cfg.language,
            model_size=cfg.whisper_model,
            noise_threshold=cfg.noise_threshold,
            on_status=lambda msg: emit_state("transcribing", msg),
        )
        if not stt.ok:
            return VoiceTurnOutcome(ok=False, error_message=stt.error_message)
        if stt.no_speech or not stt.text:
            return VoiceTurnOutcome(ok=True, no_speech=True)

        user_text = stt.text
        if require_wake_phrase and cfg.wake_word_mode == "phrase":
            match = match_wake_phrase(user_text)
            if not match.matched:
                return VoiceTurnOutcome(
                    ok=True,
                    transcript=user_text,
                    detected_language=stt.detected_language,
                    waiting_wake_word=True,
                )
            if not match.remainder_command:
                # User only said "Hey Cossito" -> acknowledge warmly!
                ack = "Yes, I'm listening! How can I help?"
                if cfg.language == "te" or stt.detected_language == "te":
                    ack = "అవును, వింటున్నాను! చెప్పండి, ఎలా సహాయం చేయగలను?"
                if cfg.auto_tts_reply:
                    emit_state("speaking", "Speaking acknowledgment...")
                    self.synthesizer.speak(
                        ack,
                        language_pref=cfg.language,
                        voice_en=cfg.voice_name_en,
                        voice_te=cfg.voice_name_te,
                        speed=cfg.voice_speed,
                    )
                return VoiceTurnOutcome(
                    ok=True,
                    transcript=user_text,
                    detected_language=stt.detected_language,
                    reply_text=ack,
                )
            user_text = match.remainder_command

        if on_transcript:
            on_transcript(user_text, stt.detected_language)

        emit_state("thinking", "Thinking...")
        orch_reply: OrchestratedReply = self.orchestrator.handle_user_message(
            user_text,
            conversation_id=conversation_id,
            private_session=private_session,
            session_history=session_history,
            on_delta=on_ai_delta,
            should_cancel=lambda: self._cancel_ai_event.is_set(),
        )

        ai_res = orch_reply.ai_result
        if not ai_res.ok:
            return VoiceTurnOutcome(
                ok=False,
                transcript=user_text,
                detected_language=stt.detected_language,
                conversation_id=orch_reply.conversation_id,
                error_message=ai_res.error_message,
            )

        if ai_res.cancelled:
            return VoiceTurnOutcome(
                ok=True,
                transcript=user_text,
                detected_language=stt.detected_language,
                reply_text=ai_res.text,
                conversation_id=orch_reply.conversation_id,
                interrupted=True,
            )

        tts_interrupted = False
        if cfg.auto_tts_reply and ai_res.text:
            emit_state("speaking", "Speaking response (click Interrupt to stop)...")
            tts_res: TTSResult = self.synthesizer.speak(
                ai_res.text,
                language_pref=cfg.language if cfg.language != "auto" else stt.detected_language,
                voice_en=cfg.voice_name_en,
                voice_te=cfg.voice_name_te,
                speed=cfg.voice_speed,
            )
            tts_interrupted = tts_res.interrupted
            if not tts_res.ok and tts_res.error_message:
                self.db.log_activity("Voice", "TTS playback", "failed", tts_res.error_message[:120])

        return VoiceTurnOutcome(
            ok=True,
            transcript=user_text,
            detected_language=stt.detected_language,
            reply_text=ai_res.text,
            conversation_id=orch_reply.conversation_id,
            interrupted=tts_interrupted,
        )
