"""Screen capture: frozen-screenshot selection overlays (region / freehand / window),
full screen, active window, repeat-last-region and scrolling capture."""
from dataclasses import dataclass

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QCursor, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QPen,
                           QPixmap, QPolygonF, QFontMetrics)
from PySide6.QtWidgets import QApplication, QWidget

from . import imaging, winapi


@dataclass
class Shot:
    screen: object
    image: QImage          # physical pixels
    phys: QRect            # position on the virtual desktop in physical pixels
    logical: QRect


def grab_all() -> list:
    mons = winapi.monitors()
    shots = []
    for sc in QGuiApplication.screens():
        pm = sc.grabWindow(0)
        img = pm.toImage().convertToFormat(QImage.Format_RGB32)
        img.setDevicePixelRatio(1.0)
        geo = sc.geometry()
        m = mons.get(sc.name())
        if m:
            phys = QRect(m[0], m[1], m[2] - m[0], m[3] - m[1])
        else:
            dpr = sc.devicePixelRatio()
            phys = QRect(int(geo.x() * dpr), int(geo.y() * dpr), img.width(), img.height())
        shots.append(Shot(sc, img, phys, geo))
    return shots


_mon_cache = {"t": 0, "m": {}}


def grab_rect_fast(rect: QRect) -> QImage:
    """Grab one rectangle (physical px) cheaply - used by recording and series capture.
    Falls back to the slow multi-monitor path when the rectangle spans several screens."""
    import time
    if time.time() - _mon_cache["t"] > 5:
        _mon_cache["m"] = winapi.monitors()
        _mon_cache["t"] = time.time()
    for sc in QGuiApplication.screens():
        geo = sc.geometry()
        m = _mon_cache["m"].get(sc.name())
        dpr = sc.devicePixelRatio()
        phys = QRect(m[0], m[1], m[2] - m[0], m[3] - m[1]) if m else QRect(int(geo.x() * dpr), int(geo.y() * dpr),
                                                                         int(geo.width() * dpr), int(geo.height() * dpr))
        if phys.contains(rect):
            sx = phys.width() / max(1, geo.width())
            sy = phys.height() / max(1, geo.height())
            lx, ly = (rect.x() - phys.x()) / sx, (rect.y() - phys.y()) / sy
            pm = sc.grabWindow(0, int(lx), int(ly), max(1, int(round(rect.width() / sx))), max(1, int(round(rect.height() / sy))))
            img = pm.toImage().convertToFormat(QImage.Format_RGB32)
            if img.size() != rect.size():
                img = img.scaled(rect.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            img.setDevicePixelRatio(1.0)
            return img
    return grab_rect(grab_all(), rect)


def phys_rect_to_logical(rect: QRect):
    """-> (screen logical geometry, rect in logical coordinates) or (None, None)."""
    mons = winapi.monitors()
    for sc in QGuiApplication.screens():
        geo = sc.geometry()
        m = mons.get(sc.name())
        dpr = sc.devicePixelRatio()
        phys = QRect(m[0], m[1], m[2] - m[0], m[3] - m[1]) if m else QRect(int(geo.x() * dpr), int(geo.y() * dpr),
                                                                         int(geo.width() * dpr), int(geo.height() * dpr))
        if phys.intersects(rect):
            sx, sy = phys.width() / max(1, geo.width()), phys.height() / max(1, geo.height())
            return geo, QRect(geo.x() + int((rect.x() - phys.x()) / sx), geo.y() + int((rect.y() - phys.y()) / sy),
                              int(rect.width() / sx), int(rect.height() / sy))
    return None, None


def union_rect(shots) -> QRect:
    r = QRect()
    for s in shots:
        r = r.united(s.phys)
    return r


def grab_rect(shots, rect: QRect) -> QImage:
    """Crop a physical-pixel rectangle (possibly spanning monitors) out of the screenshots."""
    out = QImage(rect.width(), rect.height(), QImage.Format_RGB32)
    out.fill(QColor(0, 0, 0))
    p = QPainter(out)
    for s in shots:
        inter = rect.intersected(s.phys)
        if inter.isEmpty():
            continue
        src = QRect(inter.x() - s.phys.x(), inter.y() - s.phys.y(), inter.width(), inter.height())
        p.drawImage(QPoint(inter.x() - rect.x(), inter.y() - rect.y()), s.image, src)
    p.end()
    return out


def apply_polygon_mask(img_full: QImage, poly: QPolygonF, origin: QPoint) -> QImage:
    """Cut out a freehand polygon (physical coordinates). Returns image of the bounding box."""
    br = poly.boundingRect().toAlignedRect()
    out = QImage(br.width(), br.height(), QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    path = QPainterPath()
    path.addPolygon(poly.translated(-br.x(), -br.y()))
    path.closeSubpath()
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setClipPath(path)
    p.drawImage(0, 0, img_full, br.x() - origin.x(), br.y() - origin.y(), br.width(), br.height())
    p.end()
    return out.convertToFormat(QImage.Format_ARGB32)


# =============================================================================== overlay
HINTS = {
    "region": "Drag to select an area   |   Right-click / Esc: cancel",
    "freehand": "Draw around the area you want   |   Right-click / Esc: cancel",
    "window": "Click a window   |   hold Ctrl for controls   |   Esc: cancel",
    "fixed": "Click to capture the fixed-size area   |   Esc: cancel",
    "element": "Point at a button, menu or panel and click   |   mouse wheel: larger / smaller   |   Esc: cancel",
}


class SelectionOverlay(QWidget):
    selected = Signal(dict)
    cancelled = Signal()

    def __init__(self, shot: Shot, mode: str, windows: list, magnifier=True, adjust=False, fixed=(800, 600)):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.shot, self.mode, self.windows = shot, mode, windows
        self.fixed = fixed
        self.magnifier, self.adjust = magnifier, adjust
        self.setGeometry(shot.logical)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setCursor(Qt.CrossCursor if mode not in ("window",) else Qt.ArrowCursor)
        self._winlike = mode in ("window", "element")
        if self._winlike:
            QTimer.singleShot(60, self._initial_hover)     # show a frame at once, before the mouse is moved
        self.cands, self.level, self._arr, self._last_calc = [], 0, None, 0.0
        self.sx = shot.image.width() / max(1, shot.logical.width())
        self.sy = shot.image.height() / max(1, shot.logical.height())
        self.bg = QPixmap.fromImage(shot.image)
        self.bg.setDevicePixelRatio(self.sx)
        self.dim = QPixmap(self.bg)
        dp = QPainter(self.dim)
        dp.fillRect(self.dim.rect(), QColor(0, 0, 0, 115))
        dp.end()
        self.state = "idle"
        self.p0 = QPoint()
        self.p1 = QPoint()
        self.cursor = QPoint(-1, -1)
        self.lasso = QPolygonF()
        self.hover = None
        self._handle = None
        self._grab_off = QPoint()
        self._ctrl = False

    # ---- coordinate helpers ----
    def to_phys(self, pt) -> QPointF:
        return QPointF(self.shot.phys.x() + pt.x() * self.sx, self.shot.phys.y() + pt.y() * self.sy)

    def rect_to_phys(self, r: QRect) -> QRect:
        tl = self.to_phys(r.topLeft())
        w = max(1, round(r.width() * self.sx))
        h = max(1, round(r.height() * self.sy))
        return QRect(round(tl.x()), round(tl.y()), w, h)

    def phys_to_local(self, r: QRect) -> QRect:
        x = (r.x() - self.shot.phys.x()) / self.sx
        y = (r.y() - self.shot.phys.y()) / self.sy
        return QRect(round(x), round(y), round(r.width() / self.sx), round(r.height() / self.sy))

    def sel(self) -> QRect:
        return QRect(self.p0, self.p1).normalized()

    def fixed_rect(self) -> QRect:
        w, h = round(self.fixed[0] / self.sx), round(self.fixed[1] / self.sy)
        c = self.cursor
        x = min(max(0, c.x() - w // 2), max(0, self.width() - w))
        y = min(max(0, c.y() - h // 2), max(0, self.height() - h))
        return QRect(x, y, w, h)

    def _handles(self, r: QRect) -> dict:
        c = r.center()
        return {"tl": r.topLeft(), "t": QPoint(c.x(), r.top()), "tr": r.topRight(), "r": QPoint(r.right(), c.y()),
                "br": r.bottomRight(), "b": QPoint(c.x(), r.bottom()), "bl": r.bottomLeft(),
                "l": QPoint(r.left(), c.y())}

    def _hit_handle(self, pos: QPoint):
        for name, pt in self._handles(self.sel()).items():
            if (pt - pos).manhattanLength() <= 10:
                return name
        return None

    # ---- painting ----
    def paintEvent(self, e):
        p = QPainter(self)
        p.drawPixmap(0, 0, self.dim)
        bright = None
        if self._winlike and self.hover:
            bright = self.phys_to_local(QRect(*self.hover.rect[:2], self.hover.rect[2] - self.hover.rect[0],
                                              self.hover.rect[3] - self.hover.rect[1]))
        elif self.mode == "region" and self.state != "idle":
            bright = self.sel()
        elif self.mode == "fixed" and self.cursor.x() >= 0:
            bright = self.fixed_rect()
        if self.mode == "freehand" and self.lasso.count() > 1:
            path = QPainterPath()
            path.addPolygon(self.lasso)
            path.closeSubpath()
            p.save()
            p.setClipPath(path)
            p.drawPixmap(0, 0, self.bg)
            p.restore()
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor("#00b0ff"), 1.5, Qt.DashLine))
            p.drawPath(path)
        if bright is not None and bright.isValid():
            p.save()
            p.setClipRect(bright)
            p.drawPixmap(0, 0, self.bg)
            p.restore()
            p.setPen(QPen(QColor("#00b0ff"), 2 if self._winlike else 1))
            p.setBrush(Qt.NoBrush)
            p.drawRect(bright.adjusted(0, 0, -1, -1))
            if self.mode in ("region", "fixed"):
                pr = self.rect_to_phys(bright)
                self._label(p, f"{pr.width()} x {pr.height()}", bright)
                if self.state == "adjust":
                    p.setBrush(QColor("#ffffff"))
                    p.setPen(QPen(QColor("#0277bd"), 1))
                    for pt in self._handles(bright).values():
                        p.drawRect(pt.x() - 4, pt.y() - 4, 8, 8)
            else:
                w = self.hover
                self._label(p, f"{w.title[:40] + '  ' if w.title else ''}{w.rect[2] - w.rect[0]} x {w.rect[3] - w.rect[1]}",
                            bright)
        # crosshair
        if self.mode in ("region", "freehand") and self.state == "idle" and self.cursor.x() >= 0:
            p.setPen(QPen(QColor(255, 255, 255, 110), 1))
            p.drawLine(0, self.cursor.y(), self.width(), self.cursor.y())
            p.drawLine(self.cursor.x(), 0, self.cursor.x(), self.height())
        if self.state == "idle" and not (self._winlike and self.hover):
            self._hint(p)
        if getattr(self, "err", ""):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(180, 30, 30, 235))
            p.drawRect(0, 0, self.width(), 26)
            p.setPen(QColor("white"))
            p.setFont(QFont("Segoe UI", 9))
            p.drawText(10, 18, "Element detection failed (" + self.err[:120] + ") - details in %APPDATA%\\SnapStudio\\capture.log")
        if self.magnifier and self.mode in ("region", "freehand") and self.cursor.x() >= 0 and self.state != "adjust":
            self._magnifier(p)

    def _label(self, p: QPainter, text: str, r: QRect):
        f = QFont("Segoe UI", 9)
        p.setFont(f)
        fm = QFontMetrics(f)
        w, h = fm.horizontalAdvance(text) + 14, fm.height() + 6
        x = max(2, min(r.x(), self.width() - w - 2))
        y = r.y() - h - 4 if r.y() > h + 8 else r.y() + 4
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 20, 20, 220))
        p.drawRoundedRect(QRect(x, y, w, h), 4, 4)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRect(x, y, w, h), Qt.AlignCenter, text)

    def _hint(self, p: QPainter):
        text = HINTS.get(self.mode, "")
        f = QFont("Segoe UI", 10)
        p.setFont(f)
        fm = QFontMetrics(f)
        w, h = fm.horizontalAdvance(text) + 28, fm.height() + 14
        r = QRect((self.width() - w) // 2, 18, w, h)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 20, 20, 210))
        p.drawRoundedRect(r, 8, 8)
        p.setPen(QColor("#ffffff"))
        p.drawText(r, Qt.AlignCenter, text)

    def _magnifier(self, p: QPainter):
        n, z = 15, 8
        cx, cy = int(self.cursor.x() * self.sx), int(self.cursor.y() * self.sy)
        tile = QImage(n, n, QImage.Format_RGB32)
        tile.fill(QColor(30, 30, 30))
        tp = QPainter(tile)
        tp.drawImage(QPoint(0, 0), self.shot.image, QRect(cx - n // 2, cy - n // 2, n, n))
        tp.end()
        big = tile.scaled(n * z, n * z, Qt.IgnoreAspectRatio, Qt.FastTransformation)
        size = n * z
        x, y = self.cursor.x() + 22, self.cursor.y() + 22
        if x + size + 4 > self.width():
            x = self.cursor.x() - size - 22
        if y + size + 36 > self.height():
            y = self.cursor.y() - size - 50
        p.drawImage(x, y, big)
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(x, y, size, size)
        p.setPen(QPen(QColor("#ff1744"), 1))
        p.drawRect(x + (n // 2) * z, y + (n // 2) * z, z, z)
        col = QColor(self.shot.image.pixel(min(max(cx, 0), self.shot.image.width() - 1),
                                           min(max(cy, 0), self.shot.image.height() - 1)))
        phys = self.to_phys(self.cursor)
        text = f"{int(phys.x())}, {int(phys.y())}   {col.name().upper()}"
        f = QFont("Consolas", 9)
        p.setFont(f)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 20, 20, 225))
        p.drawRect(x, y + size, size, 22)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRect(x, y + size, size, 22), Qt.AlignCenter, text)

    # ---- events ----
    def mousePressEvent(self, e):
        pos = e.position().toPoint()
        if e.button() == Qt.RightButton:
            if self.state == "adjust":
                self.state = "idle"
                self.update()
            else:
                self.cancelled.emit()
            return
        if e.button() != Qt.LeftButton:
            return
        if self.mode == "fixed":
            if self.cursor.x() < 0:
                self.cursor = pos
            self.selected.emit({"rect": self.rect_to_phys(self.fixed_rect())})
            return
        if self._winlike:
            if self.hover:
                self.selected.emit({"rect": QRect(self.hover.rect[0], self.hover.rect[1],
                                                  self.hover.rect[2] - self.hover.rect[0],
                                                  self.hover.rect[3] - self.hover.rect[1]), "title": self.hover.title})
            return
        if self.mode == "freehand":
            self.state = "drag"
            self.lasso = QPolygonF([QPointF(pos)])
            return
        if self.state == "adjust":
            h = self._hit_handle(pos)
            if h:
                self._handle = h
                self.state = "resize"
                return
            if self.sel().contains(pos):
                self.state = "move"
                self._grab_off = pos - self.sel().topLeft()
                return
        if self.state == "click2":                 # second click of a click-click selection
            self.p1 = pos
            self.state = "drag"
            self.update()
            return
        self.state = "drag"
        self.p0 = self.p1 = pos
        self.update()

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        self.cursor = pos
        self._ctrl = bool(e.modifiers() & Qt.ControlModifier)
        if self._winlike:
            self._update_hover(pos)
        elif self.mode == "freehand":
            if self.state == "drag":
                self.lasso.append(QPointF(pos))
        elif self.state in ("drag", "click2"):
            self.p1 = pos
        elif self.state == "resize":
            r = self.sel()
            h = self._handle
            if "l" in h:
                r.setLeft(pos.x())
            if "r" in h:
                r.setRight(pos.x())
            if "t" in h:
                r.setTop(pos.y())
            if "b" in h:
                r.setBottom(pos.y())
            r = r.normalized()
            self.p0, self.p1 = r.topLeft(), r.bottomRight()
        elif self.state == "move":
            r = self.sel()
            tl = pos - self._grab_off
            self.p0, self.p1 = tl, QPoint(tl.x() + r.width(), tl.y() + r.height())
        elif self.state == "adjust":
            h = self._hit_handle(pos)
            cur = {"tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor, "tr": Qt.SizeBDiagCursor,
                   "bl": Qt.SizeBDiagCursor, "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor,
                   "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor}
            self.setCursor(cur[h] if h else (Qt.SizeAllCursor if self.sel().contains(pos) else Qt.CrossCursor))
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        if self.mode == "freehand" and self.state == "drag":
            self.state = "idle"
            if self.lasso.boundingRect().width() > 4 and self.lasso.boundingRect().height() > 4:
                phys = QPolygonF([self.to_phys(pt.toPoint()) for pt in self.lasso])
                self.selected.emit({"polygon": phys})
                return
            self.lasso = QPolygonF()
            self.update()
            return
        if self.state in ("drag", "resize", "move"):
            r = self.sel()
            if r.width() < 3 or r.height() < 3:
                # a plain click: let the user click the opposite corner instead of dragging
                self.state = "click2" if (self.state == "drag" and self.mode == "region") else "idle"
            elif self.adjust:
                self.state = "adjust"
            else:
                self.selected.emit({"rect": self.rect_to_phys(r)})
                return
            self.update()

    def mouseDoubleClickEvent(self, e):
        if self.state == "adjust" and self.sel().contains(e.position().toPoint()):
            self.selected.emit({"rect": self.rect_to_phys(self.sel())})

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.cancelled.emit()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.state == "adjust":
            self.selected.emit({"rect": self.rect_to_phys(self.sel())})
        elif self.mode == "element" and e.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Plus, Qt.Key_Minus):
            self._step_level(1 if e.key() in (Qt.Key_Up, Qt.Key_Plus) else -1)
        elif e.key() == Qt.Key_Control and self.mode == "window":
            self._ctrl = True
            self._update_hover(self.cursor)
            self.update()

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Control and self.mode == "window":
            self._ctrl = False
            self._update_hover(self.cursor)
            self.update()

    def leaveEvent(self, e):
        self.cursor = QPoint(-1, -1)
        self.update()

    def wheelEvent(self, e):
        if self.mode == "element":
            self._step_level(1 if e.angleDelta().y() > 0 else -1)
            e.accept()

    def _step_level(self, d: int):
        if not self.cands:
            return
        self.level = min(max(0, self.level + d), len(self.cands) - 1)
        self._set_element_hover()
        self.update()

    def _initial_hover(self):
        try:
            if self.cursor.x() < 0:
                p = self.mapFromGlobal(QCursor.pos())
                if self.rect().contains(p):
                    self.cursor = p
                    self._update_hover(p)
                    self.update()
        except Exception:
            pass

    def _set_element_hover(self):
        l, t, r, b = self.cands[self.level]
        ox, oy = self.shot.phys.x(), self.shot.phys.y()
        self.hover = winapi.WinInfo(0, (l + ox, t + oy, r + ox, b + oy), "")

    def _update_element(self, pos: QPoint):
        """Never lets an error stop the frame from showing: on failure the cause is written to capture.log and shown
        on the screen, and the window / a small box under the pointer is used instead."""
        try:
            self._update_element_inner(pos)
            self.err = ""
        except Exception as e:  # noqa
            import traceback
            msg = f"{type(e).__name__}: {e}"
            if getattr(self, "err", "") != msg:
                try:
                    import datetime, os
                    base = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "SnapStudio")
                    os.makedirs(base, exist_ok=True)
                    with open(os.path.join(base, "capture.log"), "a", encoding="utf-8") as f:
                        f.write(f"{datetime.datetime.now()} element detection\n{traceback.format_exc()}\n")
                except Exception:
                    pass
            self.err = msg
            pt = self.to_phys(pos)
            x, y = int(pt.x()), int(pt.y())
            box = (x - 30, y - 20, x + 30, y + 20)
            for w in self.windows:
                l, t, r, b = w.rect
                if l <= x < r and t <= y < b:
                    box = (l, t, r, b)
                    break
            self.hover = winapi.WinInfo(0, box, "")
            self.cands, self.level = [], 0

    def _update_element_inner(self, pos: QPoint):
        import time
        from . import elements
        now = time.monotonic()
        if now - self._last_calc < 0.04:
            return
        self._last_calc = now
        if self._arr is None:
            self._arr = imaging.qimage_to_np(self.shot.image)
        ix, iy = int(pos.x() * self.sx), int(pos.y() * self.sy)
        H, W = self._arr.shape[:2]
        c = elements.candidates(self._arr, ix, iy, (0, 0, W, H))
        # the window under the point is the last (largest) choice
        pt = self.to_phys(pos)
        for w in self.windows or winapi.list_windows():
            l, t, r, b = w.rect
            if l <= pt.x() < r and t <= pt.y() < b:
                ox, oy = self.shot.phys.x(), self.shot.phys.y()
                wr = (max(0, l - ox), max(0, t - oy), min(W, r - ox), min(H, b - oy))
                if not c or (wr[2] - wr[0]) * (wr[3] - wr[1]) > (c[-1][2] - c[-1][0]) * (c[-1][3] - c[-1][1]) * 1.05:
                    c.append(wr)
                break
        if not c:
            c = [(max(0, ix - 20), max(0, iy - 20), min(W, ix + 20), min(H, iy + 20))]
        old = self.cands[self.level] if self.cands and self.level < len(self.cands) else None
        self.cands = c
        if old is None or old not in c:
            self.level = 0
        else:
            self.level = c.index(old)
        self._set_element_hover()

    def _update_hover(self, pos: QPoint):
        if self.mode == "element":
            self._update_element(pos)
            return
        pt = self.to_phys(pos)
        x, y = pt.x(), pt.y()
        found = None
        for w in self.windows:
            l, t, r, b = w.rect
            if l <= x < r and t <= y < b:
                found = w
                break
        if found and self._ctrl:
            best = None
            for c in winapi.child_windows(found.hwnd):
                l, t, r, b = c.rect
                if l <= x < r and t <= y < b:
                    if best is None or (r - l) * (b - t) < (best.rect[2] - best.rect[0]) * (best.rect[3] - best.rect[1]):
                        best = c
            found = best or found
        self.hover = found


# =============================================================================== scrolling
class ScrollCapturer(QObject):
    finished = Signal(object, str)   # QImage | None, message

    def __init__(self, rect: QRect, notches=2, max_frames=80, parent=None):
        super().__init__(parent)
        self.rect, self.notches, self.max_frames = rect, notches, max_frames
        self.acc = None
        self.prev = None
        self.frames = 1

    def start(self):
        QTimer.singleShot(600, self._first)

    def _grab(self):
        return imaging.qimage_to_np(grab_rect(grab_all(), self.rect))

    def _first(self):
        c = self.rect.center()
        winapi.move_cursor(c.x(), c.y())
        QTimer.singleShot(250, self._first2)

    def _first2(self):
        self.acc = self.prev = self._grab()
        self._step()

    def _step(self):
        c = self.rect.center()
        winapi.wheel_scroll(c.x(), c.y(), self.notches)
        QTimer.singleShot(450, self._after)

    def _after(self):
        cur = self._grab()
        shift = imaging.find_shift(self.prev, cur)
        if shift is None:
            self._done("Stopped: could not align the next frame (animated content?).")
            return
        if shift == 0:
            self._done("Reached the end.")
            return
        self.acc = imaging.stitch_append(self.acc, cur, shift)
        self.prev = cur
        self.frames += 1
        if self.frames >= self.max_frames or self.acc.shape[0] > 40000:
            self._done("Stopped at the size limit.")
        else:
            self._step()

    def _done(self, msg):
        self.finished.emit(imaging.np_to_qimage(self.acc), msg)


# =============================================================================== manager
class Countdown(QWidget):
    """Small always-on-top number in the corner of the screen. Click it (or press Esc) to cancel."""
    done = Signal()
    aborted = Signal()

    def __init__(self, seconds: int):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.n = max(1, int(seconds))
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(250, 110)
        self.t = QTimer(self)
        self.t.setInterval(1000)
        self.t.timeout.connect(self._tick)
        self._finished = False

    def start(self):
        scr = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        g = scr.availableGeometry()
        self.move(g.right() - self.width() - 24, g.top() + 24)
        self.show()
        self.t.start()

    def _tick(self):
        self.n -= 1
        if self.n <= 0:
            self.t.stop()
            self._finished = True
            self.hide()
            self.close()
            QApplication.processEvents()
            self.done.emit()
        else:
            self.update()

    def mousePressEvent(self, e):
        self.t.stop()
        self.close()
        self.aborted.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(20, 24, 33, 225))
        p.setPen(QPen(QColor("#00b0ff"), 2))
        p.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 16, 16)
        f = QFont(self.font()); f.setPixelSize(54); f.setBold(True); p.setFont(f)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRect(0, 4, self.width(), 70), Qt.AlignCenter, str(self.n))
        f.setPixelSize(13); f.setBold(False); p.setFont(f)
        p.setPen(QColor(200, 205, 215))
        p.drawText(QRect(0, 72, self.width(), 30), Qt.AlignCenter, __import__("snapstudio.i18n", fromlist=["tr"]).tr("Capturing... (click to cancel)"))


class CaptureManager(QObject):
    captured = Signal(QImage, str, str)    # image, purpose, description
    failed = Signal(str)
    busy_changed = Signal(bool)
    rect_picked = Signal(QRect)
    info = Signal(str, str)                # title, message (colour copied, measurement ...)

    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.overlays = []
        self.shots = []
        self.busy = False
        lr = cfg.get("last_rect")
        self.last_rect: QRect | None = QRect(*lr) if lr else None
        self._scroll = None
        self._purpose = "edit"
        self._mode = "region"
        self.last_title, self.last_app = "", ""
        self.cursor_phys = None

    def capture(self, mode: str, purpose="edit", delay_ms=250):
        if self.busy:
            return
        self._set_busy(True)
        self._mode, self._purpose = mode, purpose
        if delay_ms >= 1000:                       # visible countdown: time to open a menu or hover something
            self._cd = Countdown(delay_ms // 1000)
            self._cd.done.connect(lambda: QTimer.singleShot(150, self._run))
            self._cd.aborted.connect(lambda: self._set_busy(False))
            self._cd.start()
            return
        QTimer.singleShot(max(0, delay_ms), self._run)

    def _grab(self, rect: QRect) -> QImage:
        """grab_rect plus (optionally) the mouse pointer."""
        img = grab_rect(self.shots, rect)
        if self.cursor_phys:
            cx, cy = self.cursor_phys[0] - rect.x(), self.cursor_phys[1] - rect.y()
            if 0 <= cx < img.width() and 0 <= cy < img.height():
                from .capextra import draw_pointer
                img = img.convertToFormat(QImage.Format_ARGB32)
                draw_pointer(img, cx, cy, 1.0)
        return img

    def _set_busy(self, b):
        self.busy = b
        self.busy_changed.emit(b)

    def _run(self):
        mode = self._mode
        try:
            self.last_title, self.last_app = winapi.foreground_info()
            self.cursor_phys = winapi.cursor_pos() if self.cfg.get("capture_cursor") else None
            self.shots = grab_all()
            if mode == "fullscreen":
                self._emit(self._grab(union_rect(self.shots)), "Full screen")
            elif mode == "active_window":
                r = winapi.foreground_rect()
                if not r:
                    self._fail("Could not find an active window.")
                    return
                rect = QRect(r[0], r[1], r[2] - r[0], r[3] - r[1]).intersected(union_rect(self.shots))
                self._remember(rect)
                self._emit(self._grab(rect), "Active window")
            elif mode == "repeat":
                if self.last_rect is None:
                    self._start_overlays("region")
                else:
                    self._emit(self._grab(self.last_rect.intersected(union_rect(self.shots))), "Region")
            elif mode.startswith("saved:"):
                name = mode[6:]
                reg = next((r for r in self.cfg.get("regions", []) if r["name"] == name), None)
                if not reg:
                    self._fail(f"Saved region '{name}' not found.")
                    return
                rect = QRect(reg["x"], reg["y"], reg["w"], reg["h"]).intersected(union_rect(self.shots))
                if rect.isEmpty():
                    self._fail(f"Saved region '{name}' is outside the current screens.")
                    return
                self._emit(self._grab(rect), name)
            else:
                self._start_overlays(mode)
        except Exception as e:  # noqa
            self._fail(f"Capture failed: {e}")

    def _start_overlays(self, mode):
        windows = winapi.list_windows() if mode in ("window", "element") else []
        self.overlays = []
        for sh in self.shots:
            if mode in ("colorpick", "ruler"):
                from .capextra import ColorPickOverlay, RulerOverlay
                ov = ColorPickOverlay(sh) if mode == "colorpick" else RulerOverlay(sh)
                if mode == "ruler":
                    ov.measured.connect(self._measured)
            else:
                ov = SelectionOverlay(sh, "region" if mode == "scroll" else mode, windows,
                                      magnifier=self.cfg.get("magnifier", True),
                                      adjust=self.cfg.get("adjust_selection", False) or mode == "scroll",
                                      fixed=tuple(self.cfg.get("fixed_size", [800, 600])))
            ov.selected.connect(self._selected)
            ov.cancelled.connect(self._cancelled)
            self.overlays.append(ov)
        pos = QCursor.pos()
        target = None
        for ov, sh in zip(self.overlays, self.shots):
            ov.show()
            if sh.logical.contains(pos):
                target = ov
        target = target or self.overlays[0]
        target.raise_()
        target.activateWindow()
        target.setFocus()
        winapi.force_foreground(int(target.winId()))

    def _close_overlays(self):
        for ov in self.overlays:
            try:
                ov.selected.disconnect()
                ov.cancelled.disconnect()
            except Exception:
                pass
            ov.close()
        self.overlays = []
        QApplication.processEvents()

    def _cancelled(self):
        self._close_overlays()
        self._set_busy(False)

    def _remember(self, rect: QRect):
        self.last_rect = QRect(rect)
        self.cfg.set("last_rect", [rect.x(), rect.y(), rect.width(), rect.height()])

    def _measured(self, text: str):
        QApplication.clipboard().setText(text.split("  (")[0])
        self.info.emit("Measured", text + "  - copied")

    def _selected(self, res: dict):
        self._close_overlays()
        if "color" in res:
            c = res["color"]
            txt = f"rgb({c.red()}, {c.green()}, {c.blue()})" if res.get("rgb") else c.name().upper()
            QApplication.clipboard().setText(txt)
            self._set_busy(False)
            self.info.emit("Colour copied", f"{txt}   (#{c.name()[1:].upper()})" if res.get("rgb") else f"{txt}   rgb({c.red()}, {c.green()}, {c.blue()})")
            return
        if res.get("title"):
            self.last_title = res["title"]
        try:
            if "polygon" in res:
                poly: QPolygonF = res["polygon"]
                br = poly.boundingRect().toAlignedRect().intersected(union_rect(self.shots))
                full = self._grab(br)
                img = apply_polygon_mask(full, poly, br.topLeft())
                self._emit(img, "Freehand region")
                return
            rect: QRect = res["rect"].intersected(union_rect(self.shots))
            if rect.isEmpty():
                self._fail("Empty selection.")
                return
            if self._purpose == "pick":
                self._set_busy(False)
                self.rect_picked.emit(rect)
                return
            self._remember(rect)
            if self._mode == "scroll":
                self._scroll = ScrollCapturer(rect, parent=self)
                self._scroll.finished.connect(self._scroll_done)
                self._scroll.start()
                return
            self._emit(self._grab(rect), res.get("title") or "Region")
        except Exception as e:  # noqa
            self._fail(f"Capture failed: {e}")

    def _scroll_done(self, img, msg):
        self._scroll = None
        self._emit(img, "Scrolling capture - " + msg)

    def _emit(self, img: QImage, desc: str):
        self._set_busy(False)
        self.captured.emit(img, self._purpose, desc)

    def _fail(self, msg):
        self._close_overlays()
        self._set_busy(False)
        self.failed.emit(msg)
