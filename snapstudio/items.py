"""Annotation items (rectangles, arrows, text, blur ...) for the editor scene."""
import math

from PySide6.QtCore import Qt, QRectF, QPointF, QLineF
from PySide6.QtGui import (QBrush, QColor, QFont, QPainter, QPainterPath, QPainterPathStroker,
                           QPen, QPolygonF, QImage)
from PySide6.QtWidgets import (QGraphicsDropShadowEffect, QGraphicsItem, QGraphicsTextItem, QStyle)

HANDLE_PX = 9.0       # on-screen handle size
MARGIN = 40.0         # generous bounding-rect margin so handles never clip
RECT_KINDS = ("rect", "ellipse", "highlight", "redact", "blur", "step")

CURSORS = {"tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor, "tr": Qt.SizeBDiagCursor,
           "bl": Qt.SizeBDiagCursor, "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor,
           "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor}


def zoom_of(item) -> float:
    sc = item.scene()
    return max(getattr(sc, "zoom", 1.0), 0.02) if sc else 1.0


def qcolor(value, alpha=None) -> QColor:
    c = QColor(value)
    if alpha is not None:
        c.setAlpha(int(alpha))
    return c


class AnnBase(QGraphicsItem):
    kind = "base"

    def __init__(self, props: dict):
        super().__init__()
        self.props = dict(props)
        self.setFlags(QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemIsMovable
                      | QGraphicsItem.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self._moved_from = None
        self.apply_effects()

    # ---- common ----
    def apply_effects(self):
        self.setOpacity(max(0.05, min(1.0, self.props.get("opacity", 100) / 100.0)))
        if self.props.get("shadow"):
            if not isinstance(self.graphicsEffect(), QGraphicsDropShadowEffect):
                eff = QGraphicsDropShadowEffect()
                eff.setBlurRadius(14)
                eff.setOffset(3, 4)
                eff.setColor(QColor(0, 0, 0, 150))
                self.setGraphicsEffect(eff)
        else:
            if self.graphicsEffect() is not None:
                self.setGraphicsEffect(None)
        self.update()

    def set_props(self, **kw):
        self.prepareGeometryChange()
        self.props.update(kw)
        self.apply_effects()

    def commit(self):
        sc = self.scene()
        if sc is not None and hasattr(sc, "commit"):
            sc.commit()

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemSelectedChange:
            self.prepareGeometryChange()
        return super().itemChange(change, value)

    def base_dict(self) -> dict:
        return {"kind": self.kind, "props": dict(self.props), "pos": [self.pos().x(), self.pos().y()],
                "z": self.zValue()}

    def _restore_base(self, d: dict):
        self.setPos(*d.get("pos", (0, 0)))
        self.setZValue(d.get("z", 0))

    def draw_handle(self, p: QPainter, pt: QPointF):
        z = zoom_of(self)
        s = HANDLE_PX / z
        r = QRectF(pt.x() - s / 2, pt.y() - s / 2, s, s)
        p.setPen(QPen(QColor("#1565c0"), 1.2 / z))
        p.setBrush(QColor("#ffffff"))
        p.drawRect(r)

    def handle_rect(self, pt: QPointF) -> QRectF:
        s = HANDLE_PX * 1.6 / zoom_of(self)
        return QRectF(pt.x() - s / 2, pt.y() - s / 2, s, s)


# =============================================================================== rect-like
class RectItem(AnnBase):
    def __init__(self, kind: str, props: dict, rect: QRectF | None = None):
        self.kind = kind
        super().__init__(props)
        self.rect = QRectF(rect) if rect else QRectF()
        self._h = None
        self._anchor = None

    # geometry
    def handles(self) -> dict:
        r = self.rect
        c = r.center()
        return {"tl": r.topLeft(), "t": QPointF(c.x(), r.top()), "tr": r.topRight(),
                "r": QPointF(r.right(), c.y()), "br": r.bottomRight(),
                "b": QPointF(c.x(), r.bottom()), "bl": r.bottomLeft(), "l": QPointF(r.left(), c.y())}

    def boundingRect(self) -> QRectF:
        return self.rect.adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN)

    def _outline_only(self) -> bool:
        return self.kind in ("rect", "ellipse") and not self.props.get("fill_on")

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        if self.kind in ("ellipse", "step"):
            path.addEllipse(self.rect)
        else:
            path.addRect(self.rect)
        if self._outline_only():
            st = QPainterPathStroker()
            st.setWidth(max(self.props.get("width", 4), 12))
            path = st.createStroke(path)
        if self.isSelected():
            for pt in self.handles().values():
                path.addRect(self.handle_rect(pt))
        return path

    def handle_at(self, pos: QPointF):
        if not self.isSelected():
            return None
        for name, pt in self.handles().items():
            if self.handle_rect(pt).contains(pos):
                return name
        return None

    # painting
    def paint(self, p: QPainter, option, widget=None):
        p.setRenderHint(QPainter.Antialiasing, True)
        r = self.rect
        k = self.kind
        color = qcolor(self.props.get("color", "#e53935"))
        w = self.props.get("width", 4)
        if k in ("rect", "ellipse"):
            p.setPen(QPen(color, w, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
            p.setBrush(QBrush(qcolor(self.props.get("fill", "#ffeb3b"), 255)) if self.props.get("fill_on")
                       else Qt.NoBrush)
            rr = r.adjusted(w / 2, w / 2, -w / 2, -w / 2) if r.width() > w and r.height() > w else r
            if k == "rect":
                p.drawRect(rr)
            else:
                p.drawEllipse(rr)
        elif k == "highlight":
            p.setCompositionMode(QPainter.CompositionMode_Multiply)
            p.fillRect(r, qcolor(self.props.get("color", "#ffeb3b"), 255))
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        elif k == "redact":
            p.fillRect(r, qcolor(self.props.get("color", "#000000")))
        elif k == "blur":
            self._paint_blur(p)
        elif k == "step":
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawEllipse(r)
            f = QFont("Segoe UI")
            f.setBold(True)
            f.setPixelSize(max(6, int(min(r.width(), r.height()) * 0.58)))
            p.setFont(f)
            p.setPen(QColor("#ffffff") if color.lightness() < 170 else QColor("#000000"))
            p.drawText(r, Qt.AlignCenter, str(self.props.get("number", 1)))
        if self.isSelected():
            z = zoom_of(self)
            p.setPen(QPen(QColor("#1565c0"), 1.0 / z, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(r)
            for pt in self.handles().values():
                self.draw_handle(p, pt)

    def _paint_blur(self, p: QPainter):
        sc = self.scene()
        img: QImage = getattr(sc, "base_image", None)
        if img is None:
            return
        src = self.mapRectToScene(self.rect).toAlignedRect().intersected(img.rect())
        if src.isEmpty():
            return
        s = max(2, int(self.props.get("blur_strength", 12)))
        crop = img.copy(src)
        w, h = crop.width(), crop.height()
        if self.props.get("blur_mode", "pixelate") == "pixelate":
            small = crop.scaled(max(1, w // s), max(1, h // s), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            out = small.scaled(w, h, Qt.IgnoreAspectRatio, Qt.FastTransformation)
        else:
            f = max(2, s // 2)
            small = crop.scaled(max(1, w // f), max(1, h // f), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            small = small.scaled(max(1, w // (f * 2)), max(1, h // (f * 2)), Qt.IgnoreAspectRatio,
                                 Qt.SmoothTransformation)
            out = small.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        p.save()
        p.setClipRect(self.rect)
        p.drawImage(self.mapFromScene(QPointF(src.topLeft())), out)
        p.restore()

    # interaction
    def hoverMoveEvent(self, e):
        h = self.handle_at(e.pos())
        self.setCursor(CURSORS[h] if h else Qt.SizeAllCursor)
        super().hoverMoveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            h = self.handle_at(e.pos())
            if h:
                self._h = h
                self._anchor = QRectF(self.rect)
                e.accept()
                return
        self._moved_from = QPointF(self.pos())
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._h:
            self.resize_to(e.pos(), e.modifiers() & Qt.ShiftModifier)
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._h:
            self._h = None
            self.commit()
            e.accept()
            return
        super().mouseReleaseEvent(e)
        if self._moved_from is not None and self.pos() != self._moved_from:
            self.commit()
        self._moved_from = None

    def resize_to(self, pos: QPointF, keep_square=False):
        a = self._anchor
        h = self._h
        x1, y1, x2, y2 = a.left(), a.top(), a.right(), a.bottom()
        if "l" in h:
            x1 = pos.x()
        if "r" in h:
            x2 = pos.x()
        if "t" in h:
            y1 = pos.y()
        if "b" in h:
            y2 = pos.y()
        if keep_square and len(h) == 2:
            side = max(abs(x2 - x1), abs(y2 - y1))
            x2 = x1 + math.copysign(side, x2 - x1 or 1) if "l" not in h else x2
            y2 = y1 + math.copysign(side, y2 - y1 or 1) if "t" not in h else y2
        self.prepareGeometryChange()
        self.rect = QRectF(QPointF(x1, y1), QPointF(x2, y2)).normalized()
        self.update()

    def to_dict(self):
        d = self.base_dict()
        d["rect"] = [self.rect.x(), self.rect.y(), self.rect.width(), self.rect.height()]
        return d

    @staticmethod
    def from_dict(d):
        it = RectItem(d["kind"], d["props"], QRectF(*d["rect"]))
        it._restore_base(d)
        return it


# =============================================================================== lines
class LineItem(AnnBase):
    def __init__(self, kind: str, props: dict, p1=QPointF(), p2=QPointF()):
        self.kind = kind          # "line" | "arrow"
        super().__init__(props)
        self.p1, self.p2 = QPointF(p1), QPointF(p2)
        self._h = None

    def head_size(self) -> float:
        return max(14.0, self.props.get("width", 4) * 4.2)

    def boundingRect(self) -> QRectF:
        return QRectF(self.p1, self.p2).normalized().adjusted(-MARGIN - self.head_size(), -MARGIN - self.head_size(),
                                                              MARGIN + self.head_size(), MARGIN + self.head_size())

    def _heads(self):
        ends = self.props.get("ends", "end" if self.kind == "arrow" else "none")
        return ends

    def _head_poly(self, tip: QPointF, frm: QPointF) -> QPolygonF:
        ln = QLineF(frm, tip)
        if ln.length() < 1:
            return QPolygonF()
        ang = math.atan2(-ln.dy(), ln.dx())
        hs = self.head_size()
        a1 = ang + math.pi - math.pi / 7
        a2 = ang + math.pi + math.pi / 7
        pa = QPointF(tip.x() + math.cos(a1) * hs, tip.y() - math.sin(a1) * hs)
        pb = QPointF(tip.x() + math.cos(a2) * hs, tip.y() - math.sin(a2) * hs)
        return QPolygonF([tip, pa, pb])

    def shape(self) -> QPainterPath:
        path = QPainterPath(self.p1)
        path.lineTo(self.p2)
        st = QPainterPathStroker()
        st.setWidth(max(self.props.get("width", 4) + 8, 14))
        out = st.createStroke(path)
        if self.isSelected():
            out.addRect(self.handle_rect(self.p1))
            out.addRect(self.handle_rect(self.p2))
        return out

    def paint(self, p: QPainter, option, widget=None):
        p.setRenderHint(QPainter.Antialiasing, True)
        color = qcolor(self.props.get("color", "#e53935"))
        w = self.props.get("width", 4)
        ends = self._heads()
        line = QLineF(self.p1, self.p2)
        if line.length() > 0:
            shrink = self.head_size() * 0.7
            a, b = QPointF(self.p1), QPointF(self.p2)
            if ends in ("end", "both") and line.length() > shrink:
                b = line.pointAt(1 - shrink / line.length())
            if ends == "both" and line.length() > shrink * 2:
                a = line.pointAt(shrink / line.length())
            p.setPen(QPen(color, w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawLine(a, b)
            p.setPen(QPen(color, 1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(color)
            if ends in ("end", "both"):
                p.drawPolygon(self._head_poly(self.p2, self.p1))
            if ends == "both":
                p.drawPolygon(self._head_poly(self.p1, self.p2))
        if self.isSelected():
            self.draw_handle(p, self.p1)
            self.draw_handle(p, self.p2)

    def handle_at(self, pos):
        if not self.isSelected():
            return None
        if self.handle_rect(self.p1).contains(pos):
            return 1
        if self.handle_rect(self.p2).contains(pos):
            return 2
        return None

    def hoverMoveEvent(self, e):
        self.setCursor(Qt.CrossCursor if self.handle_at(e.pos()) else Qt.SizeAllCursor)
        super().hoverMoveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            h = self.handle_at(e.pos())
            if h:
                self._h = h
                e.accept()
                return
        self._moved_from = QPointF(self.pos())
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._h:
            self.prepareGeometryChange()
            pt = QPointF(e.pos())
            if e.modifiers() & Qt.ShiftModifier:
                pt = snap_angle(self.p2 if self._h == 1 else self.p1, pt)
            if self._h == 1:
                self.p1 = pt
            else:
                self.p2 = pt
            self.update()
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._h:
            self._h = None
            self.commit()
            e.accept()
            return
        super().mouseReleaseEvent(e)
        if self._moved_from is not None and self.pos() != self._moved_from:
            self.commit()
        self._moved_from = None

    def to_dict(self):
        d = self.base_dict()
        d["p1"] = [self.p1.x(), self.p1.y()]
        d["p2"] = [self.p2.x(), self.p2.y()]
        return d

    @staticmethod
    def from_dict(d):
        it = LineItem(d["kind"], d["props"], QPointF(*d["p1"]), QPointF(*d["p2"]))
        it._restore_base(d)
        return it


def snap_angle(origin: QPointF, pt: QPointF) -> QPointF:
    dx, dy = pt.x() - origin.x(), pt.y() - origin.y()
    ang = round(math.atan2(dy, dx) / (math.pi / 4)) * (math.pi / 4)
    ln = math.hypot(dx, dy)
    return QPointF(origin.x() + math.cos(ang) * ln, origin.y() + math.sin(ang) * ln)


# =============================================================================== freehand
class PathItem(AnnBase):
    def __init__(self, kind: str, props: dict, pts=None):
        self.kind = kind           # "pen" | "marker"
        super().__init__(props)
        self.pts = [QPointF(p) for p in (pts or [])]
        self._path = QPainterPath()
        self._rebuild()

    def add_point(self, pt: QPointF):
        self.prepareGeometryChange()
        self.pts.append(QPointF(pt))
        self._rebuild()
        self.update()

    def _rebuild(self):
        path = QPainterPath()
        pts = self.pts
        if pts:
            path.moveTo(pts[0])
            if len(pts) == 1:
                path.lineTo(pts[0] + QPointF(0.01, 0))
            for i in range(1, len(pts) - 1):
                mid = (pts[i] + pts[i + 1]) / 2
                path.quadTo(pts[i], mid)
            if len(pts) > 1:
                path.lineTo(pts[-1])
        self._path = path

    def boundingRect(self):
        w = self.props.get("width", 4)
        return self._path.boundingRect().adjusted(-w - 10, -w - 10, w + 10, w + 10)

    def shape(self):
        st = QPainterPathStroker()
        st.setWidth(max(self.props.get("width", 4) + 6, 12))
        return st.createStroke(self._path)

    def paint(self, p: QPainter, option, widget=None):
        p.setRenderHint(QPainter.Antialiasing, True)
        c = qcolor(self.props.get("color", "#e53935"))
        w = self.props.get("width", 4)
        if self.kind == "marker":
            c.setAlpha(255)
            p.setCompositionMode(QPainter.CompositionMode_Multiply)
            pen = QPen(c, w * 3, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin)
        else:
            pen = QPen(c, w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(self._path)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        if self.isSelected():
            z = zoom_of(self)
            p.setPen(QPen(QColor("#1565c0"), 1 / z, Qt.DashLine))
            p.drawRect(self._path.boundingRect())

    def mousePressEvent(self, e):
        self._moved_from = QPointF(self.pos())
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if self._moved_from is not None and self.pos() != self._moved_from:
            self.commit()
        self._moved_from = None

    def to_dict(self):
        d = self.base_dict()
        d["pts"] = [[p.x(), p.y()] for p in self.pts]
        return d

    @staticmethod
    def from_dict(d):
        it = PathItem(d["kind"], d["props"], [QPointF(*p) for p in d["pts"]])
        it._restore_base(d)
        return it


# =============================================================================== text
class TextItem(QGraphicsTextItem):
    kind = "text"

    def __init__(self, props: dict, text: str = ""):
        super().__init__(text)
        self.props = dict(props)
        self.setFlags(QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemIsMovable)
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        self._moved_from = None
        self._text_at_edit = text
        self.apply_effects()

    def apply_effects(self):
        f = QFont("Segoe UI")
        f.setPixelSize(int(self.props.get("font_size", 28)))
        f.setBold(bool(self.props.get("bold", True)))
        self.setFont(f)
        self.setDefaultTextColor(qcolor(self.props.get("color", "#e53935")))
        self.setOpacity(max(0.05, min(1.0, self.props.get("opacity", 100) / 100.0)))
        if self.props.get("shadow"):
            if not isinstance(self.graphicsEffect(), QGraphicsDropShadowEffect):
                eff = QGraphicsDropShadowEffect()
                eff.setBlurRadius(10)
                eff.setOffset(2, 3)
                eff.setColor(QColor(0, 0, 0, 160))
                self.setGraphicsEffect(eff)
        elif self.graphicsEffect() is not None:
            self.setGraphicsEffect(None)
        self.update()

    def set_props(self, **kw):
        self.prepareGeometryChange()
        self.props.update(kw)
        self.apply_effects()

    def commit(self):
        sc = self.scene()
        if sc is not None and hasattr(sc, "commit"):
            sc.commit()

    def start_edit(self):
        self._text_at_edit = self.toPlainText()
        self.setTextInteractionFlags(Qt.TextEditorInteraction)
        self.setFocus(Qt.MouseFocusReason)
        cur = self.textCursor()
        cur.movePosition(cur.MoveOperation.End)
        self.setTextCursor(cur)

    def editing(self) -> bool:
        return bool(self.textInteractionFlags() & Qt.TextEditable)

    def mouseDoubleClickEvent(self, e):
        if not self.editing():
            self.start_edit()
        super().mouseDoubleClickEvent(e)

    def focusOutEvent(self, e):
        was = self.editing()
        super().focusOutEvent(e)
        if not was:
            return
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        cur = self.textCursor()
        cur.clearSelection()
        self.setTextCursor(cur)
        sc = self.scene()
        if not self.toPlainText().strip():
            if sc:
                sc.removeItem(self)
                sc.commit()
        elif self.toPlainText() != self._text_at_edit:
            self.commit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.clearFocus()
            return
        super().keyPressEvent(e)

    def mousePressEvent(self, e):
        self._moved_from = QPointF(self.pos())
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if self._moved_from is not None and self.pos() != self._moved_from and not self.editing():
            self.commit()
        self._moved_from = None

    def paint(self, p: QPainter, option, widget=None):
        if self.props.get("fill_on"):
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(Qt.NoPen)
            p.setBrush(qcolor(self.props.get("fill", "#ffeb3b")))
            p.drawRoundedRect(self.boundingRect(), 6, 6)
        selected = bool(option.state & QStyle.State_Selected)
        try:
            option.state &= ~QStyle.State_Selected
            option.state &= ~QStyle.State_HasFocus
        except Exception:
            pass
        super().paint(p, option, widget)
        if selected:
            z = zoom_of(self)
            p.setPen(QPen(QColor("#1565c0"), 1 / z, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(self.boundingRect())

    def to_dict(self):
        return {"kind": "text", "props": dict(self.props), "pos": [self.pos().x(), self.pos().y()],
                "z": self.zValue(), "text": self.toPlainText()}

    @staticmethod
    def from_dict(d):
        it = TextItem(d["props"], d.get("text", ""))
        it.setPos(*d.get("pos", (0, 0)))
        it.setZValue(d.get("z", 0))
        return it


def item_from_dict(d: dict):
    k = d["kind"]
    if k in RECT_KINDS:
        return RectItem.from_dict(d)
    if k in ("line", "arrow"):
        return LineItem.from_dict(d)
    if k in ("pen", "marker"):
        return PathItem.from_dict(d)
    if k == "text":
        return TextItem.from_dict(d)
    raise ValueError(k)


ANN_TYPES = (AnnBase, TextItem)
