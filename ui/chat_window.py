"""AI Conversation panel with streaming Responses API, history, mode/language selectors, and Stop Generation."""

from __future__ import annotations

import threading
from typing import Callable

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QGuiApplication, QKeyEvent, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.startup import AppContext
from core.ai_engine import ChatTurn
from core.orchestrator import OrchestratedReply
from core.personality import PERSONALITY_MODES
from core.task_planner import PlanStep
from language.language_manager import LANGUAGE_LABELS
from ui.components.avatar import CossitoAvatar


class _StreamWorker(QObject):
    """Runs orchestrator turn on a worker thread with cooperative cancellation and approval bridge."""

    delta_received = Signal(str)
    approval_requested = Signal(object)  # PlanStep
    finished = Signal(object)  # OrchestratedReply

    def __init__(
        self,
        ctx: AppContext,
        user_text: str,
        conversation_id: int | None,
        private_session: bool,
        session_history: list[ChatTurn],
    ) -> None:
        super().__init__()
        self.ctx = ctx
        self.user_text = user_text
        self.conversation_id = conversation_id
        self.private_session = private_session
        self.session_history = session_history
        self._cancel_event = threading.Event()
        self._approval_event = threading.Event()
        self._approval_result = False

    def cancel(self) -> None:
        self._cancel_event.set()
        self._approval_result = False
        self._approval_event.set()

    def set_approval(self, approved: bool) -> None:
        self._approval_result = approved
        self._approval_event.set()

    def _ask_approval(self, step: PlanStep) -> bool:
        self._approval_event.clear()
        self._approval_result = False
        self.approval_requested.emit(step)
        self._approval_event.wait()
        return self._approval_result

    def run(self) -> None:
        reply = self.ctx.orchestrator.handle_user_message(
            self.user_text,
            conversation_id=self.conversation_id,
            private_session=self.private_session,
            session_history=self.session_history,
            on_delta=lambda d: self.delta_received.emit(d),
            should_cancel=lambda: self._cancel_event.is_set(),
            approval_callback=self._ask_approval,
        )
        self.finished.emit(reply)


class _SpeakWorker(QObject):
    """Synthesizes and plays a single chat message off the UI thread."""

    finished = Signal(bool, str)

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
        self.finished.emit(res.ok, res.error_message)


class _ChatInputBox(QPlainTextEdit):
    """Multiline input supporting Enter to send and Shift+Enter for newline."""

    send_triggered = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                self.send_triggered.emit()
                return
        super().keyPressEvent(event)


class MessageBubble(QFrame):
    """Polished message card with role header, selectable text, Speak, and Copy buttons."""

    speak_requested = Signal(str)

    def __init__(
        self,
        role: str,
        content: str,
        meta: str = "",
        is_error: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.role = role
        if is_error:
            self.setObjectName("ErrorBubble")
        elif role == "user":
            self.setObjectName("UserBubble")
        else:
            self.setObjectName("AssistantBubble")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 11, 14, 11)
        layout.setSpacing(6)

        hdr = QHBoxLayout()
        sender = "You" if role == "user" else "COSSITO AI"
        sender_lbl = QLabel(sender)
        sender_lbl.setStyleSheet("font-weight: 700; font-size: 12px;")
        hdr.addWidget(sender_lbl)

        self.meta_lbl = QLabel(meta)
        self.meta_lbl.setObjectName("MutedText")
        hdr.addWidget(self.meta_lbl)
        hdr.addStretch()

        if role == "assistant" and not is_error:
            self.speak_btn = QPushButton("Speak")
            self.speak_btn.setObjectName("PillButton")
            self.speak_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.speak_btn.clicked.connect(lambda: self.speak_requested.emit(self.body_lbl.text()))
            hdr.addWidget(self.speak_btn)
        else:
            self.speak_btn = None

        self.copy_btn = QPushButton("Copy")
        self.copy_btn.setObjectName("PillButton")
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.clicked.connect(self._copy_text)
        hdr.addWidget(self.copy_btn)
        layout.addLayout(hdr)

        self.body_lbl = QLabel(content)
        self.body_lbl.setWordWrap(True)
        self.body_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.body_lbl.setStyleSheet("font-size: 13.5px; line-height: 1.48;")
        layout.addWidget(self.body_lbl)

    def append_text(self, delta: str) -> None:
        self.body_lbl.setText(self.body_lbl.text() + delta)

    def set_text_and_meta(self, content: str, meta: str = "", is_error: bool = False) -> None:
        self.body_lbl.setText(content)
        if meta:
            self.meta_lbl.setText(meta)
        if is_error:
            self.setObjectName("ErrorBubble")
            self.style().unpolish(self)
            self.style().polish(self)

    def _copy_text(self) -> None:
        QGuiApplication.clipboard().setText(self.body_lbl.text())
        self.copy_btn.setText("Copied")


class ChatView(QWidget):
    """Full AI conversation workspace."""

    open_settings_requested = Signal()
    open_voice_requested = Signal()
    activity_updated = Signal()

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._current_conv_id: int | None = None
        self._private_history: list[ChatTurn] = []
        self._active_thread: QThread | None = None
        self._active_worker: _StreamWorker | None = None
        self._speak_thread: QThread | None = None
        self._streaming_bubble: MessageBubble | None = None
        self._mode_buttons: dict[str, QPushButton] = {}

        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)

        # Left Conversation List Panel
        hist_panel = QFrame()
        hist_panel.setObjectName("SurfacePanel")
        hist_panel.setFixedWidth(235)
        hl = QVBoxLayout(hist_panel)
        hl.setContentsMargins(12, 12, 12, 12)
        hl.setSpacing(10)

        new_btn = QPushButton("+ New Chat")
        new_btn.setObjectName("PrimaryButton")
        new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_btn.clicked.connect(self.start_new_chat)
        hl.addWidget(new_btn)

        self.private_chk = QCheckBox("Private Session (No Save)")
        self.private_chk.toggled.connect(self._on_private_toggled)
        hl.addWidget(self.private_chk)

        hist_lbl = QLabel("Conversations")
        hist_lbl.setObjectName("MutedText")
        hl.addWidget(hist_lbl)

        self.conv_list = QListWidget()
        self.conv_list.itemClicked.connect(self._on_conversation_clicked)
        hl.addWidget(self.conv_list, 1)

        del_btn = QPushButton("Delete Selected")
        del_btn.setObjectName("DangerButton")
        del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_btn.clicked.connect(self._delete_selected_conversation)
        hl.addWidget(del_btn)

        root.addWidget(hist_panel)

        # Right Conversation Main Area
        main_col = QVBoxLayout()
        main_col.setSpacing(12)

        # Top control bar: Mode pills + Language + Avatar status
        ctrl_card = QFrame()
        ctrl_card.setObjectName("Card")
        cl = QHBoxLayout(ctrl_card)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(8)

        self.chat_avatar = CossitoAvatar(size=36)
        cl.addWidget(self.chat_avatar)

        mode_lbl = QLabel("Mode:")
        mode_lbl.setObjectName("MutedText")
        cl.addWidget(mode_lbl)

        for key, mode in PERSONALITY_MODES.items():
            btn = QPushButton(mode.label)
            btn.setObjectName("PillButton")
            btn.setToolTip(mode.description)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, k=key: self._set_mode(k))
            cl.addWidget(btn)
            self._mode_buttons[key] = btn

        cl.addStretch()

        lang_lbl = QLabel("Language:")
        lang_lbl.setObjectName("MutedText")
        cl.addWidget(lang_lbl)

        self.lang_combo = QComboBox()
        for code, label in LANGUAGE_LABELS.items():
            self.lang_combo.addItem(label, code)
        self.lang_combo.currentIndexChanged.connect(self._on_language_changed)
        cl.addWidget(self.lang_combo)
        main_col.addWidget(ctrl_card)

        # Scrollable messages area
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.msg_container = QWidget()
        self.msg_layout = QVBoxLayout(self.msg_container)
        self.msg_layout.setContentsMargins(4, 4, 8, 4)
        self.msg_layout.setSpacing(10)
        self.msg_layout.addStretch()
        self.scroll.setWidget(self.msg_container)
        main_col.addWidget(self.scroll, 1)

        # Typing / Status bar
        status_row = QHBoxLayout()
        self.typing_lbl = QLabel("")
        self.typing_lbl.setObjectName("MutedText")
        status_row.addWidget(self.typing_lbl)
        status_row.addStretch()

        self.stop_btn = QPushButton("Stop Generation")
        self.stop_btn.setObjectName("DangerButton")
        self.stop_btn.setVisible(False)
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.clicked.connect(self.stop_generation)
        status_row.addWidget(self.stop_btn)
        main_col.addLayout(status_row)

        # Quick command buttons
        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)
        quick_lbl = QLabel("Quick:")
        quick_lbl.setObjectName("MutedText")
        quick_row.addWidget(quick_lbl)

        self._quick_buttons: dict[str, QPushButton] = {}
        for label, cmd, tip, instant in (
            ("Explain", "/explain ", "Teach a topic simply with an example", False),
            ("Assignment", "/assignment ", "Complete a coding assignment step by step", False),
            ("Quiz", "/quiz ", "Get 5 practice questions on a topic", False),
            ("Plan", "/plan ", "Build a realistic study or learning plan", False),
            ("Message", "/msg ", "Draft a short, casual message to a friend", False),
            ("Verify", "/verify", "Re-check the last answer thoroughly", True),
            ("Short", "/short", "Get a shorter, direct reply", True),
        ):
            qbtn = QPushButton(label)
            qbtn.setObjectName("PillButton")
            qbtn.setToolTip(tip)
            qbtn.setCursor(Qt.CursorShape.PointingHandCursor)
            qbtn.clicked.connect(
                lambda _c=False, c=cmd, send_now=instant: self._apply_quick_command(c, send_now)
            )
            quick_row.addWidget(qbtn)
            self._quick_buttons[label.lower()] = qbtn
        quick_row.addStretch()
        main_col.addLayout(quick_row)

        # Input composer
        composer = QFrame()
        composer.setObjectName("Card")
        comp_l = QHBoxLayout(composer)
        comp_l.setContentsMargins(12, 10, 12, 10)
        comp_l.setSpacing(10)

        self.input_box = _ChatInputBox()
        self.input_box.setFixedHeight(68)
        self.input_box.setPlaceholderText(
            "Type your message or command in English or తెలుగు... (Enter to send, Shift+Enter for new line)"
        )
        self.input_box.send_triggered.connect(self.send_current_input)
        comp_l.addWidget(self.input_box, 1)

        self.voice_shortcut_btn = QPushButton("Voice")
        self.voice_shortcut_btn.setFixedHeight(44)
        self.voice_shortcut_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.voice_shortcut_btn.setToolTip("Open Voice Assistant")
        self.voice_shortcut_btn.clicked.connect(self.open_voice_requested.emit)
        comp_l.addWidget(self.voice_shortcut_btn)

        self.send_btn = QPushButton("Send")
        self.send_btn.setObjectName("PrimaryButton")
        self.send_btn.setFixedHeight(44)
        self.send_btn.setMinimumWidth(92)
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.clicked.connect(self.send_current_input)
        comp_l.addWidget(self.send_btn)

        main_col.addWidget(composer)
        root.addLayout(main_col, 1)

        self.sync_config_controls()
        self.refresh_conversation_list()
        self._show_welcome_placeholder()

    def sync_config_controls(self) -> None:
        cfg = self.ctx.config_manager.config
        for key, btn in self._mode_buttons.items():
            btn.setProperty("active", key == cfg.personality_mode)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        idx = self.lang_combo.findData(cfg.language)
        if idx >= 0:
            self.lang_combo.blockSignals(True)
            self.lang_combo.setCurrentIndex(idx)
            self.lang_combo.blockSignals(False)

    def _set_mode(self, mode_key: str) -> None:
        self.ctx.config_manager.update(personality_mode=mode_key)
        self.sync_config_controls()
        self.activity_updated.emit()

    def _on_language_changed(self) -> None:
        code = self.lang_combo.currentData()
        if code:
            self.ctx.config_manager.update(language=code)
            self.activity_updated.emit()

    def _on_private_toggled(self, checked: bool) -> None:
        if checked:
            self._current_conv_id = None
            self._private_history.clear()
            self._clear_message_bubbles()
            self._add_info_banner(
                "Private Session enabled: messages in this session are kept in memory only and will not be written to SQLite."
            )
        else:
            self.start_new_chat()

    def refresh_conversation_list(self) -> None:
        self.conv_list.clear()
        for conv in self.ctx.db.list_conversations(limit=50):
            item = QListWidgetItem(conv.title)
            item.setData(Qt.ItemDataRole.UserRole, conv.id)
            self.conv_list.addItem(item)
            if conv.id == self._current_conv_id:
                self.conv_list.setCurrentItem(item)

    def start_new_chat(self) -> None:
        if self._active_thread is not None:
            return
        self._current_conv_id = None
        self._private_history.clear()
        self.conv_list.clearSelection()
        self._clear_message_bubbles()
        self._show_welcome_placeholder()

    def load_conversation(self, conversation_id: int) -> None:
        if self._active_thread is not None:
            return
        self.private_chk.setChecked(False)
        conv = self.ctx.db.get_conversation(conversation_id)
        if conv is None:
            return
        self._current_conv_id = conv.id
        self._clear_message_bubbles()
        msgs = self.ctx.db.get_messages(conv.id, limit=200)
        for m in msgs:
            is_err = m.status == "failed"
            meta = f"{m.model} · {m.status}" if m.model else ""
            self._append_bubble(m.role, m.content, meta=meta, is_error=is_err)
        self.refresh_conversation_list()
        self._scroll_to_bottom()

    def _on_conversation_clicked(self, item: QListWidgetItem) -> None:
        conv_id = item.data(Qt.ItemDataRole.UserRole)
        if conv_id is not None:
            self.load_conversation(int(conv_id))

    def _delete_selected_conversation(self) -> None:
        item = self.conv_list.currentItem()
        if item is None:
            return
        conv_id = int(item.data(Qt.ItemDataRole.UserRole))
        reply = QMessageBox.question(
            self,
            "Delete Conversation",
            f"Delete conversation '{item.text()}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.ctx.db.delete_conversation(conv_id)
            if self._current_conv_id == conv_id:
                self._current_conv_id = None
                self._clear_message_bubbles()
                self._show_welcome_placeholder()
            self.refresh_conversation_list()

    def _clear_message_bubbles(self) -> None:
        while self.msg_layout.count() > 1:  # keep trailing stretch
            item = self.msg_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _apply_quick_command(self, cmd: str, send_if_empty: bool = False) -> None:
        current = self.input_box.toPlainText().strip()
        if send_if_empty and not current and self._active_thread is None:
            self.send_message(cmd)
            return
        if current.startswith(cmd.strip()):
            self.input_box.setFocus()
            return
        if send_if_empty:
            self.input_box.setPlainText(f"{cmd} {current}" if current else cmd)
        else:
            self.input_box.setPlainText(f"{cmd}{current}" if current else cmd)
        cursor = self.input_box.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.input_box.setTextCursor(cursor)
        self.input_box.setFocus()

    def _show_welcome_placeholder(self) -> None:
        self._add_info_banner(
            "Start a chat with Cossito in English or తెలుగు — pick a mode above "
            "or tap a quick button below (Explain, Assignment, Quiz, Plan, Message, Verify, Short)."
        )

    def _add_info_banner(self, text: str) -> None:
        banner = QLabel(text)
        banner.setObjectName("MutedText")
        banner.setWordWrap(True)
        banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        banner.setStyleSheet("padding: 14px;")
        self.msg_layout.insertWidget(self.msg_layout.count() - 1, banner)

    def _append_bubble(
        self, role: str, content: str, meta: str = "", is_error: bool = False
    ) -> MessageBubble:
        bubble = MessageBubble(role, content, meta=meta, is_error=is_error)
        bubble.speak_requested.connect(self._speak_message)
        self.msg_layout.insertWidget(self.msg_layout.count() - 1, bubble)
        return bubble

    def _speak_message(self, text: str) -> None:
        if not text.strip():
            return
        if self.ctx.voice_manager.synthesizer.is_speaking:
            self.ctx.voice_manager.stop_speaking()
            self.typing_lbl.setText("")
            return
        if self._speak_thread is not None and self._speak_thread.isRunning():
            return
        self.typing_lbl.setText("Speaking response (click Speak again to stop)...")
        thread = QThread()
        worker = _SpeakWorker(self.ctx, text)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_speak_finished)
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._speak_thread = thread
        thread.start()

    def _on_speak_finished(self, ok: bool, err: str) -> None:
        self._speak_thread = None
        if ok:
            self.typing_lbl.setText("")
        else:
            self.typing_lbl.setText(err)

    def _scroll_to_bottom(self) -> None:
        sb = self.scroll.verticalScrollBar()
        sb.setValue(sb.maximum())

    def send_current_input(self) -> None:
        text = self.input_box.toPlainText().strip()
        if not text:
            return
        self.input_box.clear()
        self.send_message(text)

    def send_message(self, text: str) -> None:
        if self._active_thread is not None:
            return
        cleaned = text.strip()
        if not cleaned:
            return

        # Remove welcome/info placeholder labels if this is the first turn
        if self._current_conv_id is None and not self._private_history:
            self._clear_message_bubbles()

        self._append_bubble("user", cleaned)
        self._streaming_bubble = self._append_bubble(
            "assistant",
            "",
            meta=f"{self.ctx.config_manager.config.ai_model} · thinking...",
        )
        self._scroll_to_bottom()

        self.send_btn.setEnabled(False)
        self.stop_btn.setVisible(True)
        self.typing_lbl.setText("Cossito is thinking...")
        self.chat_avatar.set_state("thinking")

        is_private = self.private_chk.isChecked()
        history_copy = list(self._private_history)

        thread = QThread()
        worker = _StreamWorker(
            ctx=self.ctx,
            user_text=cleaned,
            conversation_id=self._current_conv_id,
            private_session=is_private,
            session_history=history_copy,
        )
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.delta_received.connect(self._on_delta)
        worker.approval_requested.connect(self._on_approval_requested)
        worker.finished.connect(
            lambda reply, txt=cleaned, priv=is_private: self._on_finished(reply, txt, priv)
        )
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)

        self._active_thread = thread
        self._active_worker = worker
        thread.start()

    def _on_approval_requested(self, step: PlanStep) -> None:
        ans = QMessageBox.question(
            self,
            "COSSITO AI — Action Approval Required",
            f"Allow Cossito to perform this Level {int(step.risk_level)} action?\n\n"
            f"Action: {step.description}\n"
            f"Tool: {step.tool}.{step.action}\n"
            f"Details: {step.args}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if self._active_worker is not None:
            self._active_worker.set_approval(ans == QMessageBox.StandardButton.Yes)

    def _on_delta(self, delta: str) -> None:
        self.chat_avatar.set_state("responding")
        self.typing_lbl.setText("Cossito is responding...")
        if self._streaming_bubble is not None:
            self._streaming_bubble.append_text(delta)
            self._scroll_to_bottom()

    def _on_finished(self, reply: OrchestratedReply, user_text: str, was_private: bool) -> None:
        self._active_thread = None
        self._active_worker = None
        self.send_btn.setEnabled(True)
        self.stop_btn.setVisible(False)
        self.typing_lbl.setText("")

        res = reply.ai_result
        if reply.persisted and reply.conversation_id is not None:
            self._current_conv_id = reply.conversation_id
            self.refresh_conversation_list()
        elif was_private and res.ok and res.text:
            self._private_history.append(ChatTurn(role="user", content=user_text))
            self._private_history.append(ChatTurn(role="assistant", content=res.text))

        if self._streaming_bubble is not None:
            if res.ok:
                status_tag = "stopped" if res.cancelled else "verified"
                final_txt = res.text or "(Stopped before output arrived)"
                self._streaming_bubble.set_text_and_meta(
                    final_txt,
                    meta=f"{res.model} · {status_tag}",
                    is_error=False,
                )
                self.chat_avatar.set_state("idle")
            else:
                self._streaming_bubble.set_text_and_meta(
                    res.error_message,
                    meta=f"Error · {res.error_code}",
                    is_error=True,
                )
                self.chat_avatar.set_state("error")
                if res.error_code == "missing_api_key":
                    self._add_missing_key_action()
        self._streaming_bubble = None
        self._scroll_to_bottom()
        self.activity_updated.emit()

    def _add_missing_key_action(self) -> None:
        btn = QPushButton("Open Settings to Configure OpenAI API Key")
        btn.setObjectName("PrimaryButton")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(self.open_settings_requested.emit)
        self.msg_layout.insertWidget(self.msg_layout.count() - 1, btn)

    def stop_generation(self) -> None:
        if self._active_worker is not None:
            self._active_worker.cancel()
            self.typing_lbl.setText("Stopping generation...")

    def shutdown_worker(self) -> None:
        """Gracefully stop any active streaming or TTS worker before window close."""
        self.ctx.voice_manager.stop_speaking()
        if self._active_worker is not None:
            self._active_worker.cancel()
        if self._active_thread is not None and self._active_thread.isRunning():
            self._active_thread.quit()
            self._active_thread.wait(2500)
        if self._speak_thread is not None and self._speak_thread.isRunning():
            self._speak_thread.quit()
            self._speak_thread.wait(1500)
