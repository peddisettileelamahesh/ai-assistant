"""Dedicated Voice Assistant panel with visible microphone status, noise calibration, wake word, and interruption."""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from app.startup import AppContext
from core.ai_engine import ChatTurn
from ui.components.avatar import CossitoAvatar
from voice.voice_manager import VoiceTurnOutcome


class _VoiceTurnWorker(QObject):
    """Runs one voice turn (or calibration / TTS test) off the UI thread."""

    state_changed = Signal(str, str)
    mic_changed = Signal(bool)
    level_changed = Signal(float)
    transcript_ready = Signal(str, str)
    ai_delta = Signal(str)
    finished = Signal(object)  # VoiceTurnOutcome

    def __init__(
        self,
        ctx: AppContext,
        conversation_id: int | None,
        private_session: bool,
        session_history: list[ChatTurn],
        require_wake_phrase: bool,
    ) -> None:
        super().__init__()
        self.ctx = ctx
        self.conversation_id = conversation_id
        self.private_session = private_session
        self.session_history = session_history
        self.require_wake_phrase = require_wake_phrase

    def run(self) -> None:
        outcome = self.ctx.voice_manager.run_voice_turn(
            conversation_id=self.conversation_id,
            private_session=self.private_session,
            session_history=self.session_history,
            require_wake_phrase=self.require_wake_phrase,
            on_state=lambda s, d: self.state_changed.emit(s, d),
            on_mic_active=lambda active: self.mic_changed.emit(active),
            on_level=lambda lvl: self.level_changed.emit(lvl),
            on_transcript=lambda txt, lang: self.transcript_ready.emit(txt, lang),
            on_ai_delta=lambda d: self.ai_delta.emit(d),
        )
        self.finished.emit(outcome)


class _CalibrateWorker(QObject):
    completed = Signal(bool, float, str)

    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx

    def run(self) -> None:
        ok, threshold, msg = self.ctx.voice_manager.recognizer.calibrate_noise_floor()
        self.completed.emit(ok, threshold, msg)


class _TestTTSWorker(QObject):
    completed = Signal(bool, str)

    def __init__(self, ctx: AppContext, text: str) -> None:
        super().__init__()
        self.ctx = ctx
        self.text = text

    def run(self) -> None:
        cfg = self.ctx.config_manager.config
        res = self.ctx.voice_manager.synthesizer.speak(
            self.text,
            language_pref=cfg.language,
            voice_en=cfg.voice_name_en,
            voice_te=cfg.voice_name_te,
            speed=cfg.voice_speed,
        )
        if res.ok:
            msg = "Voice playback stopped." if res.interrupted else f"Spoke sample using {res.voice_used}."
            self.completed.emit(True, msg)
        else:
            self.completed.emit(False, res.error_message)


class VoicePanelView(QWidget):
    """Natural English & Telugu Voice Assistant workspace."""

    activity_updated = Signal()

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._active_thread: QThread | None = None
        self._stop_continuous = False
        self._current_conv_id: int | None = None
        self._private_history: list[ChatTurn] = []
        self._streaming_reply_lbl: QLabel | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(14)

        # Header + Visible Mic Indicator
        hdr = QHBoxLayout()
        title = QLabel("Natural Voice Assistant (English & తెలుగు)")
        title.setObjectName("PageTitle")
        hdr.addWidget(title)
        hdr.addStretch()

        self.mic_badge = QLabel("Microphone OFF — Not Recording")
        self.mic_badge.setObjectName("BadgePhase")
        hdr.addWidget(self.mic_badge)
        outer.addLayout(hdr)

        # Hero Voice Stage Card
        stage = QFrame()
        stage.setObjectName("Card")
        sl = QHBoxLayout(stage)
        sl.setContentsMargins(20, 18, 20, 18)
        sl.setSpacing(18)

        self.avatar = CossitoAvatar(size=92)
        sl.addWidget(self.avatar)

        ctrl_col = QVBoxLayout()
        ctrl_col.setSpacing(8)

        self.status_lbl = QLabel("Ready. Press 'Start Listening' to speak in English or Telugu.")
        self.status_lbl.setObjectName("SectionTitle")
        self.status_lbl.setWordWrap(True)
        ctrl_col.addWidget(self.status_lbl)

        level_row = QHBoxLayout()
        lvl_txt = QLabel("Mic Level:")
        lvl_txt.setObjectName("MutedText")
        level_row.addWidget(lvl_txt)
        self.level_bar = QProgressBar()
        self.level_bar.setRange(0, 100)
        self.level_bar.setValue(0)
        self.level_bar.setTextVisible(False)
        level_row.addWidget(self.level_bar, 1)
        ctrl_col.addLayout(level_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.listen_btn = QPushButton("Start Listening")
        self.listen_btn.setObjectName("PrimaryButton")
        self.listen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.listen_btn.clicked.connect(self.start_listening)
        btn_row.addWidget(self.listen_btn)

        self.finish_btn = QPushButton("Finish & Send")
        self.finish_btn.setEnabled(False)
        self.finish_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.finish_btn.clicked.connect(self._finish_listening)
        btn_row.addWidget(self.finish_btn)

        self.interrupt_btn = QPushButton("Interrupt / Stop")
        self.interrupt_btn.setObjectName("DangerButton")
        self.interrupt_btn.setEnabled(False)
        self.interrupt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.interrupt_btn.clicked.connect(self.interrupt_all)
        btn_row.addWidget(self.interrupt_btn)

        self.calibrate_btn = QPushButton("Calibrate Noise")
        self.calibrate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.calibrate_btn.clicked.connect(self._calibrate_noise)
        btn_row.addWidget(self.calibrate_btn)

        self.test_tts_btn = QPushButton("Test Voice")
        self.test_tts_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_tts_btn.clicked.connect(self._test_voice_output)
        btn_row.addWidget(self.test_tts_btn)

        btn_row.addStretch()
        ctrl_col.addLayout(btn_row)
        sl.addLayout(ctrl_col, 1)
        outer.addWidget(stage)

        # Options Bar: Continuous Mode, Wake Word, Speed, Auto-Speak
        opts = QFrame()
        opts.setObjectName("SurfacePanel")
        ol = QHBoxLayout(opts)
        ol.setContentsMargins(14, 10, 14, 10)
        ol.setSpacing(14)

        self.continuous_chk = QCheckBox("Continuous Mode")
        self.continuous_chk.toggled.connect(self._save_voice_toggles)
        ol.addWidget(self.continuous_chk)

        self.wake_chk = QCheckBox("Wake Word ('Hey Cossito' / openWakeWord)")
        self.wake_chk.toggled.connect(self._save_voice_toggles)
        ol.addWidget(self.wake_chk)

        self.auto_tts_chk = QCheckBox("Speak Replies")
        self.auto_tts_chk.toggled.connect(self._save_voice_toggles)
        ol.addWidget(self.auto_tts_chk)

        ol.addStretch()

        spd_lbl = QLabel("Speed:")
        spd_lbl.setObjectName("MutedText")
        ol.addWidget(spd_lbl)

        self.speed_slider = QSlider(Qt.Orientation.Horizontal)
        self.speed_slider.setRange(60, 160)
        self.speed_slider.setFixedWidth(100)
        self.speed_slider.valueChanged.connect(self._on_speed_changed)
        ol.addWidget(self.speed_slider)

        self.speed_val_lbl = QLabel("1.0x")
        self.speed_val_lbl.setObjectName("MutedText")
        ol.addWidget(self.speed_val_lbl)

        self.lang_combo = QComboBox()
        self.lang_combo.addItem("Auto (EN / తెలుగు)", "auto")
        self.lang_combo.addItem("English", "en")
        self.lang_combo.addItem("Telugu (తెలుగు)", "te")
        self.lang_combo.currentIndexChanged.connect(self._on_lang_changed)
        ol.addWidget(self.lang_combo)
        outer.addWidget(opts)

        # Voice Transcript Feed
        feed_hdr = QHBoxLayout()
        feed_title = QLabel("Voice Conversation Transcript")
        feed_title.setObjectName("SectionTitle")
        feed_hdr.addWidget(feed_title)
        feed_hdr.addStretch()
        clear_btn = QPushButton("New Voice Session")
        clear_btn.setObjectName("PillButton")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._reset_session)
        feed_hdr.addWidget(clear_btn)
        outer.addLayout(feed_hdr)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.feed_container = QWidget()
        self.feed_layout = QVBoxLayout(self.feed_container)
        self.feed_layout.setContentsMargins(4, 4, 8, 4)
        self.feed_layout.setSpacing(8)
        self.feed_layout.addStretch()
        self.scroll.setWidget(self.feed_container)
        outer.addWidget(self.scroll, 1)

        self.sync_from_config()

    def sync_from_config(self) -> None:
        cfg = self.ctx.config_manager.config
        self.continuous_chk.blockSignals(True)
        self.wake_chk.blockSignals(True)
        self.auto_tts_chk.blockSignals(True)
        self.speed_slider.blockSignals(True)
        self.lang_combo.blockSignals(True)

        self.continuous_chk.setChecked(cfg.continuous_voice_mode)
        self.wake_chk.setChecked(cfg.wake_word_enabled)
        self.auto_tts_chk.setChecked(cfg.auto_tts_reply)
        self.speed_slider.setValue(int(round(cfg.voice_speed * 100)))
        self.speed_val_lbl.setText(f"{cfg.voice_speed:.1f}x")
        idx = self.lang_combo.findData(cfg.language)
        if idx >= 0:
            self.lang_combo.setCurrentIndex(idx)

        self.continuous_chk.blockSignals(False)
        self.wake_chk.blockSignals(False)
        self.auto_tts_chk.blockSignals(False)
        self.speed_slider.blockSignals(False)
        self.lang_combo.blockSignals(False)

    def _save_voice_toggles(self) -> None:
        self.ctx.config_manager.update(
            continuous_voice_mode=self.continuous_chk.isChecked(),
            wake_word_enabled=self.wake_chk.isChecked(),
            auto_tts_reply=self.auto_tts_chk.isChecked(),
        )

    def _on_speed_changed(self, value: int) -> None:
        spd = round(value / 100.0, 2)
        self.speed_val_lbl.setText(f"{spd:.1f}x")
        self.ctx.config_manager.update(voice_speed=spd)

    def _on_lang_changed(self) -> None:
        code = self.lang_combo.currentData()
        if code:
            self.ctx.config_manager.update(language=code)
            self.activity_updated.emit()

    def _set_mic_indicator(self, active: bool) -> None:
        if active:
            self.mic_badge.setText("MICROPHONE ACTIVE — Listening")
            self.mic_badge.setObjectName("BadgeReady")
        else:
            self.mic_badge.setText("Microphone OFF — Not Recording")
            self.mic_badge.setObjectName("BadgePhase")
        self.mic_badge.style().unpolish(self.mic_badge)
        self.mic_badge.style().polish(self.mic_badge)

    def _set_busy_controls(self, busy: bool) -> None:
        self.listen_btn.setEnabled(not busy)
        self.calibrate_btn.setEnabled(not busy)
        self.test_tts_btn.setEnabled(not busy)
        self.finish_btn.setEnabled(busy)
        self.interrupt_btn.setEnabled(busy)

    def start_listening(self) -> None:
        if self._active_thread is not None:
            return
        self._stop_continuous = False
        self._launch_turn()

    def _launch_turn(self) -> None:
        if self._active_thread is not None:
            return
        cfg = self.ctx.config_manager.config
        self._set_busy_controls(True)
        self._streaming_reply_lbl = None

        thread = QThread()
        worker = _VoiceTurnWorker(
            ctx=self.ctx,
            conversation_id=self._current_conv_id,
            private_session=cfg.privacy_mode,
            session_history=list(self._private_history),
            require_wake_phrase=self.wake_chk.isChecked(),
        )
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.state_changed.connect(self._on_state_changed)
        worker.mic_changed.connect(self._set_mic_indicator)
        worker.level_changed.connect(lambda lvl: self.level_bar.setValue(int(lvl * 100)))
        worker.transcript_ready.connect(self._on_transcript_ready)
        worker.ai_delta.connect(self._on_ai_delta)
        worker.finished.connect(self._on_turn_finished)
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._active_thread = thread
        thread.start()

    def _on_state_changed(self, state: str, detail: str) -> None:
        self.status_lbl.setText(detail)
        if state in ("listening", "wake_wait", "transcribing", "thinking"):
            self.avatar.set_state("thinking")
        elif state == "speaking":
            self.avatar.set_state("responding")
        else:
            self.avatar.set_state("idle")

    def _on_transcript_ready(self, text: str, detected_lang: str) -> None:
        self._add_card(f"You ({detected_lang.upper()})", text, is_user=True)
        self._streaming_reply_lbl = self._add_card("COSSITO AI", "", is_user=False)

    def _on_ai_delta(self, delta: str) -> None:
        if self._streaming_reply_lbl is not None:
            self._streaming_reply_lbl.setText(self._streaming_reply_lbl.text() + delta)
            self._scroll_bottom()

    def _on_turn_finished(self, outcome: VoiceTurnOutcome) -> None:
        self._active_thread = None
        self._set_mic_indicator(False)
        self.level_bar.setValue(0)
        self._set_busy_controls(False)

        if outcome.conversation_id is not None:
            self._current_conv_id = outcome.conversation_id
        elif self.ctx.config_manager.config.privacy_mode and outcome.ok and outcome.transcript and outcome.reply_text:
            self._private_history.append(ChatTurn(role="user", content=outcome.transcript))
            self._private_history.append(ChatTurn(role="assistant", content=outcome.reply_text))

        if not outcome.ok:
            self.avatar.set_state("error")
            self.status_lbl.setText(outcome.error_message)
            self._add_card("Voice Error", outcome.error_message, is_error=True)
        elif outcome.interrupted:
            self.avatar.set_state("idle")
            self.status_lbl.setText("Voice interaction interrupted.")
        elif outcome.no_speech:
            self.avatar.set_state("idle")
            self.status_lbl.setText("No speech detected above noise threshold.")
        elif outcome.waiting_wake_word:
            self.avatar.set_state("idle")
            self.status_lbl.setText(
                f"Ignored ('{outcome.transcript[:40]}...') — say 'Hey Cossito' to trigger."
            )
        else:
            if self._streaming_reply_lbl is None and outcome.reply_text:
                if outcome.transcript:
                    self._add_card(f"You ({outcome.detected_language.upper()})", outcome.transcript, is_user=True)
                self._add_card("COSSITO AI", outcome.reply_text, is_user=False)
            self.avatar.set_state("idle")
            self.status_lbl.setText("Ready.")

        self.activity_updated.emit()

        # Continue loop only if continuous mode is ON, user didn't interrupt, and no fatal error
        if (
            self.continuous_chk.isChecked()
            and not self._stop_continuous
            and not outcome.interrupted
            and outcome.ok
        ):
            self._launch_turn()

    def _finish_listening(self) -> None:
        self.ctx.voice_manager.stop_listening()

    def interrupt_all(self) -> None:
        self._stop_continuous = True
        self.ctx.voice_manager.interrupt()
        self.status_lbl.setText("Stopping voice playback / capture...")

    def _calibrate_noise(self) -> None:
        if self._active_thread is not None:
            return
        self._set_busy_controls(True)
        self._set_mic_indicator(True)
        self.status_lbl.setText("Measuring room background noise for 1.2s — stay quiet briefly...")

        thread = QThread()
        worker = _CalibrateWorker(self.ctx)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._on_calibrated)
        worker.completed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._active_thread = thread
        thread.start()

    def _on_calibrated(self, ok: bool, threshold: float, msg: str) -> None:
        self._active_thread = None
        self._set_mic_indicator(False)
        self._set_busy_controls(False)
        if ok:
            self.ctx.config_manager.update(noise_threshold=threshold)
        self.status_lbl.setText(msg)

    def _test_voice_output(self) -> None:
        if self._active_thread is not None:
            return
        cfg = self.ctx.config_manager.config
        sample = (
            "నమస్కారం! నేను కోసిటో AI. మీ తెలుగు మరియు ఇంగ్లీష్ వాయిస్ అసిస్టెంట్ సిద్ధంగా ఉంది."
            if cfg.language == "te"
            else "Hello! I am Cossito AI. Your natural English and Telugu voice assistant is ready."
        )
        self._set_busy_controls(True)
        self.avatar.set_state("responding")
        self.status_lbl.setText("Synthesizing & playing sample voice...")

        thread = QThread()
        worker = _TestTTSWorker(self.ctx, sample)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._on_tts_test_done)
        worker.completed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._active_thread = thread
        thread.start()

    def _on_tts_test_done(self, ok: bool, msg: str) -> None:
        self._active_thread = None
        self._set_busy_controls(False)
        self.avatar.set_state("idle" if ok else "error")
        self.status_lbl.setText(msg)

    def _add_card(
        self, sender: str, text: str, *, is_user: bool = False, is_error: bool = False
    ) -> QLabel:
        card = QFrame()
        if is_error:
            card.setObjectName("ErrorBubble")
        elif is_user:
            card.setObjectName("UserBubble")
        else:
            card.setObjectName("AssistantBubble")

        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(4)

        hdr = QLabel(sender)
        hdr.setStyleSheet("font-weight: 700; font-size: 12px;")
        cl.addWidget(hdr)

        body = QLabel(text)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        cl.addWidget(body)

        self.feed_layout.insertWidget(self.feed_layout.count() - 1, card)
        self._scroll_bottom()
        return body

    def _scroll_bottom(self) -> None:
        sb = self.scroll.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _reset_session(self) -> None:
        if self._active_thread is not None:
            return
        self._current_conv_id = None
        self._private_history.clear()
        while self.feed_layout.count() > 1:
            item = self.feed_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.status_lbl.setText("Started a fresh voice session.")

    def shutdown(self) -> None:
        self._stop_continuous = True
        self.ctx.voice_manager.interrupt()
        if self._active_thread is not None and self._active_thread.isRunning():
            self._active_thread.quit()
            self._active_thread.wait(2500)
