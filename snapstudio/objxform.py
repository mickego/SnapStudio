"""Resize, rotate and mirror any annotation object (pen strokes, text, lines, shapes ...) after drawing it.

A frame with handles appears around the selected object(s): drag a corner to scale, a side handle to stretch,
the round handle on top to rotate (hold Shift for 15 degree steps).  Edit > Object has flip / rotate commands.
The result is stored as a 2x3 matrix ("xf") with the object, so it survives undo, copy/paste and project files."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPen, QTransform
from PySide6.QtWidgets import QGraphicsItem, QInputDialog

from .i18n import tr
from .items import ANN_TYPES, ImageItem, LineItem, PathItem, PolyItem, RectItem, TextItem

NO_XFORM_KINDS = ("blur", "spotlight", "magnify")           # these depend on the picture underneath, so they stay upright
HANDLE = 10.0


def can_transform(it) -> bool:
    return isinstance(it, ANN_TYPES) and getattr(it, "kind", "") not in NO_XFORM_KINDS


def xf_get(it):
    t = it.transform()
    if t.isIdentity():
        return None
    return [t.m11(), t.m12(), t.m21(), t.m22(), t.dx(), t.dy()]


def xf_set(it, m):
    if m:
        it.setTransform(QTransform(m[0], m[1], m[2], m[3], m[4], m[5]))


def tight_rect(it) -> QRectF:
    """The object's own extent in its local coordinates (without handle margins)."""
    try:
        if isinstance(it, RectItem):
            return QRectF(it.rect)
        if isinstance(it, PathItem):
            m = max(1.0, float(it.props.get("width", 4))) * 0.6
            return it._path.boundingRect().adjusted(-m, -m, m, m)
        if isinstance(it, LineItem):
            r = QRectF(it.p1, it.p2).normalized()
            m = float(it.props.get("width", 4)) * 1.5
            return r.adjusted(-m, -m, m, m)
        if isinstance(it, PolyItem):
            return it.shape().boundingRect() if not it.isSelected() else it._path.boundingRect()
        if isinstance(it, TextItem):
            return it.boundingRect()
    except Exception:
        pass
    return it.boundingRect()


def scene_rect(it) -> QRectF:
    return it.mapToScene(tight_rect(it)).boundingRect()


def union_rect(items) -> QRectF:
    r = QRectF()
    for it in items:
        r = r.united(scene_rect(it))
    return r


def xform_items(scene):
    return [i for i in scene.selectedItems() if can_transform(i)]


def apply(items, T: QTransform, starts=None):
    """Applies the scene-space transform T to the items. starts = {item: (scene transform, pos)} when dragging."""
    for it in items:
        S0, p0 = starts[it] if starts and it in starts else (it.sceneTransform(), QPointF(it.pos()))
        S = S0 * T
        L = S * QTransform.fromTranslate(-p0.x(), -p0.y())
        it.prepareGeometryChange()
        it.setTransform(L)
        it.update()


def about(c: QPointF, fn) -> QTransform:
    t = QTransform()
    t.translate(c.x(), c.y())
    fn(t)
    t.translate(-c.x(), -c.y())
    return t


def rot_t(c, deg):
    return about(c, lambda t: t.rotate(deg))


def scale_t(c, sx, sy):
    return about(c, lambda t: t.scale(sx, sy))


class TransformBox(QGraphicsItem):
    """The frame with handles.  Not an annotation: invisible when rendering to an image."""

    def __init__(self, scene):
        super().__init__()
        self.sc = scene
        self.setZValue(1e9)
        self.setAcceptHoverEvents(True)
        self.setAcceptedMouseButtons(Qt.LeftButton)
        self._rect = QRectF()
        self._drag = None
        self.hide()

    # ---- geometry
    def _z(self):
        return max(getattr(self.sc, "zoom", 1.0), 0.02)

    def refresh(self):
        try:
            self._refresh()
        except RuntimeError:                  # scene already deleted while closing
            pass

    def _refresh(self):
        items = xform_items(self.sc) if self.sc.tool == "select" else []
        r = union_rect(items) if items else QRectF()
        on = bool(items) and not (self._drag is None and self.sc.focusItem() is not None and isinstance(self.sc.focusItem(), TextItem)
                                  and self.sc.focusItem().textInteractionFlags() & Qt.TextEditorInteraction)
        if self._drag is not None:
            return
        if on != self.isVisible() or r != self._rect:
            self.prepareGeometryChange()
            self._rect = r
            self.setVisible(on)
            self.update()

    def _frame(self) -> QRectF:
        m = 8 / self._z()
        return self._rect.adjusted(-m, -m, m, m)

    def _handles(self) -> dict:
        f = self._frame()
        c = f.center()
        return {"tl": f.topLeft(), "t": QPointF(c.x(), f.top()), "tr": f.topRight(), "r": QPointF(f.right(), c.y()),
                "br": f.bottomRight(), "b": QPointF(c.x(), f.bottom()), "bl": f.bottomLeft(), "l": QPointF(f.left(), c.y()),
                "rot": self._rot_handle(f)}

    def _rot_handle(self, f: QRectF) -> QPointF:
        """Above the frame; below or inside it when there is no room to show it above."""
        d, x = 28 / self._z(), f.center().x()
        views = self.sc.views()
        if views:
            seen = views[0].mapToScene(views[0].viewport().rect()).boundingRect()
            m = HANDLE / self._z()
            if f.top() - d - m < seen.top():
                return QPointF(x, f.bottom() + d if f.bottom() + d + m <= seen.bottom() else f.top() + d)
        return QPointF(x, f.top() - d)

    def _hr(self, pt) -> QRectF:
        s = HANDLE * 1.5 / self._z()
        return QRectF(pt.x() - s / 2, pt.y() - s / 2, s, s)

    def boundingRect(self) -> QRectF:
        m = 60 / self._z()
        return self._frame().adjusted(-m, -m, m, m)

    def shape(self):
        from PySide6.QtGui import QPainterPath
        p = QPainterPath()
        for pt in self._handles().values():
            p.addRect(self._hr(pt))
        return p

    def handle_at(self, pos):
        for k, pt in self._handles().items():
            if self._hr(pt).contains(pos):
                return k
        return None

    def paint(self, p: QPainter, option, widget=None):
        if widget is None or self._rect.isNull():          # rendering to an image
            return
        z = self._z()
        p.setRenderHint(QPainter.Antialiasing, True)
        f = self._frame()
        p.setPen(QPen(QColor("#2a62d9"), 1.2 / z, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawRect(f)
        hs = self._handles()
        p.setPen(QPen(QColor("#2a62d9"), 1.2 / z))
        p.drawLine(hs["rot"], hs["b"] if hs["rot"].y() > f.bottom() else hs["t"])
        s = HANDLE / z
        for k, pt in hs.items():
            if k == "rot":
                p.setBrush(QColor("#ffffff"))
                p.drawEllipse(pt, s * 0.7, s * 0.7)
                p.setBrush(QColor("#2a62d9"))
                p.drawEllipse(pt, s * 0.25, s * 0.25)
            else:
                p.setBrush(QColor("#ffffff"))
                p.drawRect(QRectF(pt.x() - s / 2, pt.y() - s / 2, s, s))

    # ---- interaction
    _CUR = {"tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor, "tr": Qt.SizeBDiagCursor, "bl": Qt.SizeBDiagCursor,
            "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor, "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor, "rot": Qt.CrossCursor}

    def hoverMoveEvent(self, e):
        h = self.handle_at(e.pos())
        self.setCursor(self._CUR.get(h, Qt.ArrowCursor))

    def mousePressEvent(self, e):
        h = self.handle_at(e.pos())
        items = xform_items(self.sc)
        if h is None or not items:
            e.ignore()
            return
        rect = union_rect(items)
        self._drag = {"h": h, "items": items, "rect": rect, "pivot": rect.center(), "start": QPointF(e.scenePos()),
                      "S": {i: (i.sceneTransform(), QPointF(i.pos())) for i in items}}
        e.accept()

    def mouseMoveEvent(self, e):
        d = self._drag
        if d is None:
            return
        h, r, c, p = d["h"], d["rect"], d["pivot"], e.scenePos()
        if h == "rot":
            a0 = math.degrees(math.atan2(d["start"].y() - c.y(), d["start"].x() - c.x()))
            a1 = math.degrees(math.atan2(p.y() - c.y(), p.x() - c.x()))
            da = a1 - a0
            if e.modifiers() & Qt.ShiftModifier:
                da = round(da / 15.0) * 15.0
            T = rot_t(c, da)
        else:
            ax = {"l": r.right(), "tl": r.right(), "bl": r.right(), "r": r.left(), "tr": r.left(), "br": r.left()}.get(h, c.x())
            ay = {"t": r.bottom(), "tl": r.bottom(), "tr": r.bottom(), "b": r.top(), "bl": r.top(), "br": r.top()}.get(h, c.y())
            hx = {"l": r.left(), "tl": r.left(), "bl": r.left(), "r": r.right(), "tr": r.right(), "br": r.right()}.get(h)
            hy = {"t": r.top(), "tl": r.top(), "tr": r.top(), "b": r.bottom(), "bl": r.bottom(), "br": r.bottom()}.get(h)
            sx = sy = 1.0
            if hx is not None and abs(hx - ax) > 1e-6:
                sx = (p.x() - ax) / (hx - ax)
            if hy is not None and abs(hy - ay) > 1e-6:
                sy = (p.y() - ay) / (hy - ay)
            if h in ("tl", "tr", "bl", "br"):                  # corners keep the proportions (Alt = free)
                if not (e.modifiers() & Qt.AltModifier):
                    s = max(abs(sx), abs(sy))
                    sx, sy = math.copysign(s, sx), math.copysign(s, sy)
            elif any(isinstance(i, ImageItem) and self._tilted(s[0]) for i, s in d["S"].items()):
                sx = sy = sx if hx is not None else sy         # a tilted picture would be skewed by stretching one side
            sx = sx if abs(sx) > 0.02 else 0.02
            sy = sy if abs(sy) > 0.02 else 0.02
            T = scale_t(QPointF(ax, ay), sx, sy)
        apply(d["items"], T, d["S"])
        e.accept()

    @staticmethod
    def _tilted(t: QTransform) -> bool:
        return min(abs(t.m11()) + abs(t.m22()), abs(t.m12()) + abs(t.m21())) > 1e-3

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.sc.commit()
            self.refresh()
        e.accept()


# ------------------------------------------------------------------ commands (menu)
def flip(scene, horizontal=True):
    items = xform_items(scene)
    if not items:
        return False
    c = union_rect(items).center()
    apply(items, scale_t(c, -1 if horizontal else 1, 1 if horizontal else -1))
    scene.commit()
    return True


def rotate(scene, deg):
    items = xform_items(scene)
    if not items:
        return False
    apply(items, rot_t(union_rect(items).center(), deg))
    scene.commit()
    return True


def reset(scene):
    items = xform_items(scene)
    for it in items:
        it.setTransform(QTransform())
        it.update()
    if items:
        scene.commit()
    return bool(items)


class ObjXformMixin:
    def _xform_actions(self):
        A = self._act
        self.a_xrot_cw = A("Rotate object 90° clockwise", lambda: self._xf(lambda s: rotate(s, 90)))
        self.a_xrot_ccw = A("Rotate object 90° counter-clockwise", lambda: self._xf(lambda s: rotate(s, -90)))
        self.a_xrot_any = A("Rotate object by angle...", self._xf_angle)
        self.a_xflip_h = A("Mirror object horizontally", lambda: self._xf(lambda s: flip(s, True)))
        self.a_xflip_v = A("Mirror object vertically", lambda: self._xf(lambda s: flip(s, False)))
        self.a_xreset = A("Reset rotation / size / mirroring", lambda: self._xf(reset))
        self.xform_actions = [self.a_xrot_cw, self.a_xrot_ccw, self.a_xrot_any, self.a_xflip_h, self.a_xflip_v, self.a_xreset]

    def _xf(self, fn):
        t = self.cur()
        if t is None:
            return
        if not fn(t.scene):
            self.statusBar().showMessage(tr("Select an object first (not blur or spotlight boxes)."), 4000)

    def _xf_angle(self):
        a, ok = QInputDialog.getDouble(self, tr("Rotate object"), tr("Angle in degrees (positive = clockwise):"), 15.0, -360, 360, 1)
        if ok:
            self._xf(lambda s: rotate(s, a))
