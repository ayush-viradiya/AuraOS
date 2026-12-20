"""
gui/screen_highlight.py — Click-through, always-on-top desktop HUD highlight & sketch overlay.

Inspired by Roamies & CowAgent:
- Excluded from screen captures on Windows 10/11 (WDA_EXCLUDEFROMCAPTURE) so vision
  calls never see old highlights.
- Supports multiple visual mark kinds:
  - box / frame  : animated corner brackets + glowing box + radar pulse + pill label
  - spotlight    : dims the desktop except the highlighted target(s)
  - arrow        : animated glowing arrow pointing at the target + label
  - circle       : pulsing ring around an icon/click point
  - underline    : glowing animated underline beneath text
  - sketch       : polyline/freehand path (`points`: [[x, y], ...])
"""
from __future__ import annotations

import math
import os
import sys
import time

from core.qt.QtCore import QPointF, QRectF, Qt, QTimer
from core.qt.QtGui import QBrush, QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from core.qt.QtWidgets import QWidget

from gui.style import hud_font
from gui.theme import C


def _exclude_from_capture(hwnd: int) -> None:
    """Keep this overlay invisible to screenshots on Windows 10 2004+ / 11."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        import ctypes
        WDA_EXCLUDEFROMCAPTURE = 0x00000011
        ctypes.WinDLL("user32", use_last_error=True).SetWindowDisplayAffinity(
            ctypes.c_void_p(hwnd), ctypes.c_uint(WDA_EXCLUDEFROMCAPTURE)
        )
    except Exception:
        pass


class ScreenHighlightOverlay(QWidget):
    """Full-virtual-desktop transparent click-through overlay for highlights & sketches."""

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

        self._items: list[dict] = []
        self._capture_excluded = False
        self._tmr = QTimer(self)
        self._tmr.setInterval(33)
        self._tmr.timeout.connect(self._tick)

    def _qt_scale(self) -> float:
        try:
            s = float(os.environ.get("QT_SCALE_FACTOR") or 1.0)
            return s if s > 0.1 else 1.0
        except Exception:
            return 1.0

    def _scale_for(self, rx: int, ry: int, phys: bool) -> float:
        if not phys:
            return 1.0 / self._qt_scale()
        primary = QGuiApplication.primaryScreen()
        dpr = float(primary.devicePixelRatio()) if primary else 1.0
        if dpr <= 0:
            dpr = 1.0
        for scr in QGuiApplication.screens():
            sdpr = float(scr.devicePixelRatio() or 1.0)
            sg = scr.geometry()
            px_rect = (
                int(sg.x() * sdpr), int(sg.y() * sdpr),
                int((sg.x() + sg.width()) * sdpr), int((sg.y() + sg.height()) * sdpr),
            )
            if px_rect[0] <= rx < px_rect[2] and px_rect[1] <= ry < px_rect[3]:
                return 1.0 / sdpr
        return 1.0 / dpr

    def show_targets(self, items: list[dict]) -> None:
        """Display one or more highlight/sketch/spotlight marks on the Qt main thread."""
        now = time.monotonic()
        parsed = []
        for idx, raw in enumerate(items or [], 1):
            try:
                phys = bool(raw.get("physical", True))
                kind = str(raw.get("kind") or "box").strip().lower()
                rx, ry = int(raw.get("x", 0)), int(raw.get("y", 0))
                scale = self._scale_for(rx, ry, phys)
                x = int(round(rx * scale))
                y = int(round(ry * scale))
                w = max(16, int(round(int(raw.get("w", 40)) * scale)))
                h = max(16, int(round(int(raw.get("h", 40)) * scale)))
                dur_ms = max(400, min(30000, int(raw.get("duration_ms", 6500))))
                label = str(raw.get("label") or ("" if kind == "sketch" else f"TARGET #{idx}")).strip()
                tone = str(raw.get("tone") or "pri").lower()
                pts = []
                for pt in raw.get("points") or []:
                    if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                        ps = self._scale_for(int(pt[0]), int(pt[1]), phys)
                        pts.append((float(pt[0]) * ps, float(pt[1]) * ps))
                parsed.append({
                    "kind": kind,
                    "x": x, "y": y, "w": w, "h": h,
                    "points": pts,
                    "label": label, "tone": tone,
                    "title": str(raw.get("title") or "CO-PILOT").strip(),
                    "start": now, "end": now + dur_ms / 1000.0,
                })
            except Exception:
                continue

        if not parsed:
            self.clear_targets()
            return

        self._items = parsed
        vg = QGuiApplication.primaryScreen().virtualGeometry() if QGuiApplication.primaryScreen() else None
        if vg is not None and vg.isValid():
            self.setGeometry(vg)
        else:
            self.setGeometry(0, 0, 1920, 1080)

        self.show()
        if not self._capture_excluded:
            try:
                _exclude_from_capture(int(self.winId()))
                self._capture_excluded = True
            except Exception:
                pass
        self.raise_()
        if not self._tmr.isActive():
            self._tmr.start()
        self.update()

    def clear_targets(self) -> None:
        self._items.clear()
        self._tmr.stop()
        self.hide()

    def _tick(self) -> None:
        now = time.monotonic()
        self._items = [it for it in self._items if now < it["end"]]
        if not self._items:
            self._tmr.stop()
            self.hide()
            return
        self.update()

    def paintEvent(self, _e) -> None:
        if not self._items:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        now = time.monotonic()
        geo = self.geometry()
        ox, oy = geo.x(), geo.y()

        tone_map = {"pri": C.PRI, "ok": C.GREEN, "warn": C.ACC2, "err": C.RED}

        # Spotlight pass: dim everything except spotlight targets
        spotlights = [it for it in self._items if it["kind"] == "spotlight"]
        if spotlights:
            elapsed0 = max(0.0, now - spotlights[0]["start"])
            remain0 = max(0.0, spotlights[0]["end"] - now)
            sa = min(1.0, elapsed0 / 0.25) * min(1.0, remain0 / 0.45)
            dim_path = QPainterPath()
            dim_path.addRect(QRectF(0, 0, geo.width(), geo.height()))
            for it in spotlights:
                hole = QPainterPath()
                r = QRectF((it["x"] - ox) - 8, (it["y"] - oy) - 8, it["w"] + 16, it["h"] + 16)
                hole.addRoundedRect(r, 10, 10)
                dim_path = dim_path.subtracted(hole)
            p.fillPath(dim_path, QColor(0, 6, 12, int(145 * sa)))

        placed_cards: list[QRectF] = []
        for it in self._items:
            elapsed = max(0.0, now - it["start"])
            remain = max(0.0, it["end"] - now)
            fade_in = min(1.0, elapsed / 0.22)
            fade_out = min(1.0, remain / 0.45)
            alpha = fade_in * fade_out
            if alpha <= 0.02:
                continue

            col = QColor(tone_map.get(it["tone"], C.PRI))
            kind = it["kind"]

            if kind == "banner":
                title = str(it.get("title") or "CO-PILOT").strip()
                msg = str(it.get("label") or "").strip()
                if not msg and not title:
                    continue
                primary = QGuiApplication.primaryScreen()
                pgeo = primary.geometry() if primary else geo
                tf = hud_font(8, QFont.Weight.Bold)
                mf = hud_font(10, QFont.Weight.Bold)
                p.setFont(tf)
                tfm = p.fontMetrics()
                p.setFont(mf)
                mfm = p.fontMetrics()
                bw = max(320.0, min(float(pgeo.width()) - 48.0,
                                    max(tfm.horizontalAdvance(title), mfm.horizontalAdvance(msg)) + 44.0))
                bh = tfm.height() + mfm.height() + 24.0
                bx = float(pgeo.x() - ox) + (float(pgeo.width()) - bw) / 2.0
                by = float(pgeo.y() - oy) + 18.0
                card = QRectF(bx, by, bw, bh)
                p.setBrush(QBrush(QColor(6, 14, 24, int(234 * alpha))))
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(235 * alpha)), 1.8))
                p.drawRoundedRect(card, 8, 8)
                # Animated scan bar along top edge of banner
                scan_x = bx + 12.0 + ((elapsed * 0.65) % 1.0) * max(1.0, bw - 84.0)
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(255 * alpha)), 3.0,
                              Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(scan_x, by + 1.5), QPointF(min(bx + bw - 12.0, scan_x + 60.0), by + 1.5))
                p.setFont(tf)
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(245 * alpha))))
                p.drawText(QRectF(bx + 18.0, by + 7.0, bw - 36.0, tfm.height() + 2.0),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)
                p.setFont(mf)
                p.setPen(QPen(QColor(245, 250, 255, int(250 * alpha))))
                p.drawText(QRectF(bx + 18.0, by + tfm.height() + 10.0, bw - 36.0, mfm.height() + 4.0),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, msg)
                continue

            if kind == "card":
                title = str(it.get("title") or "X-RAY").strip()
                msg = str(it.get("label") or "").strip()
                tx = float(it["x"] - ox)
                ty = float(it["y"] - oy)
                tw_box = float(it["w"])
                th_box = float(it["h"])
                # Highlight the target region lightly
                t_rect = QRectF(tx, ty, tw_box, th_box)
                t_fill = QColor(col)
                t_fill.setAlpha(int(20 * alpha))
                p.setBrush(QBrush(t_fill))
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(180 * alpha)), 1.4))
                p.drawRoundedRect(t_rect, 5, 5)

                tf = hud_font(8, QFont.Weight.Bold)
                mf = hud_font(9, QFont.Weight.Normal)
                p.setFont(mf)
                cw = 265.0
                text_rect = p.fontMetrics().boundingRect(
                    0, 0, int(cw - 24.0), 180,
                    Qt.TextFlag.TextWordWrap, msg,
                )
                ch = float(text_rect.height()) + 38.0
                gw, gh = float(geo.width()), float(geo.height())

                candidates = [
                    (tx + tw_box + 14.0, ty),
                    (tx - cw - 14.0, ty),
                    (tx, ty + th_box + 12.0),
                    (tx, ty - ch - 12.0),
                ]
                chosen: QRectF | None = None
                for cand_x, cand_y in candidates:
                    cx0 = max(12.0, min(gw - cw - 12.0, cand_x))
                    cy0 = max(12.0, min(gh - ch - 12.0, cand_y))
                    r = QRectF(cx0, cy0, cw, ch)
                    if not r.intersects(t_rect) and not any(r.intersects(pc) for pc in placed_cards):
                        chosen = r
                        break
                if chosen is None:
                    cx0 = max(12.0, min(gw - cw - 12.0, tx + tw_box + 14.0 if tx + tw_box + cw + 26 < gw else tx - cw - 14.0))
                    cy0 = max(12.0, min(gh - ch - 12.0, ty))
                    for _ in range(8):
                        r = QRectF(cx0, cy0, cw, ch)
                        if not any(r.intersects(pc) for pc in placed_cards):
                            break
                        cy0 = (cy0 + ch + 8.0)
                        if cy0 + ch > gh - 12.0:
                            cy0 = max(12.0, ty - ch - 8.0)
                            break
                    chosen = QRectF(cx0, cy0, cw, ch)

                placed_cards.append(chosen)
                cx, cy = chosen.x(), chosen.y()
                card = chosen
                # Connector line from target box to floating X-Ray card
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(170 * alpha)), 1.4, Qt.PenStyle.DashLine))
                p.drawLine(t_rect.center(), QPointF(cx if cx > tx else cx + cw, cy + 16.0))
                p.setBrush(QBrush(QColor(6, 14, 24, int(232 * alpha))))
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(225 * alpha)), 1.5))
                p.drawRoundedRect(card, 7, 7)
                p.setFont(tf)
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(245 * alpha))))
                p.drawText(QRectF(cx + 12.0, cy + 6.0, cw - 24.0, 18.0),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)
                p.setFont(mf)
                p.setPen(QPen(QColor(238, 245, 255, int(245 * alpha))))
                p.drawText(QRectF(cx + 12.0, cy + 26.0, cw - 24.0, ch - 32.0),
                           Qt.TextFlag.TextWordWrap, msg)
                continue

            if kind == "sketch" and len(it["points"]) >= 2:
                pts = [QPointF(px - ox, py - oy) for px, py in it["points"]]
                n_draw = max(2, int(len(pts) * min(1.0, elapsed / 0.45)))
                path = QPainterPath(pts[0])
                for pt in pts[1:n_draw]:
                    path.lineTo(pt)
                glow_pen = QPen(QColor(col.red(), col.green(), col.blue(), int(90 * alpha)), 8.0,
                                Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
                p.setPen(glow_pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)
                main_pen = QPen(QColor(col.red(), col.green(), col.blue(), int(245 * alpha)), 3.2,
                                Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
                p.setPen(main_pen)
                p.drawPath(path)
                continue

            expand = (1.0 - fade_in) * 24.0
            rx = (it["x"] - ox) - expand
            ry = (it["y"] - oy) - expand
            rw = it["w"] + expand * 2.0
            rh = it["h"] + expand * 2.0
            rect = QRectF(rx, ry, rw, rh)
            center = rect.center()

            if kind == "underline":
                y_line = rect.bottom() + 4.0
                prog = min(1.0, elapsed / 0.28)
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(245 * alpha)), 3.5,
                              Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(rect.left(), y_line), QPointF(rect.left() + rw * prog, y_line))
            elif kind == "circle":
                rad = max(rw, rh) * 0.62 + 3.0 * math.sin(elapsed * 5.0)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(235 * alpha)), 3.0))
                p.drawEllipse(center, rad, rad)
            elif kind == "arrow":
                # Subtle target frame + animated pointer arrow aimed at the target
                fill = QColor(col)
                fill.setAlpha(int(24 * alpha))
                p.setBrush(QBrush(fill))
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(185 * alpha)), 1.6))
                p.drawRoundedRect(rect, 6, 6)

                bob = 5.0 * math.sin(elapsed * 6.0)
                tip = QPointF(rect.center().x(), rect.top() - 4.0 - bob)
                tail = QPointF(tip.x() - 36.0, tip.y() - 36.0)
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(250 * alpha)), 3.5,
                              Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(tail, tip)
                # Arrowhead
                p.drawLine(tip, QPointF(tip.x() - 13.0, tip.y() - 3.0))
                p.drawLine(tip, QPointF(tip.x() - 3.0, tip.y() - 13.0))
            else:
                # box / frame / spotlight
                fill = QColor(col)
                fill.setAlpha(int((22 + 12 * math.sin(elapsed * 5.0)) * alpha) if kind != "spotlight" else 0)
                p.setBrush(QBrush(fill))
                border_c = QColor(col)
                border_c.setAlpha(int(195 * alpha))
                p.setPen(QPen(border_c, 1.6))
                p.drawRoundedRect(rect, 6, 6)

                bl = max(10.0, min(22.0, min(rw, rh) * 0.35))
                pad = 4.0 + 2.0 * math.sin(elapsed * 6.0)
                br = rect.adjusted(-pad, -pad, pad, pad)
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(255 * alpha)), 3.0,
                              Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                for (cx, cy, dx, dy) in (
                    (br.left(), br.top(), 1, 1),
                    (br.right(), br.top(), -1, 1),
                    (br.left(), br.bottom(), 1, -1),
                    (br.right(), br.bottom(), -1, -1),
                ):
                    p.drawLine(QPointF(cx, cy), QPointF(cx + dx * bl, cy))
                    p.drawLine(QPointF(cx, cy), QPointF(cx, cy + dy * bl))

                pulse_t = (elapsed * 1.4) % 1.0
                pr = max(8.0, min(rw, rh) * 0.25) + pulse_t * 22.0
                p_col = QColor(col)
                p_col.setAlpha(int(165 * (1.0 - pulse_t) * alpha))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(p_col, 1.8))
                p.drawEllipse(center, pr, pr)

            label = it["label"]
            if label:
                f = hud_font(9, QFont.Weight.Bold)
                p.setFont(f)
                fm = p.fontMetrics()
                tw = fm.horizontalAdvance(label) + 18
                th = fm.height() + 8
                lx = max(6.0, min(float(geo.width()) - tw - 6.0, rect.left()))
                ly = rect.top() - th - 10.0
                if ly < 6.0:
                    ly = rect.bottom() + 10.0
                pill = QRectF(lx, ly, tw, th)
                p.setBrush(QBrush(QColor(6, 14, 24, int(228 * alpha))))
                p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(235 * alpha)), 1.4))
                p.drawRoundedRect(pill, 4, 4)
                p.setPen(QPen(QColor(255, 255, 255, int(250 * alpha))))
                p.drawText(pill, Qt.AlignmentFlag.AlignCenter, label)

        p.end()
