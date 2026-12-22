"""Annotation items (rectangles, arrows, text, blur ...) for the editor scene."""
import base64
import math

from . import brushes
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRect, Qt, QRectF, QPointF, QLineF
from PySide6.QtGui import (QBrush, QColor, QFont, QPainter, QPainterPath, QPainterPathStroker,
                           QPen, QPolygonF, QImage, QTransform)
from PySide6.QtWidgets import (QGraphicsDropShadowEffect, QGraphicsItem, QGraphicsTextItem, QStyle)

HANDLE_PX = 9.0       # on-screen handle size
MARGIN = 40.0         # generous bounding-rect margin so handles never clip
RECT_KINDS = ("rect", "ellipse", "highlight", "redact", "blur", "step", "magnify")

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
        d = {"kind": self.kind, "props": dict(self.props), "pos": [self.pos().x(), self.pos().y()],
             "z": self.zValue()}
        t = self.transform()
        if not t.isIdentity():
            d["xf"] = [t.m11(), t.m12(), t.m21(), t.m22(), t.dx(), t.dy()]
        return d

    def _restore_base(self, d: dict):
        self.setPos(*d.get("pos", (0, 0)))
        self.setZValue(d.get("z", 0))
        if d.get("xf"):
            self.setTransform(QTransform(*d["xf"]))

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
        r = self.rect.adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN)
        if self.kind == "magnify":
            r = r.united(self.lens_rect().adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN))
        return r

    def lens_rect(self) -> QRectF:
        """Where the enlarged copy is drawn: beside the marked area, on the side that has room inside the picture."""
        z = float(self.props.get("zoom", 2.5))
        r = self.rect.normalized()
        w, h = max(8.0, r.width() * z), max(8.0, r.height() * z)
        gap = 24.0
        img = getattr(self.scene(), "base_image", None) if self.scene() else None
        W = img.width() if img is not None else 1e9
        H = img.height() if img is not None else 1e9
        cands = [QRectF(r.right() + gap, r.top(), w, h), QRectF(r.left() - gap - w, r.top(), w, h),
                 QRectF(r.left(), r.bottom() + gap, w, h), QRectF(r.left(), r.top() - gap - h, w, h)]
        for c in cands:
            if c.left() >= 0 and c.top() >= 0 and c.right() <= W and c.bottom() <= H:
                return c
        c = cands[0]
        return c.translated(min(0, W - c.right()), min(0, H - c.bottom()))

    def _paint_magnify(self, p: QPainter):
        sc = self.scene()
        img: QImage = getattr(sc, "base_image", None)
        r = self.rect.normalized()
        color = qcolor(self.props.get("color", "#e53935"))
        w = self.props.get("width", 4)
        lens = self.lens_rect()
        p.setPen(QPen(color, max(1, w * 0.6), Qt.DashLine)); p.setBrush(Qt.NoBrush)
        if lens.left() >= r.right():
            p.drawLine(r.topRight(), lens.topLeft()); p.drawLine(r.bottomRight(), lens.bottomLeft())
        elif lens.right() <= r.left():
            p.drawLine(r.topLeft(), lens.topRight()); p.drawLine(r.bottomLeft(), lens.bottomRight())
        elif lens.top() >= r.bottom():
            p.drawLine(r.bottomLeft(), lens.topLeft()); p.drawLine(r.bottomRight(), lens.topRight())
        else:
            p.drawLine(r.topLeft(), lens.bottomLeft()); p.drawLine(r.topRight(), lens.bottomRight())
        if img is not None:
            src = self.mapRectToScene(r).toAlignedRect().intersected(img.rect())
            if not src.isEmpty():
                p.save()
                p.setRenderHint(QPainter.SmoothPixmapTransform, True)
                p.drawImage(lens, picture_part(sc, src, self))
                p.restore()
        p.setPen(QPen(color, w)); p.setBrush(Qt.NoBrush)
        p.drawRect(lens)
        p.drawRect(r)

    def _outline_only(self) -> bool:
        return self.kind in ("rect", "ellipse") and not self.props.get("fill_on")

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        if self.kind in ("ellipse", "step"):
            path.addEllipse(self.rect)
        else:
            path.addRect(self.rect)
        if self.kind == "magnify":
            path.addRect(self.lens_rect())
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
        elif k == "magnify":
            self._paint_magnify(p)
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
        crop = picture_part(sc, src, self)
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


# =============================================================================== pasted pictures
def image_to_b64(img: QImage) -> str:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return base64.b64encode(bytes(ba)).decode("ascii")


def image_from_b64(s: str) -> QImage:
    img = QImage()
    img.loadFromData(base64.b64decode(s), "PNG")
    return img


def json_dict(d: dict) -> dict:
    """An item dictionary that can be written as JSON (undo steps hold the picture itself, which is shared, not copied)."""
    if isinstance(d.get("image"), QImage):
        d = dict(d, image=image_to_b64(d["image"]))
    return d


class ImageItem(RectItem):
    """A picture placed on top of the picture. Size, rotation and mirroring are handled by the frame in objxform.py;
    rect always has the picture's own size, so "Reset rotation / size" gives back the original."""

    def __init__(self, image: QImage, props: dict | None = None, rect: QRectF | None = None):
        fmt = QImage.Format_ARGB32_Premultiplied if image.hasAlphaChannel() else QImage.Format_RGB32
        self.image = image if image.format() == fmt else image.convertToFormat(fmt)
        if self.image.devicePixelRatio() != 1.0:
            self.image = self.image.copy()
            self.image.setDevicePixelRatio(1.0)
        self._small = []                      # the picture in 1/2, 1/4 ... size, made when it is shown that small
        super().__init__("image", props or {}, rect or QRectF(0, 0, self.image.width(), self.image.height()))

    def handles(self) -> dict:
        return {}                             # the transform frame has all the handles

    def boundingRect(self) -> QRectF:
        return self.rect.adjusted(-1, -1, 1, 1)

    def _level(self, scale: float) -> QImage:
        """Shrinking a lot in one step makes text jagged, so start from a copy that is at most twice as large."""
        img, n = self.image, 0
        while scale < 0.5 and img.width() > 1 and img.height() > 1:
            if n == len(self._small):
                self._small.append(img.scaled(max(1, img.width() // 2), max(1, img.height() // 2), Qt.IgnoreAspectRatio,
                                              Qt.SmoothTransformation))
            img, n, scale = self._small[n], n + 1, scale * 2
        return img

    def paint(self, p: QPainter, option=None, widget=None):
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform, True)
        t = p.worldTransform()
        k = self.rect.width() / max(1, self.image.width())
        scale = max(math.hypot(t.m11(), t.m12()), math.hypot(t.m21(), t.m22())) * k
        img = self._level(scale)
        p.drawImage(self.rect, img, QRectF(img.rect()))

    def to_dict(self):
        d = super().to_dict()
        d["image"] = self.image
        return d

    @staticmethod
    def from_dict(d):
        img = d["image"]
        it = ImageItem(img if isinstance(img, QImage) else image_from_b64(img), d["props"], QRectF(*d["rect"]))
        it._restore_base(d)
        return it


def picture_part(scene, src: QRect, below=None) -> QImage:
    """Part of the picture with the pasted pictures on it, but without other objects. below = only what lies under that item."""
    out = scene.base_image.copy(src)
    imgs = [i for i in scene.items() if isinstance(i, ImageItem) and i.isVisible()
            and (below is None or i.zValue() < below.zValue()) and i.mapRectToScene(i.rect).intersects(QRectF(src))]
    if not imgs:
        return out
    if out.format() not in (QImage.Format_RGB32, QImage.Format_ARGB32_Premultiplied):
        out = out.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    p = QPainter(out)
    for it in sorted(imgs, key=lambda i: i.zValue()):
        p.setTransform(it.sceneTransform() * QTransform.fromTranslate(-src.x(), -src.y()))
        p.setOpacity(it.opacity())
        it.paint(p)
    p.end()
    return out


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
        self.kind = kind           # "pen" | "marker"  (the look comes from props["brush"], see brushes.py)
        super().__init__(props)
        self.pts = [QPointF(p) for p in (pts or [])]
        self._path = QPainterPath()
        self._stamper = None
        self._rebuild()

    def brush(self) -> str:
        return brushes.brush_of(self.props, self.kind)

    def set_props(self, **kw):
        super().set_props(**kw)
        self._rebuild()

    def add_point(self, pt: QPointF):
        self.prepareGeometryChange()
        self.pts.append(QPointF(pt))
        if self._stamper is not None:               # textured brush: only the new stamps, cheap for long strokes
            self._stamper.add(pt)
            if self._path.elementCount() == 0:
                self._path.moveTo(pt)
            self._path.lineTo(pt)
        else:
            self._rebuild()
        self.update()

    def _rebuild(self, path_only=False):
        if not path_only:
            b = self.brush()
            if brushes.BRUSHES[b]["mode"] == "stamp":
                self._stamper = brushes.Stamper(b, self.props.get("width", 4))
                for q in self.pts:
                    self._stamper.add(q)
            else:
                self._stamper = None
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
        m = brushes.margin(self.brush(), self.props.get("width", 4)) + 4
        return self._path.boundingRect().adjusted(-m, -m, m, m)

    def shape(self):
        st = QPainterPathStroker()
        b = brushes.info(self.brush(), self.kind)
        st.setWidth(max(self.props.get("width", 4) * max(b.get("wmul", 1), b.get("size", 1)) + 6, 12))
        return st.createStroke(self._path)

    def paint(self, p: QPainter, option, widget=None):
        p.setRenderHint(QPainter.Antialiasing, True)
        c = qcolor(self.props.get("color", "#e53935"))
        w = self.props.get("width", 4)
        if self._stamper is not None:
            brushes.draw_stamps(p, self._stamper, self.brush(), c)
        else:
            brushes.paint_solid(p, self._path, self.brush(), c, w)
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
        d = {"kind": "text", "props": dict(self.props), "pos": [self.pos().x(), self.pos().y()],
             "z": self.zValue(), "text": self.toPlainText()}
        t = self.transform()
        if not t.isIdentity():
            d["xf"] = [t.m11(), t.m12(), t.m21(), t.m22(), t.dx(), t.dy()]
        return d

    @staticmethod
    def from_dict(d):
        it = TextItem(d["props"], d.get("text", ""))
        it.setPos(*d.get("pos", (0, 0)))
        it.setZValue(d.get("z", 0))
        if d.get("xf"):
            it.setTransform(QTransform(*d["xf"]))
        return it


# =============================================================================== speech bubble
class BubbleItem(RectItem):
    """Speech bubble: rounded box with a pointer ("tail") and editable text."""

    def __init__(self, props: dict, rect: QRectF | None = None, tail: QPointF | None = None):
        props = dict(props)
        props.setdefault("text", "Text")
        super().__init__("bubble", props, rect)
        self.tail = QPointF(tail) if tail is not None else None

    def tail_pt(self) -> QPointF:
        if self.tail is not None:
            return self.tail
        r = self.rect
        return QPointF(r.left() + r.width() * 0.28, r.bottom() + max(26.0, r.height() * 0.45))

    def handles(self) -> dict:
        h = super().handles()
        h["tail"] = self.tail_pt()
        return h

    def boundingRect(self) -> QRectF:
        return self.rect.united(QRectF(self.tail_pt(), self.tail_pt())).adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN)

    def outline_path(self) -> QPainterPath:
        r = self.rect
        rad = max(4.0, min(r.width(), r.height()) * 0.22, 0) if min(r.width(), r.height()) > 8 else 2.0
        body = QPainterPath()
        body.addRoundedRect(r, rad, rad)
        t = self.tail_pt()
        if r.contains(t):
            return body
        c = r.center()
        dx, dy = t.x() - c.x(), t.y() - c.y()
        horizontal = abs(dx) / max(r.width(), 1) > abs(dy) / max(r.height(), 1)
        tri = QPolygonF()
        if horizontal:
            x = r.right() if dx > 0 else r.left()
            span = min(r.height() * 0.5, 36.0)
            yc = min(max(t.y(), r.top() + rad + span / 2), r.bottom() - rad - span / 2) if r.height() > rad * 2 + span else c.y()
            ix = -2.0 if dx > 0 else 2.0
            tri << QPointF(x + ix, yc - span / 2) << t << QPointF(x + ix, yc + span / 2)
        else:
            y = r.bottom() if dy > 0 else r.top()
            span = min(r.width() * 0.5, 36.0)
            xc = min(max(t.x(), r.left() + rad + span / 2), r.right() - rad - span / 2) if r.width() > rad * 2 + span else c.x()
            iy = -2.0 if dy > 0 else 2.0
            tri << QPointF(xc - span / 2, y + iy) << t << QPointF(xc + span / 2, y + iy)
        tp = QPainterPath()
        tp.addPolygon(tri)
        tp.closeSubpath()
        return body.united(tp)

    def shape(self) -> QPainterPath:
        path = self.outline_path()
        if self.isSelected():
            for pt in self.handles().values():
                path.addRect(self.handle_rect(pt))
        return path

    def paint(self, p: QPainter, option, widget=None):
        p.setRenderHint(QPainter.Antialiasing, True)
        w = self.props.get("width", 4)
        fill = qcolor(self.props.get("fill", "#ffffff"), 255)
        outline = qcolor(self.props.get("color", "#e53935"))
        path = self.outline_path()
        p.setBrush(fill)
        p.setPen(QPen(outline, max(1, min(w, 8)), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        f = QFont("Segoe UI")
        f.setPixelSize(int(self.props.get("font_size", 28) * 0.8) or 12)
        f.setBold(bool(self.props.get("bold", True)))
        p.setFont(f)
        p.setPen(QColor("#111111") if fill.lightness() > 140 else QColor("#ffffff"))
        pad = 8
        p.drawText(self.rect.adjusted(pad, pad, -pad, -pad), Qt.AlignCenter | Qt.TextWordWrap,
                   self.props.get("text", ""))
        if self.isSelected():
            z = zoom_of(self)
            p.setPen(QPen(QColor("#1565c0"), 1.0 / z, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(self.rect)
            for name, pt in self.handles().items():
                if name == "tail":
                    s = HANDLE_PX / z
                    p.setPen(QPen(QColor("#1565c0"), 1.2 / z)); p.setBrush(QColor("#ffeb3b"))
                    p.drawEllipse(QRectF(pt.x() - s / 2, pt.y() - s / 2, s, s))
                else:
                    self.draw_handle(p, pt)

    def hoverMoveEvent(self, e):
        h = self.handle_at(e.pos())
        self.setCursor(Qt.PointingHandCursor if h == "tail" else (CURSORS[h] if h else Qt.SizeAllCursor))
        QGraphicsItem.hoverMoveEvent(self, e)

    def resize_to(self, pos: QPointF, keep_square=False):
        if self._h == "tail":
            self.prepareGeometryChange()
            self.tail = QPointF(pos)
            self.update()
            return
        super().resize_to(pos, keep_square)

    def mouseDoubleClickEvent(self, e):
        from PySide6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getMultiLineText(None, "Speech bubble", "Text:", self.props.get("text", ""))
        if ok:
            self.set_props(text=text)
            self.commit()
        e.accept()

    def to_dict(self):
        d = super().to_dict()
        d["tail"] = None if self.tail is None else [self.tail.x(), self.tail.y()]
        return d

    @staticmethod
    def from_dict(d):
        t = d.get("tail")
        it = BubbleItem(d["props"], QRectF(*d["rect"]), QPointF(*t) if t else None)
        it._restore_base(d)
        return it


# =============================================================================== polygon / curve
class PolyItem(AnnBase):
    """Click-by-click shapes: 'curve' (smooth open line through the points) and 'polygon' (closed, optional fill)."""

    def __init__(self, kind: str, props: dict, pts=None):
        self.kind = kind
        super().__init__(props)
        self.pts = [QPointF(p) for p in (pts or [])]
        self.building = False
        self._drag = None
        self._path = QPainterPath()
        self._rebuild()

    def _rebuild(self):
        pts = self.pts
        path = QPainterPath()
        if pts:
            path.moveTo(pts[0])
            if self.kind == "curve" and len(pts) > 2:
                for i in range(len(pts) - 1):
                    p0 = pts[i - 1] if i > 0 else pts[i]
                    p1, p2 = pts[i], pts[i + 1]
                    p3 = pts[i + 2] if i + 2 < len(pts) else pts[i + 1]
                    path.cubicTo(p1 + (p2 - p0) / 6, p2 - (p3 - p1) / 6, p2)
            else:
                for q in pts[1:]:
                    path.lineTo(q)
                if self.kind == "polygon" and len(pts) > 2 and not self.building:
                    path.closeSubpath()
        self._path = path

    def set_points(self, pts):
        self.prepareGeometryChange()
        self.pts = [QPointF(p) for p in pts]
        self._rebuild()
        self.update()

    def _filled(self):
        return self.kind == "polygon" and self.props.get("fill_on") and not self.building

    def boundingRect(self):
        m = self.props.get("width", 4) + 14 + HANDLE_PX
        return self._path.boundingRect().adjusted(-m, -m, m, m)

    def shape(self):
        st = QPainterPathStroker()
        st.setWidth(max(self.props.get("width", 4) + 6, 12))
        path = st.createStroke(self._path)
        if self._filled():
            path = path.united(self._path)
        if self.isSelected() and not self.building:
            for pt in self.pts:
                path.addRect(self.handle_rect(pt))
        return path

    def handle_at(self, pos):
        if not self.isSelected() or self.building:
            return None
        for i, pt in enumerate(self.pts):
            if self.handle_rect(pt).contains(pos):
                return i
        return None

    def paint(self, p: QPainter, option, widget=None):
        p.setRenderHint(QPainter.Antialiasing, True)
        c = qcolor(self.props.get("color", "#e53935"))
        w = self.props.get("width", 4)
        p.setPen(QPen(c, w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(QBrush(qcolor(self.props.get("fill", "#ffeb3b"), 255)) if self._filled() else Qt.NoBrush)
        p.drawPath(self._path)
        if self.building and self.kind == "polygon" and len(self.pts) > 2:
            p.setPen(QPen(c, max(1.0, w / 2), Qt.DashLine))
            p.drawLine(self.pts[-1], self.pts[0])
        if self.isSelected() and not self.building:
            z = zoom_of(self)
            p.setPen(QPen(QColor("#1565c0"), 1 / z, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(self._path.boundingRect())
            for pt in self.pts:
                self.draw_handle(p, pt)

    def hoverMoveEvent(self, e):
        self.setCursor(Qt.PointingHandCursor if self.handle_at(e.pos()) is not None else Qt.SizeAllCursor)
        super().hoverMoveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            h = self.handle_at(e.pos())
            if h is not None:
                self._drag = h
                e.accept()
                return
        self._moved_from = QPointF(self.pos())
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.prepareGeometryChange()
            self.pts[self._drag] = QPointF(e.pos())
            self._rebuild()
            self.update()
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.commit()
            e.accept()
            return
        super().mouseReleaseEvent(e)
        if self._moved_from is not None and self.pos() != self._moved_from:
            self.commit()
        self._moved_from = None

    def to_dict(self):
        d = self.base_dict()
        d["pts"] = [[q.x(), q.y()] for q in self.pts]
        return d

    @staticmethod
    def from_dict(d):
        it = PolyItem(d["kind"], d["props"], [QPointF(*q) for q in d["pts"]])
        it._restore_base(d)
        return it


# =============================================================================== spotlight
class SpotlightItem(RectItem):
    """Darkens everything except the rectangle (or oval) - draws attention to one area."""

    def __init__(self, props: dict, rect: QRectF | None = None):
        super().__init__("spotlight", props, rect)

    def _full(self) -> QRectF:
        sc = self.scene()
        return self.mapRectFromScene(sc.sceneRect()) if sc is not None else self.rect

    def boundingRect(self) -> QRectF:
        return self._full().united(self.rect).adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.rect)
        if self.isSelected():
            for pt in self.handles().values():
                path.addRect(self.handle_rect(pt))
        return path

    def hole(self) -> QPainterPath:
        hole = QPainterPath()
        if self.props.get("oval"):
            hole.addEllipse(self.rect)
        else:
            r = min(14.0, self.rect.width() / 4, self.rect.height() / 4)
            hole.addRoundedRect(self.rect, r, r)
        return hole

    def paint(self, p: QPainter, option, widget=None):
        p.setRenderHint(QPainter.Antialiasing, True)
        outer = QPainterPath()
        outer.addRect(self._full())
        p.fillPath(outer.subtracted(self.hole()), QColor(0, 0, 0, 200))
        if self.isSelected():
            z = zoom_of(self)
            p.setPen(QPen(QColor("#1565c0"), 1.0 / z, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(self.rect)
            for pt in self.handles().values():
                self.draw_handle(p, pt)

    @staticmethod
    def from_dict(d):
        it = SpotlightItem(d["props"], QRectF(*d["rect"]))
        it._restore_base(d)
        return it


def item_from_dict(d: dict):
    k = d["kind"]
    if k == "image":
        return ImageItem.from_dict(d)
    if k == "spotlight":
        return SpotlightItem.from_dict(d)
    if k in ("curve", "polygon"):
        return PolyItem.from_dict(d)
    if k == "bubble":
        return BubbleItem.from_dict(d)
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
