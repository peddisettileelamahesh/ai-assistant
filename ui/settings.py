"""Settings view for AI model, Windows Credential Manager API keys, language, privacy, and theme."""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from app.startup import AppContext
from config.settings import AVAILABLE_MODELS, AVAILABLE_PROVIDERS, GEMINI_MODELS, VALID_WHISPER_MODELS
from core.personality import PERSONALITY_MODES
from language.language_manager import LANGUAGE_LABELS
from voice.speech_synthesis import ENGLISH_VOICES, TELUGU_VOICES
from voice.wake_word import OPENWAKEWORD_MODELS


class _ConnectionTestWorker(QObject):
    """Tests the active AI provider API key in a background thread."""

    completed = Signal(bool, str)

    def __init__(self, ctx: AppContext, model: str, provider: str = "openai") -> None:
        super().__init__()
        self.ctx = ctx
        self.model = model
        self.provider = provider

    def run(self) -> None:
        ok, msg = self.ctx.ai_engine.test_connection(self.model, provider=self.provider)
        self.completed.emit(ok, msg)


class SettingsView(QWidget):
    """Comprehensive Phase 1 settings panel with real persistence and Credential Manager."""

    settings_changed = Signal()
    theme_changed = Signal(str)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._test_thread: QThread | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 22, 24, 24)
        layout.setSpacing(16)

        title = QLabel("Settings & Configuration")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        # 1. API Key & Security Card
        api_card = QFrame()
        api_card.setObjectName("Card")
        al = QVBoxLayout(api_card)
        al.setContentsMargins(18, 16, 18, 16)
        al.setSpacing(10)

        api_hdr = QLabel("OpenAI API Key (Windows Credential Manager)")
        api_hdr.setObjectName("SectionTitle")
        al.addWidget(api_hdr)

        self.key_status_lbl = QLabel()
        self.key_status_lbl.setObjectName("MutedText")
        al.addWidget(self.key_status_lbl)

        key_row = QHBoxLayout()
        self.api_key_input = QLineEdit()
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_input.setPlaceholderText("Enter sk-... key (stored encrypted in Windows Credential Manager)")
        key_row.addWidget(self.api_key_input, 1)

        save_key_btn = QPushButton("Save Key")
        save_key_btn.setObjectName("PrimaryButton")
        save_key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_key_btn.clicked.connect(self._save_api_key)
        key_row.addWidget(save_key_btn)

        self.test_btn = QPushButton("Test Connection")
        self.test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_btn.clicked.connect(self._test_connection)
        key_row.addWidget(self.test_btn)

        clear_key_btn = QPushButton("Remove Saved Key")
        clear_key_btn.setObjectName("DangerButton")
        clear_key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_key_btn.clicked.connect(self._clear_api_key)
        key_row.addWidget(clear_key_btn)
        al.addLayout(key_row)

        self.test_result_lbl = QLabel("")
        self.test_result_lbl.setWordWrap(True)
        self.test_result_lbl.setObjectName("MutedText")
        al.addWidget(self.test_result_lbl)
        layout.addWidget(api_card)

        # 1b. Google Gemini API Key Card
        gem_card = QFrame()
        gem_card.setObjectName("Card")
        gem_l = QVBoxLayout(gem_card)
        gem_l.setContentsMargins(18, 16, 18, 16)
        gem_l.setSpacing(10)

        gem_hdr = QLabel("Google Gemini API Key (Windows Credential Manager)")
        gem_hdr.setObjectName("SectionTitle")
        gem_l.addWidget(gem_hdr)

        self.gemini_status_lbl = QLabel()
        self.gemini_status_lbl.setObjectName("MutedText")
        gem_l.addWidget(self.gemini_status_lbl)

        gem_row = QHBoxLayout()
        self.gemini_key_input = QLineEdit()
        self.gemini_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.gemini_key_input.setPlaceholderText("Enter AIza... key (stored encrypted in Windows Credential Manager)")
        gem_row.addWidget(self.gemini_key_input, 1)

        save_gem_btn = QPushButton("Save Gemini Key")
        save_gem_btn.setObjectName("PrimaryButton")
        save_gem_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_gem_btn.clicked.connect(self._save_gemini_key)
        gem_row.addWidget(save_gem_btn)

        self.test_gem_btn = QPushButton("Test Gemini")
        self.test_gem_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_gem_btn.clicked.connect(lambda: self._test_connection(provider="gemini"))
        gem_row.addWidget(self.test_gem_btn)

        clear_gem_btn = QPushButton("Remove Gemini Key")
        clear_gem_btn.setObjectName("DangerButton")
        clear_gem_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_gem_btn.clicked.connect(self._clear_gemini_key)
        gem_row.addWidget(clear_gem_btn)
        gem_l.addLayout(gem_row)
        layout.addWidget(gem_card)

        # 2. General, Model, Language & Personality Card
        gen_card = QFrame()
        gen_card.setObjectName("Card")
        gl = QVBoxLayout(gen_card)
        gl.setContentsMargins(18, 16, 18, 16)
        gl.setSpacing(12)

        gen_hdr = QLabel("Assistant Behavior & Appearance")
        gen_hdr.setObjectName("SectionTitle")
        gl.addWidget(gen_hdr)

        form = QFormLayout()
        form.setSpacing(10)

        self.user_name_input = QLineEdit()
        self.user_name_input.setPlaceholderText("How Cossito should greet you")
        form.addRow("Your Name:", self.user_name_input)

        self.provider_combo = QComboBox()
        for pkey, plabel in AVAILABLE_PROVIDERS:
            self.provider_combo.addItem(plabel, pkey)
        form.addRow("Active AI Provider:", self.provider_combo)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        for m in AVAILABLE_MODELS:
            self.model_combo.addItem(m)
        form.addRow("OpenAI Model:", self.model_combo)

        self.gemini_model_combo = QComboBox()
        self.gemini_model_combo.setEditable(True)
        for m in GEMINI_MODELS:
            self.gemini_model_combo.addItem(m)
        form.addRow("Gemini Model:", self.gemini_model_combo)

        self.lang_combo = QComboBox()
        for code, label in LANGUAGE_LABELS.items():
            self.lang_combo.addItem(label, code)
        form.addRow("Language:", self.lang_combo)

        self.mode_combo = QComboBox()
        for key, mode in PERSONALITY_MODES.items():
            self.mode_combo.addItem(f"{mode.label} — {mode.description}", key)
        form.addRow("Default Mode:", self.mode_combo)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Deep Navy (Default)", "dark_navy")
        self.theme_combo.addItem("Charcoal Slate", "charcoal_slate")
        form.addRow("Theme:", self.theme_combo)

        gl.addLayout(form)
        layout.addWidget(gen_card)

        # 3. Voice Assistant Settings Card (Phase 2)
        voice_card = QFrame()
        voice_card.setObjectName("Card")
        vl = QVBoxLayout(voice_card)
        vl.setContentsMargins(18, 16, 18, 16)
        vl.setSpacing(10)

        v_hdr = QLabel("Voice Assistant Settings (English & తెలుగు)")
        v_hdr.setObjectName("SectionTitle")
        vl.addWidget(v_hdr)

        v_form = QFormLayout()
        v_form.setSpacing(10)

        self.whisper_combo = QComboBox()
        for wm in VALID_WHISPER_MODELS:
            self.whisper_combo.addItem(wm, wm)
        v_form.addRow("Speech Recognition (Whisper):", self.whisper_combo)

        self.voice_en_combo = QComboBox()
        for vid, vlabel in ENGLISH_VOICES:
            self.voice_en_combo.addItem(vlabel, vid)
        v_form.addRow("English Voice (Edge TTS):", self.voice_en_combo)

        self.voice_te_combo = QComboBox()
        for vid, vlabel in TELUGU_VOICES:
            self.voice_te_combo.addItem(vlabel, vid)
        v_form.addRow("Telugu Voice (Edge TTS):", self.voice_te_combo)

        spd_row = QHBoxLayout()
        self.voice_speed_slider = QSlider(Qt.Orientation.Horizontal)
        self.voice_speed_slider.setRange(50, 200)
        self.voice_speed_lbl = QLabel("1.0x")
        self.voice_speed_lbl.setObjectName("MutedText")
        self.voice_speed_slider.valueChanged.connect(
            lambda v: self.voice_speed_lbl.setText(f"{v / 100.0:.2f}x")
        )
        spd_row.addWidget(self.voice_speed_slider, 1)
        spd_row.addWidget(self.voice_speed_lbl)
        v_form.addRow("Speaking Speed:", spd_row)

        self.wake_mode_combo = QComboBox()
        self.wake_mode_combo.addItem("Transcript Phrase ('Hey Cossito' / 'హే కోసిటో')", "phrase")
        self.wake_mode_combo.addItem("Acoustic Neural Model (openWakeWord)", "openwakeword")
        v_form.addRow("Wake-Word Mode:", self.wake_mode_combo)

        self.wake_model_combo = QComboBox()
        for wkey, wlabel in OPENWAKEWORD_MODELS:
            self.wake_model_combo.addItem(wlabel, wkey)
        v_form.addRow("openWakeWord Model:", self.wake_model_combo)

        vl.addLayout(v_form)

        self.auto_tts_chk = QCheckBox("Automatically speak replies in Voice Assistant")
        self.continuous_voice_chk = QCheckBox("Enable Continuous Voice Conversation Mode by default")
        self.wake_enabled_chk = QCheckBox("Require Wake Word before processing voice commands")
        vl.addWidget(self.auto_tts_chk)
        vl.addWidget(self.continuous_voice_chk)
        vl.addWidget(self.wake_enabled_chk)
        layout.addWidget(voice_card)

        # 4. Privacy & Memory Controls
        priv_card = QFrame()
        priv_card.setObjectName("Card")
        pl = QVBoxLayout(priv_card)
        pl.setContentsMargins(18, 16, 18, 16)
        pl.setSpacing(10)

        priv_hdr = QLabel("Privacy, Memory & Notifications")
        priv_hdr.setObjectName("SectionTitle")
        pl.addWidget(priv_hdr)

        self.memory_chk = QCheckBox("Save conversation history locally in SQLite")
        self.privacy_chk = QCheckBox("Enable Privacy Mode (do not persist any new chats)")
        self.notif_chk = QCheckBox("Enable assistant status notifications")
        pl.addWidget(self.memory_chk)
        pl.addWidget(self.privacy_chk)
        pl.addWidget(self.notif_chk)

        btn_row = QHBoxLayout()
        save_prefs_btn = QPushButton("Save Preferences")
        save_prefs_btn.setObjectName("PrimaryButton")
        save_prefs_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_prefs_btn.clicked.connect(self._save_preferences)
        btn_row.addWidget(save_prefs_btn)

        clear_hist_btn = QPushButton("Delete All Saved Chats")
        clear_hist_btn.setObjectName("DangerButton")
        clear_hist_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_hist_btn.clicked.connect(self._clear_chat_history)
        btn_row.addWidget(clear_hist_btn)
        btn_row.addStretch()
        pl.addLayout(btn_row)
        layout.addWidget(priv_card)

        # 4. Upcoming Module Settings Notice
        upcoming_card = QFrame()
        upcoming_card.setObjectName("Card")
        ul = QVBoxLayout(upcoming_card)
        ul.setContentsMargins(18, 14, 18, 14)
        u_hdr = QLabel("Voice, Browser, Application & Social Permissions")
        u_hdr.setObjectName("SectionTitle")
        ul.addWidget(u_hdr)
        u_txt = QLabel(
            "Browser, Desktop, File, and Blocked-Domain security controls are active in Security Center. "
            "Authorized social media connectors arrive in Phase 6."
        )
        u_txt.setWordWrap(True)
        u_txt.setObjectName("MutedText")
        ul.addWidget(u_txt)
        layout.addWidget(upcoming_card)

        layout.addStretch()
        scroll.setWidget(content)
        outer.addWidget(scroll)

        self.refresh()

    def refresh(self) -> None:
        cfg = self.ctx.config_manager.config
        status = self.ctx.secret_manager.get_openai_key_status()
        self.key_status_lbl.setText(
            f"Current Status: {status.masked_preview}  (Source: {status.source})"
        )
        g_status = self.ctx.secret_manager.get_gemini_key_status()
        self.gemini_status_lbl.setText(
            f"Current Status: {g_status.masked_preview}  (Source: {g_status.source})"
        )

        self.user_name_input.setText(cfg.user_name)
        p_idx = self.provider_combo.findData(cfg.ai_provider)
        if p_idx >= 0:
            self.provider_combo.setCurrentIndex(p_idx)
        self.model_combo.setCurrentText(cfg.ai_model)
        self.gemini_model_combo.setCurrentText(cfg.gemini_model)

        lang_idx = self.lang_combo.findData(cfg.language)
        if lang_idx >= 0:
            self.lang_combo.setCurrentIndex(lang_idx)

        mode_idx = self.mode_combo.findData(cfg.personality_mode)
        if mode_idx >= 0:
            self.mode_combo.setCurrentIndex(mode_idx)

        theme_idx = self.theme_combo.findData(cfg.theme)
        if theme_idx >= 0:
            self.theme_combo.setCurrentIndex(theme_idx)

        self.memory_chk.setChecked(cfg.memory_enabled)
        self.privacy_chk.setChecked(cfg.privacy_mode)
        self.notif_chk.setChecked(cfg.notifications_enabled)

        wm_idx = self.whisper_combo.findData(cfg.whisper_model)
        if wm_idx >= 0:
            self.whisper_combo.setCurrentIndex(wm_idx)

        ven_idx = self.voice_en_combo.findData(cfg.voice_name_en)
        if ven_idx >= 0:
            self.voice_en_combo.setCurrentIndex(ven_idx)

        vte_idx = self.voice_te_combo.findData(cfg.voice_name_te)
        if vte_idx >= 0:
            self.voice_te_combo.setCurrentIndex(vte_idx)

        self.voice_speed_slider.setValue(int(round(cfg.voice_speed * 100)))
        self.voice_speed_lbl.setText(f"{cfg.voice_speed:.2f}x")

        wmode_idx = self.wake_mode_combo.findData(cfg.wake_word_mode)
        if wmode_idx >= 0:
            self.wake_mode_combo.setCurrentIndex(wmode_idx)

        wmod_idx = self.wake_model_combo.findData(cfg.wake_word_model)
        if wmod_idx >= 0:
            self.wake_model_combo.setCurrentIndex(wmod_idx)

        self.auto_tts_chk.setChecked(cfg.auto_tts_reply)
        self.continuous_voice_chk.setChecked(cfg.continuous_voice_mode)
        self.wake_enabled_chk.setChecked(cfg.wake_word_enabled)

    def _save_api_key(self) -> None:
        raw = self.api_key_input.text().strip()
        if not raw:
            QMessageBox.warning(self, "Empty Key", "Please paste a valid OpenAI API key first.")
            return
        try:
            self.ctx.secret_manager.set_openai_api_key(raw)
        except Exception as exc:
            QMessageBox.critical(self, "Storage Error", f"Could not store key securely: {exc}")
            return

        self.api_key_input.clear()
        self.ctx.db.log_activity(
            "Security", "Saved OpenAI API key", "completed", "Stored in Windows Credential Manager"
        )
        self.test_result_lbl.setText("API key saved securely in Windows Credential Manager.")
        self.refresh()
        self.settings_changed.emit()

    def _clear_api_key(self) -> None:
        removed = self.ctx.secret_manager.delete_openai_api_key()
        if removed:
            self.ctx.db.log_activity(
                "Security", "Removed saved OpenAI API key", "completed", "Windows Credential Manager"
            )
            self.test_result_lbl.setText("Saved API key removed from Windows Credential Manager.")
        else:
            self.test_result_lbl.setText("No key was stored in Windows Credential Manager.")
        self.refresh()
        self.settings_changed.emit()

    def _save_gemini_key(self) -> None:
        raw = self.gemini_key_input.text().strip()
        if not raw:
            QMessageBox.warning(self, "Empty Key", "Please paste a valid Google Gemini API key first.")
            return
        try:
            self.ctx.secret_manager.set_gemini_api_key(raw)
        except Exception as exc:
            QMessageBox.critical(self, "Storage Error", f"Could not store Gemini key securely: {exc}")
            return
        self.gemini_key_input.clear()
        self.ctx.config_manager.update(ai_provider="gemini")
        self.ctx.db.log_activity(
            "Security", "Saved Google Gemini API key", "completed", "Stored in Windows Credential Manager"
        )
        self.test_result_lbl.setText("Gemini API key saved securely and selected as active provider.")
        self.refresh()
        self.settings_changed.emit()

    def _clear_gemini_key(self) -> None:
        removed = self.ctx.secret_manager.delete_gemini_api_key()
        if removed:
            self.ctx.db.log_activity(
                "Security", "Removed saved Gemini API key", "completed", "Windows Credential Manager"
            )
            self.test_result_lbl.setText("Saved Gemini API key removed from Windows Credential Manager.")
        else:
            self.test_result_lbl.setText("No Gemini key was stored in Windows Credential Manager.")
        self.refresh()
        self.settings_changed.emit()

    def _test_connection(self, provider: str = "openai") -> None:
        if self._test_thread is not None and self._test_thread.isRunning():
            return
        if provider == "gemini":
            model = self.gemini_model_combo.currentText().strip() or self.ctx.config_manager.config.gemini_model
            label = "Google Gemini"
        else:
            model = self.model_combo.currentText().strip() or self.ctx.config_manager.config.ai_model
            label = "OpenAI"
        self.test_btn.setEnabled(False)
        self.test_gem_btn.setEnabled(False)
        self.test_result_lbl.setText(f"Testing connection to {label} ({model})...")

        thread = QThread()
        worker = _ConnectionTestWorker(self.ctx, model, provider=provider)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._on_test_completed)
        worker.completed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._test_thread = thread
        thread.start()

    def _on_test_completed(self, ok: bool, message: str) -> None:
        self._test_thread = None
        self.test_btn.setEnabled(True)
        self.test_gem_btn.setEnabled(True)
        self.test_result_lbl.setText(message)
        self.ctx.db.log_activity(
            "AI Connection",
            "API connection test",
            "completed" if ok else "failed",
            message[:120],
        )
        self.settings_changed.emit()

    def _save_preferences(self) -> None:
        prev_theme = self.ctx.config_manager.config.theme
        new_theme = self.theme_combo.currentData() or "dark_navy"
        self.ctx.config_manager.update(
            user_name=self.user_name_input.text().strip() or "Leela",
            ai_provider=self.provider_combo.currentData() or "openai",
            ai_model=self.model_combo.currentText().strip() or "gpt-4.1-mini",
            gemini_model=self.gemini_model_combo.currentText().strip() or "gemini-2.5-flash",
            language=self.lang_combo.currentData() or "auto",
            personality_mode=self.mode_combo.currentData() or "friend",
            theme=new_theme,
            memory_enabled=self.memory_chk.isChecked(),
            privacy_mode=self.privacy_chk.isChecked(),
            notifications_enabled=self.notif_chk.isChecked(),
            whisper_model=self.whisper_combo.currentData() or "small",
            voice_name_en=self.voice_en_combo.currentData() or "en-US-AriaNeural",
            voice_name_te=self.voice_te_combo.currentData() or "te-IN-ShrutiNeural",
            voice_speed=round(self.voice_speed_slider.value() / 100.0, 2),
            wake_word_mode=self.wake_mode_combo.currentData() or "phrase",
            wake_word_model=self.wake_model_combo.currentData() or "hey_jarvis",
            auto_tts_reply=self.auto_tts_chk.isChecked(),
            continuous_voice_mode=self.continuous_voice_chk.isChecked(),
            wake_word_enabled=self.wake_enabled_chk.isChecked(),
        )
        self.ctx.db.log_activity("Settings", "Preferences updated", "completed", "")
        if new_theme != prev_theme:
            self.theme_changed.emit(new_theme)
        self.settings_changed.emit()
        QMessageBox.information(self, "Preferences Saved", "Your COSSITO AI preferences have been saved.")

    def _clear_chat_history(self) -> None:
        reply = QMessageBox.question(
            self,
            "Delete All Saved Chats",
            "Are you sure you want to permanently delete all saved conversations?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            count = self.ctx.db.clear_all_conversations()
            self.ctx.db.log_activity("Memory", "Cleared all chats", "completed", f"{count} removed")
            self.settings_changed.emit()
