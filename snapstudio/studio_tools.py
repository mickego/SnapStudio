"""Widgets for Image Studio that need no AI: histogram, levels + curves, and the 'Straighten / perspective' dialog."""
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton, QSlider,
                               QStackedWidget, QVBoxLayout, QWidget)

from . import studio_engine as E
from .i18n import tr
from .theme import current

CH_COLORS = {"rgb": "#9aa3b5", "r": "#ff5f5f", "g": "#43c46b", "b": "#5b8cff"}


def _hist_path(h: np.ndarray, r: QRectF, top: float) -> QPainterPath:
    p = QPainterPath(QPointF(r.left(), r.bottom()))
    step = r.width() / 255.0
    for i in range(256):
        p.lineTo(r.left() + i * step, r.bottom() - min(1.0, float(h[i]) / top) * r.height())
    p.lineTo(r.right(), r.bottom())
    p.closeSubpath()
    return p


def _hist_top(h: np.ndarray) -> float:
    """Height of the diagram: single spikes (white paper, flat colours) must not flatten everything else."""
    return max(1.0, float(np.sort(h[..., 1:255], axis=None)[-4]) * 1.1)


class HistogramView(QWidget):
    """The tones of the result, one see-through hill per colour. Shows how much is clipped to black / white."""

    def __init__(self):
        super().__init__()
        self.hist = None
        self.setFixedHeight(92)

    def set_hist(self, h):
        self.hist = h
        self.update()

    def clipped(self) -> tuple:
        if self.hist is None:
            return 0.0, 0.0
        n = max(1.0, float(self.hist[0].sum()))
        return float(self.hist[:, 0].max()) / n * 100, float(self.hist[:, 255].max()) / n * 100

    def paintEvent(self, _e):
        c = current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        p.setPen(QColor(c["border"])); p.setBrush(QColor(c["canvas"])); p.drawRoundedRect(r, 6, 6)
        if self.hist is None:
            return
        area = r.adjusted(6, 6, -6, -18)
        top = _hist_top(self.hist)
        for i, k in enumerate("rgb"):
            col = QColor(CH_COLORS[k])
            fill = QColor(col); fill.setAlpha(80)
            p.setPen(QPen(col, 1)); p.setBrush(fill)
            p.drawPath(_hist_path(self.hist[i], area, top))
        lo, hi = self.clipped()
        f = p.font(); f.setPixelSize(11); p.setFont(f)
        line = QRectF(area.left(), r.bottom() - 17, area.width(), 15)
        for txt, val, al in ((tr("Pure black"), lo, Qt.AlignLeft), (tr("Pure white"), hi, Qt.AlignRight)):
            p.setPen(QColor(c["muted"]))
            p.drawText(line, al | Qt.AlignVCenter, f"{txt}: {val:.1f} %")


class CurveView(QWidget):
    """Curve for the chosen channel on top of the histogram of the picture, with the level handles under it.
    Click = new point, drag = move, double-click or right-click = remove the point."""
    step = Signal(str)           # before the first change of a drag / click
    changed = Signal(str, object)     # "curves" / "levels", new value for the channel

    M = 9

    def __init__(self):
        super().__init__()
        self.channel = "rgb"
        self.hist = None
        self.points = [[0, 0], [255, 255]]
        self.levels = [0, 100, 255]
        self._drag = None            # ("p", index) or ("l", index)
        self.setFixedHeight(250)
        self.setMouseTracking(True)
        self.setToolTip(tr("Click to add a point and drag it. Double-click or right-click a point to remove it. "
                           "The three handles below set black, middle tone and white."))

    # ---- geometry
    def area(self) -> QRectF:
        return QRectF(self.M, self.M, self.width() - 2 * self.M, self.height() - self.M - 26)

    def _pt(self, x, y) -> QPointF:
        a = self.area()
        return QPointF(a.left() + x / 255 * a.width(), a.bottom() - y / 255 * a.height())

    def _val(self, pos) -> tuple:
        a = self.area()
        return (int(round(max(0, min(1, (pos.x() - a.left()) / a.width())) * 255)),
                int(round(max(0, min(1, (a.bottom() - pos.y()) / a.height())) * 255)))

    def _level_x(self, i) -> float:
        b, g, w = self.levels
        a = self.area()
        v = (b, b + (w - b) * 0.5 ** (g / 100.0), w)[i]
        return a.left() + v / 255 * a.width()

    def set_state(self, channel, points, levels):
        self.channel, self.points, self.levels = channel, [list(p) for p in points], list(levels)
        self.update()

    def set_hist(self, h):
        self.hist = h
        self.update()

    # ---- painting
    def paintEvent(self, _e):
        c = current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        a = self.area()
        p.setPen(QColor(c["border"])); p.setBrush(QColor(c["canvas"])); p.drawRect(a)
        col = QColor(CH_COLORS[self.channel])
        if self.hist is not None:
            h = self.hist.mean(axis=0) if self.channel == "rgb" else self.hist["rgb".index(self.channel)]
            fill = QColor(col); fill.setAlpha(60)
            p.setPen(Qt.NoPen); p.setBrush(fill); p.drawPath(_hist_path(h, a, _hist_top(h)))
        grid = QPen(QColor(c["border"]), 1)
        p.setPen(grid); p.setBrush(Qt.NoBrush)
        for i in (1, 2, 3):
            x, y = a.left() + a.width() * i / 4, a.top() + a.height() * i / 4
            p.drawLine(QPointF(x, a.top()), QPointF(x, a.bottom())); p.drawLine(QPointF(a.left(), y), QPointF(a.right(), y))
        p.setPen(QPen(QColor(c["muted"]), 1, Qt.DashLine)); p.drawLine(self._pt(0, 0), self._pt(255, 255))
        lut = E.curve_lut(self.points)
        p.setPen(QPen(QColor(c["text"]) if self.channel == "rgb" else col, 2))
        p.drawPolyline(QPolygonF([self._pt(i, float(lut[i])) for i in range(256)]))
        p.setBrush(QColor(c["accent"]))
        p.setPen(QPen(QColor(c["text"]), 1.2))
        for x, y in self.points:
            p.drawEllipse(self._pt(x, y), 4.5, 4.5)
        for i, shade in enumerate(("#000000", "#808080", "#ffffff")):
            x, y = self._level_x(i), a.bottom() + 5
            p.setBrush(QColor(shade))
            p.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x - 6, y + 12), QPointF(x + 6, y + 12)]))

    # ---- mouse
    def _hit(self, pos):
        a = self.area()
        if pos.y() > a.bottom() + 2:
            d = [abs(pos.x() - self._level_x(i)) for i in range(3)]
            i = min((1, 0, 2), key=lambda k: d[k])
            return ("l", i) if d[i] < 14 else None
        for i, (x, y) in enumerate(self.points):
            q = self._pt(x, y) - pos
            if math.hypot(q.x(), q.y()) < 10:
                return ("p", i)
        return None

    def _remove(self, i):
        if 0 < i < len(self.points) - 1:
            self.step.emit("curves")
            del self.points[i]
            self.changed.emit("curves", [list(q) for q in self.points])
            self.update()

    def mousePressEvent(self, e):
        hit = self._hit(e.position())
        if e.button() == Qt.RightButton:
            if hit and hit[0] == "p":
                self._remove(hit[1])
            return
        if e.button() != Qt.LeftButton:
            return
        if hit is None and e.position().y() <= self.area().bottom():
            x, y = self._val(e.position())
            i = next((k for k, q in enumerate(self.points) if q[0] > x), len(self.points) - 1)
            if i == 0 or x - self.points[i - 1][0] < 4 or self.points[i][0] - x < 4 or len(self.points) >= 12:
                return
            self.step.emit("curves")
            self.points.insert(i, [x, y])
            self._drag = ("p", i)
            self.changed.emit("curves", [list(q) for q in self.points])
            self.update()
        elif hit:
            self.step.emit("curves" if hit[0] == "p" else "levels")
            self._drag = hit

    def mouseMoveEvent(self, e):
        if not self._drag:
            self.setCursor(Qt.PointingHandCursor if self._hit(e.position()) else Qt.CrossCursor)
            return
        kind, i = self._drag
        x, y = self._val(e.position())
        if kind == "p":
            lo = self.points[i - 1][0] + 4 if i else 0
            hi = self.points[i + 1][0] - 4 if i < len(self.points) - 1 else 255
            if i == 0:
                hi = min(hi, 250)
            self.points[i] = [max(lo, min(hi, x)), y]
            self.changed.emit("curves", [list(q) for q in self.points])
        else:
            b, g, w = self.levels
            if i == 0:
                b = max(0, min(w - 10, x))
            elif i == 2:
                w = min(255, max(b + 10, x))
            else:
                f = max(.02, min(.98, (x - b) / max(1, w - b)))
                g = int(round(max(20, min(500, math.log(f) / math.log(.5) * 100))))
            self.levels = [int(b), g, int(w)]
            self.changed.emit("levels", list(self.levels))
        self.update()

    def mouseReleaseEvent(self, _e):
        self._drag = None

    def mouseDoubleClickEvent(self, e):
        self._drag = None
        hit = self._hit(e.position())
        if hit and hit[0] == "p":
            self._remove(hit[1])
        elif hit:
            self.step.emit("levels")
            self.levels[hit[1]] = (0, 100, 255)[hit[1]]
            self.changed.emit("levels", list(self.levels))
            self.update()


# ------------------------------------------------------------------------------------------------ straighten / perspective
class _Canvas(QWidget):
    """Shows the picture fitted in the widget. mode 'angle': drag along something that should be level or upright.
    mode 'quad': drag the four corners."""
    line_drawn = Signal(float)
    quad_changed = Signal()

    def __init__(self, img: QImage):
        super().__init__()
        self.img = img
        self.mode = "angle"
        self.angle = 0.0
        self.crop = True
        w, h = img.width(), img.height()
        self.quad = [[w * .12, h * .12], [w * .88, h * .12], [w * .88, h * .88], [w * .12, h * .88]]
        self._line = None
        self._c = None
        self.setMinimumSize(560, 420)
        self.setCursor(Qt.CrossCursor)

    def _geo(self):
        w, h = self.img.width(), self.img.height()
        s = min((self.width() - 40) / w, (self.height() - 40) / h)
        return s, QPointF((self.width() - w * s) / 2, (self.height() - h * s) / 2)

    def paintEvent(self, _e):
        c = current()
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(c["canvas"]))
        s, o = self._geo()
        w, h = self.img.width() * s, self.img.height() * s
        full = QRectF(o.x(), o.y(), w, h)
        dark = QColor(0, 0, 0, 140)
        if self.mode == "angle":
            p.save()
            p.translate(full.center()); p.rotate(self.angle)
            p.drawImage(QRectF(-w / 2, -h / 2, w, h), self.img)
            p.restore()
            if self.crop:
                k = E.straighten_scale(self.img.width(), self.img.height(), self.angle)
                r = QRectF(0, 0, w * k, h * k); r.moveCenter(full.center())
                path = QPainterPath(); path.addRect(QRectF(self.rect())); path.addRect(r)
                p.fillPath(path, dark)
            else:
                r = QRectF(self.rect())
            p.setBrush(Qt.NoBrush)
            for pen in (QPen(QColor(0, 0, 0, 90), 2.5), QPen(QColor(255, 255, 255, 150), 1)):
                p.setPen(pen)
                for i in range(1, 9):
                    x, y = r.left() + r.width() * i / 9, r.top() + r.height() * i / 9
                    p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom())); p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            if self._line:
                p.setPen(QPen(QColor(c["accent"]), 3)); p.drawLine(*self._line)
        else:
            p.drawImage(full, self.img)
            q = QPolygonF([QPointF(o.x() + x * s, o.y() + y * s) for x, y in self.quad])
            path = QPainterPath(); path.addRect(full); path.addPolygon(q); path.closeSubpath()
            p.fillPath(path, dark)
            p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(c["accent"]), 2)); p.drawPolygon(q)
            p.setBrush(QColor(c["accent"])); p.setPen(QPen(QColor("#ffffff"), 2))
            for i in range(4):
                p.drawEllipse(q[i], 8, 8)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        if self.mode == "angle":
            self._line = (e.position(), e.position())
            return
        s, o = self._geo()
        d = [math.hypot(o.x() + x * s - e.position().x(), o.y() + y * s - e.position().y()) for x, y in self.quad]
        i = d.index(min(d))
        self._c = i if d[i] < 40 else None

    def mouseMoveEvent(self, e):
        if self._line:
            self._line = (self._line[0], e.position())
        elif self._c is not None:
            s, o = self._geo()
            old = self.quad[self._c]
            self.quad[self._c] = [max(0, min(self.img.width(), (e.position().x() - o.x()) / s)),
                                  max(0, min(self.img.height(), (e.position().y() - o.y()) / s))]
            if not E.quad_ok(self.quad):
                self.quad[self._c] = old
            self.quad_changed.emit()
        self.update()

    def mouseReleaseEvent(self, _e):
        self._c = None
        if self._line:
            a, b = self._line
            self._line = None
            dx, dy = b.x() - a.x(), b.y() - a.y()
            if math.hypot(dx, dy) > 15:
                t = math.degrees(math.atan2(dy, dx))
                self.line_drawn.emit(t - 90 * round(t / 90))      # how far the line is from level / upright
            self.update()


class StraightenDialog(QDialog):
    def __init__(self, img: QImage, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Straighten / perspective"))
        self.full = (img.width(), img.height())
        small = img
        if max(img.width(), img.height()) > 1600:
            small = img.scaled(1600, 1600, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.cv = _Canvas(small)
        lay = QVBoxLayout(self)
        self.c_mode = QComboBox()
        self.c_mode.addItem(tr("Straighten a crooked picture"), "angle")
        self.c_mode.addItem(tr("Perspective - photographed document, sign or screen"), "quad")
        lay.addWidget(self.c_mode)
        self.hint = QLabel(); self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        lay.addWidget(self.cv, 1)
        self.stack = QStackedWidget()
        a = QWidget(); r = QHBoxLayout(a); r.setContentsMargins(0, 0, 0, 0)
        self.sl = QSlider(Qt.Horizontal); self.sl.setRange(-450, 450)
        self.sp = QDoubleSpinBox(); self.sp.setRange(-45, 45); self.sp.setDecimals(1); self.sp.setSingleStep(.1); self.sp.setSuffix("°")
        self.ck = QCheckBox(tr("Crop away the empty corners")); self.ck.setChecked(True)
        r.addWidget(QLabel(tr("Angle:"))); r.addWidget(self.sl, 1); r.addWidget(self.sp); r.addWidget(self.ck)
        self.stack.addWidget(a)
        b = QWidget(); r = QHBoxLayout(b); r.setContentsMargins(0, 0, 0, 0)
        self.c_shape = QComboBox()
        for lbl, v in ((tr("Automatic"), 0.0), (tr("A4 upright"), 210 / 297), (tr("A4 lying"), 297 / 210), ("1:1", 1.0), ("16:9", 16 / 9)):
            self.c_shape.addItem(lbl, v)
        r.addWidget(QLabel(tr("Shape of the result:"))); r.addWidget(self.c_shape); r.addStretch(1)
        self.stack.addWidget(b)
        self.stack.setMaximumHeight(44)
        lay.addWidget(self.stack)
        r = QHBoxLayout()
        reset = QPushButton(tr("Reset")); reset.clicked.connect(self.reset)
        ok = QPushButton(tr("Apply")); ok.setDefault(True); ok.clicked.connect(self.accept)
        no = QPushButton(tr("Cancel")); no.clicked.connect(self.reject)
        r.addWidget(reset); r.addStretch(1); r.addWidget(no); r.addWidget(ok)
        lay.addLayout(r)
        self.sl.valueChanged.connect(lambda v: self.set_angle(v / 10))
        self.sp.valueChanged.connect(self.set_angle)
        self.ck.toggled.connect(self._crop)
        self.cv.line_drawn.connect(lambda d: self.set_angle(self.cv.angle - d))
        self.c_mode.currentIndexChanged.connect(self._mode)
        self._mode()
        self.resize(900, 700)

    def _mode(self, *_):
        m = self.c_mode.currentData()
        self.cv.mode = m
        self.stack.setCurrentIndex(0 if m == "angle" else 1)
        self.hint.setText(tr("Drag a line along something that should be level or upright, such as the horizon or an edge - the picture is turned to match. Or use the slider.")
                          if m == "angle" else tr("Drag the four corners to the corners of the document or sign. The area is stretched out flat."))
        self.cv.update()

    def _crop(self, on):
        self.cv.crop = on
        self.cv.update()

    def set_angle(self, a):
        a = round(max(-45.0, min(45.0, a)), 1)
        self.cv.angle = a
        for w, v in ((self.sl, int(round(a * 10))), (self.sp, a)):
            w.blockSignals(True); w.setValue(v); w.blockSignals(False)
        self.cv.update()

    def reset(self):
        self.set_angle(0)
        w, h = self.cv.img.width(), self.cv.img.height()
        self.cv.quad = [[w * .12, h * .12], [w * .88, h * .12], [w * .88, h * .88], [w * .12, h * .88]]
        self.cv.update()

    def operation(self):
        """(function for apply_op, message) or None when nothing would change."""
        if self.cv.mode == "angle":
            a, crop = self.cv.angle, self.ck.isChecked()
            return (lambda im: E.straighten(im, a, crop), tr("Straightened")) if a else None
        k = self.full[0] / self.cv.img.width()
        quad, shape = [[x * k, y * k] for x, y in self.cv.quad], self.c_shape.currentData()
        return (lambda im: E.perspective(im, quad, shape)), tr("Perspective corrected")


def run_straighten(tab, parent):
    if hasattr(tab, "finish_local"):
        tab.finish_local()
    d = StraightenDialog(tab.export_image(), parent)
    if d.exec() != QDialog.DialogCode.Accepted:
        return
    op = d.operation()
    if op:
        tab.apply_op(op[0], op[1], True)
        tab.view.fit()
