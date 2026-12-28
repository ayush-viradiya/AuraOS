"""
gui/phone_mirror.py — Interactive Live Android Phone Mirror HUD window for Aura OS.

Shows your connected Android phone screen live inside a sleek floating glass HUD:
- Click anywhere on the mirror -> taps that exact pixel on your real phone.
- Drag on the mirror -> swipes your real phone.
- Quick bar: Back, Home, Recents, Vol-, Vol+, Power/Lock, Close.
- All ADB calls run on daemon worker threads so Qt never blocks.
"""
from __future__ import annotations

import threading
import time

from PyQt6.QtCore import QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core import android_bridge
from gui.style import hud_font
from gui.theme import C


class _MirrorScreenLabel(QLabel):
    """Displays scaled phone screenshot and forwards clicks/drags to ADB."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(270, 560)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._phone_w = 1080
        self._phone_h = 2400
        self._draw_rect = QRect()
        self._pix: QPixmap | None = None
        self._press_pos: QPoint | None = None

    def set_frame(self, pix: QPixmap, phone_w: int, phone_h: int) -> None:
        self._pix = pix
        self._phone_w = max(1, phone_w)
        self._phone_h = max(1, phone_h)
        self.update()

    def _to_phone_xy(self, pos: QPoint) -> tuple[int, int] | None:
        r = self._draw_rect
        if r.width() <= 0 or r.height() <= 0:
            return None
        if not r.contains(pos):
            return None
        rx = (pos.x() - r.x()) / float(r.width())
        ry = (pos.y() - r.y()) / float(r.height())
        px = int(round(max(0.0, min(1.0, rx)) * self._phone_w))
        py = int(round(max(0.0, min(1.0, ry)) * self._phone_h))
        return px, py

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.fillRect(self.rect(), QColor(getattr(C, "BG", "#00060a")))
        if self._pix and not self._pix.isNull():
            # Scale in physical pixels so HiDPI (125%/150%/200%) renders razor-sharp.
            dpr = float(self.devicePixelRatioF() or 1.0)
            phys_w = max(1, int(round(self.width() * dpr)))
            phys_h = max(1, int(round(self.height() * dpr)))
            scaled = self._pix.scaled(
                phys_w,
                phys_h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            scaled.setDevicePixelRatio(dpr)
            lw = int(round(scaled.width() / dpr))
            lh = int(round(scaled.height() / dpr))
            x = (self.width() - lw) // 2
            y = (self.height() - lh) // 2
            self._draw_rect = QRect(x, y, lw, lh)
            p.drawPixmap(x, y, scaled)
        else:
            p.setPen(QColor(getattr(C, "TEXT_DIM", "#3a8a9a")))
            p.setFont(hud_font(9))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Connecting to Android phone…")
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._press_pos is None:
            return
        start = self._press_pos
        end = event.position().toPoint()
        self._press_pos = None
        p1 = self._to_phone_xy(start)
        p2 = self._to_phone_xy(end)
        if not p1 or not p2:
            return
        dist = ((p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2) ** 0.5
        if dist < 45:
            threading.Thread(target=android_bridge.tap, args=(p1[0], p1[1]), daemon=True).start()
        else:
            threading.Thread(target=android_bridge.swipe, args=(p1[0], p1[1], p2[0], p2[1], 280), daemon=True).start()


class PhoneMirrorWindow(QWidget):
    """Floating draggable interactive Android screen mirror inside Aura OS."""

    _frame_sig = pyqtSignal(bytes, int, int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Aura Phone Mirror")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.resize(390, 820)

        pri = getattr(C, "PRI", "#00d4ff")
        panel = getattr(C, "PANEL", "#010d14")
        border = getattr(C, "BORDER_B", "#1a5c7a")
        txt = getattr(C, "TEXT", "#8ffcff")
        red = getattr(C, "RED", "#ff3355")

        self.setStyleSheet(
            f"PhoneMirrorWindow {{ background: {panel}; border: 1.5px solid {pri}; border-radius: 10px; }}"
            f"QPushButton {{ background: {panel}; color: {txt}; border: 1px solid {border}; border-radius: 5px; padding: 4px 7px; font-weight: bold; }}"
            f"QPushButton:hover {{ border-color: {pri}; }}"
        )

        self._drag_offset: QPoint | None = None
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # Title bar
        hdr = QHBoxLayout()
        self._title = QLabel("PHONE MIRROR")
        self._title.setFont(hud_font(9))
        self._title.setStyleSheet(f"color: {pri}; font-weight: bold;")
        hdr.addWidget(self._title, 1)

        btn_close = QPushButton("✕")
        btn_close.setFixedWidth(28)
        btn_close.setStyleSheet(f"color: {red}; border: 1px solid {border}; border-radius: 5px;")
        btn_close.clicked.connect(self.stop_and_hide)
        hdr.addWidget(btn_close)
        root.addLayout(hdr)

        # Live screen canvas
        self._screen = _MirrorScreenLabel(self)
        root.addWidget(self._screen, 1)

        # Control bar
        bar = QHBoxLayout()
        bar.setSpacing(4)
        for label, key in (("◀", "back"), ("●", "home"), ("▢", "recents"), ("-", "volume_down"), ("+", "volume_up"), ("⏻", "power")):
            b = QPushButton(label)
            b.setToolTip(key)
            b.clicked.connect(lambda _=False, k=key: threading.Thread(target=android_bridge.press_key, args=(k,), daemon=True).start())
            bar.addWidget(b)
        root.addLayout(bar)

        self._frame_sig.connect(self._on_frame)

    def _on_frame(self, png_bytes: bytes, pw: int, ph: int, status_text: str) -> None:
        self._title.setText(status_text)
        if png_bytes:
            img = QImage.fromData(png_bytes, "PNG")
            if not img.isNull():
                self._screen.set_frame(QPixmap.fromImage(img), pw, ph)

    def _poll_loop(self) -> None:
        pw, ph = 1080, 2400
        try:
            pw, ph = android_bridge.screen_size()
        except Exception:
            pass
        while not self._stop.is_set():
            try:
                data = android_bridge.screenshot_bytes()
                self._frame_sig.emit(data, pw, ph, "PHONE MIRROR • LIVE")
            except Exception as e:
                self._frame_sig.emit(b"", pw, ph, f"PHONE MIRROR • {type(e).__name__}")
                time.sleep(1.0)
            time.sleep(0.32)

    def start_and_show(self) -> None:
        self._stop.clear()
        self.show()
        self.raise_()
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._poll_loop, daemon=True, name="aura-phone-mirror")
            self._worker.start()

    def stop_and_hide(self) -> None:
        self._stop.set()
        self.hide()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 36:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        self._drag_offset = None
