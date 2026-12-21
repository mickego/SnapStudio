"""The brush in Image Studio: paints the area for local adjustments, the healing brush, and picks a colour."""
import numpy as np
from PIL import Image, ImageFilter
from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPathItem


def stroke_path(points) -> QPainterPath:
    p = QPainterPath(points[0])
    for q in points[1:]:
        p.lineTo(q)
    if len(points) == 1:
        p.lineTo(points[0] + QPointF(.01, 0))
    return p


def raster(points, radius: float, softness: float, w: int, h: int, scale=1.0, at=(0, 0)) -> np.ndarray:
    """The stroke as a 0..255 mask of w x h pixels. scale: mask pixels per picture pixel; at: top left corner."""
    img = QImage(w, h, QImage.Format_Grayscale8)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(scale, scale)
    p.translate(-at[0], -at[1])
    p.setPen(QPen(QColor("#ffffff"), max(1.0, 2 * radius * (1 - .5 * softness)), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(stroke_path(points))
    p.end()
    a = np.frombuffer(bytes(img.constBits()), np.uint8).reshape(h, img.bytesPerLine())[:, :w].copy()
    blur = radius * softness * .5 * scale
    if blur > .4:
        a = np.asarray(Image.fromarray(a).filter(ImageFilter.GaussianBlur(blur)))
    return a


class _Ring(QGraphicsItem):
    """The brush size at the mouse."""

    def __init__(self):
        super().__init__()
        self.r = 10.0
        self.setZValue(1e8)
        self.setAcceptedMouseButtons(Qt.NoButton)

    def boundingRect(self):
        return QRectF(-self.r - 3, -self.r - 3, 2 * self.r + 6, 2 * self.r + 6)

    def set_radius(self, r):
        self.prepareGeometryChange()
        self.r = r
        self.update()

    def paint(self, p, _o, _w=None):
        for col, wd in ((QColor(0, 0, 0, 160), 3), (QColor(255, 255, 255), 1.3)):
            pen = QPen(col, wd)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.drawEllipse(QPointF(0, 0), self.r, self.r)


class BrushTool(QObject):
    """Takes over the left mouse button on the canvas while a mode is chosen: 'paint', 'erase', 'heal' or 'pick'."""
    stroke = Signal(str, list)        # mode, [QPointF] in picture pixels
    source = Signal(QPointF)          # Alt+click with the healing brush
    picked = Signal(QPointF)
    mode_changed = Signal(str)
    resize = Signal(int)              # Shift + mouse wheel: +1 / -1

    COLORS = {"paint": QColor(255, 60, 60, 120), "erase": QColor(70, 130, 255, 120), "heal": QColor(255, 255, 255, 130)}

    def __init__(self, tab):
        super().__init__(tab)
        self.tab, self.view, self.scene = tab, tab.view, tab.scene
        self.mode = ""
        self.radius = 20.0
        self.pts = None
        self.live = None
        self.ring = _Ring()
        self.ring.hide()
        self.scene.addItem(self.ring)
        self.scene.overlays.append(self.ring)
        self.view.viewport().installEventFilter(self)
        self.view.installEventFilter(self)

    def set_mode(self, mode: str):
        if mode == self.mode:
            return
        self._drop()
        if mode and self.tab.scene.tool != "select":
            self.mode = ""
            self.tab.set_tool("select")
        if mode:
            self.tab.cancel_crop()
            self.scene.clearSelection()
        self.mode = mode
        self.ring.hide()
        self._cursor()
        self.mode_changed.emit(mode)

    def _cursor(self):
        self.view.viewport().setCursor(Qt.CrossCursor if self.mode else Qt.ArrowCursor)

    def set_radius(self, r):
        self.radius = float(r)
        self.ring.set_radius(self.radius)

    def _drop(self):
        self.pts = None
        if self.live is not None:
            self.scene.overlays.remove(self.live)
            self.scene.removeItem(self.live)
            self.live = None

    def eventFilter(self, obj, e):
        if not self.mode:
            return False
        t = e.type()
        if obj is self.view:
            if t == QEvent.KeyPress and e.key() == Qt.Key_Escape:
                if self.pts:
                    self._drop()
                else:
                    self.set_mode("")
                return True
            return False
        if t == QEvent.Leave:
            self.ring.hide()
        if t == QEvent.Wheel and e.modifiers() & Qt.ShiftModifier:
            d = e.angleDelta().y() or e.angleDelta().x()
            if d:
                self.resize.emit(1 if d > 0 else -1)
            return True
        if t not in (QEvent.MouseButtonPress, QEvent.MouseMove, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick):
            return False
        if self.view._space or self.view._pan:
            return False
        p = self.view.mapToScene(e.position().toPoint())
        if t == QEvent.MouseMove:
            if self.mode != "pick":
                self.ring.setPos(p)
                self.ring.show()
            if self.pts:
                d = p - self.pts[-1]
                if abs(d.x()) + abs(d.y()) >= max(1.0, self.radius * .12):
                    self.pts.append(p)
                    self.live.setPath(stroke_path(self.pts))
            self.scene.pos_changed.emit(p)
            return True
        if e.button() != Qt.LeftButton:
            return e.button() == Qt.RightButton
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            self.view.setFocus()
            if self.mode == "pick":
                self.picked.emit(p)
            elif self.mode == "heal" and e.modifiers() & Qt.AltModifier:
                self.source.emit(p)
            else:
                self._drop()
                self.pts = [p]
                self.live = QGraphicsPathItem(stroke_path(self.pts))
                self.live.setPen(QPen(self.COLORS[self.mode], 2 * self.radius, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                self.live.setZValue(1e7)
                self.live.setAcceptedMouseButtons(Qt.NoButton)
                self.scene.addItem(self.live)
                self.scene.overlays.append(self.live)
            return True
        if self.pts:
            pts = self.pts
            self._drop()
            self.stroke.emit(self.mode, pts)
        return True
