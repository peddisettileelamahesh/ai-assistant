"""Animated futuristic Cossito AI avatar widget."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget


class CossitoAvatar(QWidget):
    """Smoothly animated assistant orb with state-driven glow and orbit ring."""

    STATE_COLORS = {
        "idle": (QColor("#4F7CFF"), QColor("#7C5CFF")),
        "thinking": (QColor("#38BDF8"), QColor("#818CF8")),
        "responding": (QColor("#10B981"), QColor("#4F7CFF")),
        "error": (QColor("#EF4444"), QColor("#F59E0B")),
    }

    def __init__(self, size: int = 86, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = size
        self._phase = 0.0
        self._state = "idle"
        self.setFixedSize(size, size)

        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._advance)
        self._timer.start()

    def set_state(self, state: str) -> None:
        if state in self.STATE_COLORS:
            self._state = state
            self.update()

    def _advance(self) -> None:
        step = 0.06 if self._state == "idle" else 0.14
        self._phase = (self._phase + step) % (2.0 * math.pi)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        c1, c2 = self.STATE_COLORS.get(self._state, self.STATE_COLORS["idle"])

        pulse = 0.5 + 0.5 * math.sin(self._phase)
        outer_r = (min(w, h) / 2.0) - 4.0

        # Soft outer aura
        glow = QRadialGradient(QPointF(cx, cy), outer_r)
        aura_color = QColor(c1)
        aura_color.setAlpha(int(45 + 45 * pulse))
        glow.setColorAt(0.35, aura_color)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(glow)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx, cy), outer_r, outer_r)

        # Rotating subtle orbital arc
        ring_r = outer_r * (0.74 + 0.03 * pulse)
        pen = QPen(c1, 2.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        start_angle = int(math.degrees(self._phase) * 16)
        painter.drawArc(
            int(cx - ring_r),
            int(cy - ring_r),
            int(ring_r * 2),
            int(ring_r * 2),
            start_angle,
            230 * 16,
        )

        # Inner core sphere
        core_r = outer_r * 0.54
        core_grad = QLinearGradient(cx - core_r, cy - core_r, cx + core_r, cy + core_r)
        core_grad.setColorAt(0.0, c1)
        core_grad.setColorAt(1.0, c2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(core_grad)
        painter.drawEllipse(QPointF(cx, cy), core_r, core_r)

        # Crisp center highlight
        hl = QColor("#FFFFFF")
        hl.setAlpha(int(175 + 60 * pulse))
        painter.setBrush(hl)
        painter.drawEllipse(QPointF(cx, cy), core_r * 0.28, core_r * 0.28)
