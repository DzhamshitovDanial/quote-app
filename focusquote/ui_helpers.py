"""Shared frameless card window base class and PyQt6 drawing helpers."""

from __future__ import annotations

import math

from PyQt6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF, Qt
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QGuiApplication,
    QIcon,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import QGraphicsDropShadowEffect, QWidget

from focusquote import paths

SHADOW_MARGIN = 28
CARD_WIDTH = 480


def apply_card_shadow(widget: QWidget) -> None:
    """Attach a standard soft drop shadow to a frameless card frame."""
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(36)
    shadow.setOffset(0, 12)
    shadow.setColor(QColor(0, 0, 0, 150))
    widget.setGraphicsEffect(shadow)


def build_gear_icon(color: str = "#FAFAFA", size: int = 36) -> QIcon:
    """Render a crisp monochrome gear icon to avoid Windows color emoji fallback."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    cx = size / 2.0
    cy = size / 2.0
    ring_r = size * 0.25
    tooth_len = size * 0.11

    pen = QPen(QColor(color), max(2.2, size * 0.085), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QRectF(cx - ring_r, cy - ring_r, ring_r * 2, ring_r * 2))

    for i in range(8):
        angle = math.radians(i * 45.0)
        x1 = cx + math.cos(angle) * (ring_r + size * 0.03)
        y1 = cy + math.sin(angle) * (ring_r + size * 0.03)
        x2 = cx + math.cos(angle) * (ring_r + tooth_len)
        y2 = cy + math.sin(angle) * (ring_r + tooth_len)
        painter.drawLine(QPoint(round(x1), round(y1)), QPoint(round(x2), round(y2)))

    painter.end()
    return QIcon(pixmap)


def load_rounded_sticker(max_width: int = 424, max_height: int = 120, radius: int = 10) -> QPixmap | None:
    """Load optional assets/sticker.png or sticker.jpg with rounded corners."""
    search_dirs = [paths.ASSETS_DIR]
    if paths.RESOURCE_ASSETS_DIR != paths.ASSETS_DIR:
        search_dirs.append(paths.RESOURCE_ASSETS_DIR)

    for directory in search_dirs:
        for filename in ("sticker.png", "sticker.jpg"):
            path = directory / filename
            if not path.is_file():
                continue
            pixmap = QPixmap(str(path))
            if pixmap.isNull():
                continue

            scaled = pixmap.scaled(
                max_width,
                max_height,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            rounded = QPixmap(scaled.size())
            rounded.fill(Qt.GlobalColor.transparent)

            painter = QPainter(rounded)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            clip_path = QPainterPath()
            clip_path.addRoundedRect(
                0.0, 0.0, float(scaled.width()), float(scaled.height()), float(radius), float(radius)
            )
            painter.setClipPath(clip_path)
            painter.drawPixmap(0, 0, scaled)
            painter.end()
            return rounded
    return None


class FramelessCardWindow(QWidget):
    """Base widget for frameless draggable dark cards centered on the active monitor."""

    SHADOW_MARGIN = SHADOW_MARGIN
    CARD_WIDTH = CARD_WIDTH

    def __init__(self) -> None:
        super().__init__()
        self._drag_offset: QPoint | None = None
        self._fade_in_anim: QPropertyAnimation | None = None

    def center_on_active_monitor(self) -> None:
        """Adjust window size to content and center on the monitor under the cursor."""
        self.adjustSize()
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.x() + (geometry.width() - self.width()) // 2
        y = geometry.y() + (geometry.height() - self.height()) // 2
        self.move(x, y)

    def show_with_fade(self) -> None:
        """Display the window with a smooth ~200ms fade-in animation."""
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()

        self._fade_in_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_in_anim.setDuration(200)
        self._fade_in_anim.setStartValue(0.0)
        self._fade_in_anim.setEndValue(1.0)
        self._fade_in_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_in_anim.start()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)
