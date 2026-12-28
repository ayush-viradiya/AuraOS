"""
gui/aura_cursor.py — Click-through, always-on-top glowing Aura Pointer overlay.

Draws Aura OS's own autonomous pointer across the virtual desktop with:
- WDA_EXCLUDEFROMCAPTURE on Windows 10/11 so Aura's vision captures never see
  its own cursor or trail.
- Smooth fading motion trail as the pointer glides along human-like paths.
- Expanding ripple rings on left, right, and double clicks.
- Compact floating action pill next to the pointer showing what Aura is doing.
"""
from __future__ import annotations

import math
import os
import sys
import time

from core.qt.QtCore import QPointF, QRectF, Qt, QTimer
from core.qt.QtGui import (
    QBrush,
    QColor,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from core.qt.QtWidgets import QWidget

from gui.style import hud_font
from gui.theme import C


def _exclude_from_capture(hwnd: int) -> None:
    """Keep this overlay invisible to screenshots on Windows 10 2004+ / 11."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        import ctypes

        wda_exclude = 0x00000011
        ctypes.WinDLL("user32", use_last_error=True).SetWindowDisplayAffinity(
            ctypes.c_void_p(hwnd), ctypes.c_uint(wda_exclude)
        )
    except Exception:
        pass


class AuraCursorOverlay(QWidget):
    """Full-virtual-desktop transparent click-through overlay for Aura's pointer."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._active = False
        self._capture_excluded = False
        self._pos = QPointF(-200.0, -200.0)
        self._label = ""
        self._mode = "move"
        self._trail: list[tuple[float, float, float]] = []     # (lx, ly, timestamp)
        self._ripples: list[tuple[float, float, float, str]] = []  # (lx, ly, timestamp, kind)
        self._last_event_at = 0.0

        self._tmr = QTimer(self)
        self._tmr.setInterval(16)  # ~60 fps for silky pointer glides
        self._tmr.timeout.connect(self._tick)

    def _qt_scale(self) -> float:
        try:
            s = float(os.environ.get("QT_SCALE_FACTOR") or 1.0)
            return s if s > 0.1 else 1.0
        except Exception:
            return 1.0

    def _physical_to_local(self, rx: float, ry: float, phys: bool = True) -> QPointF:
        if not phys:
            scale = 1.0 / self._qt_scale()
            return QPointF(rx * scale - self.x(), ry * scale - self.y())
        primary = QGuiApplication.primaryScreen()
        dpr = float(primary.devicePixelRatio()) if primary else 1.0
        if dpr <= 0:
            dpr = 1.0
        scale = 1.0 / dpr
        for scr in QGuiApplication.screens():
            sdpr = float(scr.devicePixelRatio() or 1.0)
            sg = scr.geometry()
            px0, py0 = sg.x() * sdpr, sg.y() * sdpr
            px1, py1 = (sg.x() + sg.width()) * sdpr, (sg.y() + sg.height()) * sdpr
            if px0 <= rx < px1 and py0 <= ry < py1:
                scale = 1.0 / sdpr
                break
        return QPointF(rx * scale - self.x(), ry * scale - self.y())

    def _ensure_geometry(self) -> None:
        screens = QGuiApplication.screens()
        if not screens:
            return
        geo = screens[0].geometry()
        for scr in screens[1:]:
            geo = geo.united(scr.geometry())
        if self.geometry() != geo:
            self.setGeometry(geo)
        if not self.isVisible():
            self.show()
            self.raise_()
        if not self._capture_excluded:
            try:
                _exclude_from_capture(int(self.winId()))
                self._capture_excluded = True
            except Exception:
                pass

    def handle_command(self, cmd: dict) -> None:
        """Process a thread-dispatched pointer command on the Qt main thread."""
        if not isinstance(cmd, dict):
            return
        op = str(cmd.get("op") or "move").strip().lower()
        now = time.monotonic()

        if op == "hide":
            self._active = False
            self._label = ""
            self._trail.clear()
            self._ripples.clear()
            self._tmr.stop()
            self.hide()
            return

        self._ensure_geometry()
        self._active = True
        self._last_event_at = now
        phys = bool(cmd.get("physical", True))

        if "label" in cmd and cmd.get("label") is not None:
            self._label = str(cmd.get("label") or "")[:64]

        if "x" in cmd and "y" in cmd:
            pt = self._physical_to_local(float(cmd["x"]), float(cmd["y"]), phys=phys)
            self._pos = pt
            self._trail.append((pt.x(), pt.y(), now))
            if len(self._trail) > 28:
                self._trail = self._trail[-28:]

        if op == "click":
            btn = str(cmd.get("button") or "left").strip().lower()
            self._mode = "click"
            self._ripples.append((self._pos.x(), self._pos.y(), now, btn))
            if btn == "double":
                self._ripples.append((self._pos.x(), self._pos.y(), now + 0.11, "left"))
        elif op in ("type", "typing"):
            self._mode = "type"
        elif op == "label":
            pass
        else:
            self._mode = "move"

        if not self._tmr.isActive():
            self._tmr.start()
        self.update()

    def _tick(self) -> None:
        now = time.monotonic()
        self._trail = [(x, y, t) for (x, y, t) in self._trail if (now - t) < 0.45]
        self._ripples = [(x, y, t, k) for (x, y, t, k) in self._ripples if (now - t) < 0.65]
        # Auto-fade gracefully if idle for a long time without explicit hide.
        if self._active and (now - self._last_event_at) > 12.0 and not self._ripples:
            self._active = False
            self._label = ""
            self._tmr.stop()
            self.hide()
            return
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self._active:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        now = time.monotonic()

        accent = QColor(getattr(C, "PRI", "#00d4ff"))
        accent_hi = QColor(getattr(C, "WHITE", "#d8f8ff"))
        warn = QColor(getattr(C, "AMB", "#ffb547"))
        bg_pill = QColor(getattr(C, "PANEL", "#010d14"))
        bg_pill.setAlpha(225)
        txt_col = QColor(getattr(C, "TEXT", "#8ffcff"))

        # 1. Smooth fading trail behind the pointer.
        if len(self._trail) >= 2:
            for i in range(1, len(self._trail)):
                x0, y0, _ = self._trail[i - 1]
                x1, y1, t1 = self._trail[i]
                age = now - t1
                life = max(0.0, 1.0 - age / 0.45)
                if life <= 0.02:
                    continue
                c = QColor(accent)
                c.setAlpha(int(145 * life * (i / len(self._trail))))
                pen = QPen(c, max(1.0, 4.0 * life), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.drawLine(QPointF(x0, y0), QPointF(x1, y1))

        # 2. Expanding click ripples.
        for rx, ry, rt, kind in self._ripples:
            dt = now - rt
            if dt < 0:
                continue
            p = min(1.0, dt / 0.55)
            radius = 6.0 + 38.0 * (1.0 - (1.0 - p) ** 3)
            rc = QColor(warn if kind == "right" else accent)
            rc.setAlpha(int(220 * (1.0 - p)))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(rc, max(1.2, 3.2 * (1.0 - p))))
            painter.drawEllipse(QPointF(rx, ry), radius, radius)

        px, py = self._pos.x(), self._pos.y()

        # 3. Soft pulsing halo at pointer tip.
        pulse = 0.5 + 0.5 * math.sin(now * 7.5)
        halo_r = 9.0 + 4.0 * pulse
        halo = QColor(accent)
        halo.setAlpha(int(55 + 40 * pulse))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo))
        painter.drawEllipse(QPointF(px, py), halo_r, halo_r)

        # 4. Crisp Aura pointer polygon (glow stroke + white/cyan core).
        tip_shape = QPolygonF(
            [
                QPointF(px, py),
                QPointF(px, py + 24.0),
                QPointF(px + 6.5, py + 18.0),
                QPointF(px + 12.0, py + 27.5),
                QPointF(px + 16.0, py + 25.5),
                QPointF(px + 10.5, py + 16.0),
                QPointF(px + 18.5, py + 15.0),
            ]
        )
        glow_pen = QPen(accent, 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setBrush(QBrush(QColor("#07131E")))
        painter.setPen(glow_pen)
        painter.drawPolygon(tip_shape)

        core_pen = QPen(accent_hi, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setBrush(QBrush(QColor(235, 252, 255, 240)))
        painter.setPen(core_pen)
        painter.drawPolygon(tip_shape)

        # 5. Compact floating pill label beside cursor.
        if self._label:
            font = hud_font(9)
            font.setBold(True)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(self._label)
            th = fm.height()
            pad_x, pad_y = 10, 5
            pill_w = tw + pad_x * 2 + 12
            pill_h = th + pad_y * 2
            bx = px + 24.0
            by = py + 18.0
            if bx + pill_w > self.width() - 12:
                bx = px - pill_w - 10.0
            if by + pill_h > self.height() - 12:
                by = py - pill_h - 10.0
            rect = QRectF(bx, by, pill_w, pill_h)
            path = QPainterPath()
            path.addRoundedRect(rect, 9.0, 9.0)
            painter.setBrush(QBrush(bg_pill))
            border = QColor(accent)
            border.setAlpha(200)
            painter.setPen(QPen(border, 1.2))
            painter.drawPath(path)

            # Live dot indicator inside pill.
            dot_c = warn if self._mode == "type" else accent_hi
            painter.setBrush(QBrush(dot_c))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(bx + 9.5, by + pill_h / 2.0), 3.2, 3.2)

            painter.setPen(txt_col)
            painter.drawText(
                QRectF(bx + 17.0, by, tw + pad_x, pill_h),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self._label,
            )

        painter.end()
