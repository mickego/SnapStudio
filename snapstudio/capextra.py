"""Extra capture helpers: the mouse pointer drawn into screenshots, a colour picker and a ruler that work on the frozen screen."""
import math

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPolygonF

from .capture import SelectionOverlay


def draw_pointer(img: QImage, x: float, y: float, scale: float = 1.0):
    """Paints a standard arrow pointer with its tip at (x, y) (pixels of img)."""
    pts = [(0, 0), (0, 17), (4.2, 13.2), (7.2, 20), (9.8, 18.9), (6.9, 12.4), (12, 12.4)]
    poly = QPolygonF([QPointF(x + px * scale, y + py * scale) for px, py in pts])
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(0, 0, 0), max(1.0, 1.3 * scale), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(QColor(255, 255, 255))
    p.drawPolygon(poly)
    p.end()


class _Base(SelectionOverlay):
    measured = Signal(str)

    def __init__(self, shot, mode):
        super().__init__(shot, mode, [], magnifier=False)
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)

    def _pix(self, pos: QPoint):
        ix = min(max(0, int(pos.x() * self.sx)), self.shot.image.width() - 1)
        iy = min(max(0, int(pos.y() * self.sy)), self.shot.image.height() - 1)
        return ix, iy

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.cancelled.emit()

    def mouseMoveEvent(self, e):
        self.cursor = e.position().toPoint()
        self.update()

    def leaveEvent(self, e):
        pass

    def _box(self, p: QPainter, pos: QPoint, lines: list, extra_y=0):
        f = QFont(self.font()); f.setPixelSize(13); f.setBold(True); p.setFont(f)
        fm = p.fontMetrics()
        w = max(fm.horizontalAdvance(s) for s in lines) + 18
        h = len(lines) * 20 + 10
        x, y = pos.x() + 22, pos.y() + 22 + extra_y
        if x + w > self.width():
            x = pos.x() - w - 22
        if y + h > self.height():
            y = pos.y() - h - 22
        p.setPen(QPen(QColor("#00b0ff"), 1))
        p.setBrush(QColor(15, 20, 30, 235))
        p.drawRoundedRect(QRectF(x, y, w, h), 8, 8)
        p.setPen(QColor("#ffffff"))
        for i, s in enumerate(lines):
            p.drawText(QPointF(x + 9, y + 20 + i * 20), s)


class ColorPickOverlay(_Base):
    """Move over the screen: a magnifier with a pixel grid shows the colour. Click = copy HEX, Ctrl+click = copy RGB."""

    def __init__(self, shot):
        super().__init__(shot, "colorpick")

    def paintEvent(self, e):
        p = QPainter(self)
        p.drawPixmap(0, 0, self.bg)
        if self.cursor.x() < 0:
            self._box(p, QPoint(40, 40), ["Move over the screen and click a colour", "Ctrl+click: RGB  |  Esc: cancel"])
            return
        ix, iy = self._pix(self.cursor)
        img = self.shot.image
        n, cell = 11, 14
        gx, gy = self.cursor.x() + 24, self.cursor.y() + 24
        if gx + n * cell > self.width():
            gx = self.cursor.x() - n * cell - 24
        if gy + n * cell + 64 > self.height():
            gy = self.cursor.y() - n * cell - 90
        p.setPen(Qt.NoPen)
        for j in range(n):
            for i in range(n):
                x, y = ix - n // 2 + i, iy - n // 2 + j
                c = img.pixelColor(x, y) if 0 <= x < img.width() and 0 <= y < img.height() else QColor(40, 40, 40)
                p.setBrush(c)
                p.drawRect(gx + i * cell, gy + j * cell, cell, cell)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0), 1)); p.drawRect(gx - 1, gy - 1, n * cell + 2, n * cell + 2)
        p.setPen(QPen(QColor(255, 255, 255), 2)); p.drawRect(gx + (n // 2) * cell, gy + (n // 2) * cell, cell, cell)
        c = img.pixelColor(ix, iy)
        txt = [c.name().upper(), f"rgb({c.red()}, {c.green()}, {c.blue()})", "click = copy"]
        f = QFont(self.font()); f.setPixelSize(13); f.setBold(True); p.setFont(f)
        p.setPen(Qt.NoPen); p.setBrush(c); p.drawRoundedRect(QRectF(gx, gy + n * cell + 8, 34, 34), 6, 6)
        p.setPen(QPen(QColor(0, 0, 0, 160), 1)); p.setBrush(Qt.NoBrush); p.drawRoundedRect(QRectF(gx, gy + n * cell + 8, 34, 34), 6, 6)
        p.setPen(QColor(255, 255, 255))
        p.setBrush(QColor(15, 20, 30, 235)); p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(gx + 40, gy + n * cell + 8, 150, 34), 6, 6)
        p.setPen(QColor("#ffffff"))
        p.drawText(QPointF(gx + 48, gy + n * cell + 24), txt[0])
        f.setBold(False); f.setPixelSize(11); p.setFont(f)
        p.drawText(QPointF(gx + 48, gy + n * cell + 38), txt[1])

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self.cancelled.emit()
        elif e.button() == Qt.LeftButton:
            ix, iy = self._pix(e.position().toPoint())
            self.selected.emit({"color": self.shot.image.pixelColor(ix, iy),
                                "rgb": bool(e.modifiers() & Qt.ControlModifier)})


class RulerOverlay(_Base):
    """Drag to measure in screen pixels. Each measurement is copied as 'W x H'. Esc or right-click closes."""

    def __init__(self, shot):
        super().__init__(shot, "ruler")
        self.a = self.b = None
        self.dragging = False

    def _measure(self):
        (ax, ay), (bx, by) = self._pix(self.a), self._pix(self.b)
        dx, dy = bx - ax, by - ay
        return dx, dy, math.hypot(dx, dy), math.degrees(math.atan2(-dy, dx))

    def paintEvent(self, e):
        p = QPainter(self)
        p.drawPixmap(0, 0, self.bg)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.cursor
        if c.x() >= 0 and not self.dragging:
            p.setPen(QPen(QColor(255, 255, 255, 120), 1))
            p.drawLine(0, c.y(), self.width(), c.y()); p.drawLine(c.x(), 0, c.x(), self.height())
            ix, iy = self._pix(c)
            self._box(p, c, [f"x {ix}   y {iy}"] + ([] if self.a else ["drag to measure  |  Esc: close"]))
        if self.a is not None and self.b is not None:
            dx, dy, ln, ang = self._measure()
            p.setPen(QPen(QColor("#ffd60a"), 1.5, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            r = QRect(self.a, self.b).normalized()
            p.drawRect(r)
            p.setPen(QPen(QColor("#ff3b30"), 2))
            p.drawLine(self.a, self.b)
            for pt in (self.a, self.b):
                p.setBrush(QColor("#ff3b30")); p.drawEllipse(pt, 4, 4)
            self._box(p, self.b, [f"{abs(dx)} x {abs(dy)} px", f"length {ln:.1f} px   angle {ang:.1f}°"])

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self.cancelled.emit()
        elif e.button() == Qt.LeftButton:
            self.a = self.b = e.position().toPoint()
            self.dragging = True
            self.update()

    def mouseMoveEvent(self, e):
        self.cursor = e.position().toPoint()
        if self.dragging:
            self.b = self.cursor
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.dragging:
            self.dragging = False
            self.b = e.position().toPoint()
            dx, dy, ln, ang = self._measure()
            if abs(dx) + abs(dy) > 1:
                self.measured.emit(f"{abs(dx)} x {abs(dy)} px  (length {ln:.1f} px)")
            self.update()
