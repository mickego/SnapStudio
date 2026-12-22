"""Editor canvas: scene (tools, undo snapshots), view (zoom/pan) and the per-image tab."""
import math
import os

from PySide6.QtCore import QPointF, QRectF, Qt, Signal, QRect, QTimer

SNAP = {"on": False}               # "Straighten drawn shapes" setting, set by the main window
from PySide6.QtGui import (QColor, QImage, QKeySequence, QPainter, QPen, QPixmap, QBrush, QPainterPath, QTransform)
from PySide6.QtWidgets import (QGraphicsPixmapItem, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel,
                               QPushButton, QSpinBox, QVBoxLayout, QWidget, QApplication)

from . import imaging
from . import selection as selmod
from .items import (AnnBase, BubbleItem, ImageItem, LineItem, PathItem, PolyItem, RectItem, SpotlightItem, TextItem, item_from_dict,
                    picture_part, snap_angle, HANDLE_PX)

RECT_TOOLS = ("rect", "ellipse", "highlight", "redact", "blur", "magnify")
SPOT_TOOLS = ("spotlight", "spotlight_oval")
HISTORY_LIMIT = 80


class CropItem(RectItem):
    """Transient crop / OCR-area rectangle (never serialised)."""

    def __init__(self, rect: QRectF, mode="crop"):
        super().__init__("crop", {}, rect)
        self.mode = mode
        self.setFlag(RectItem.ItemIsMovable, False)
        self.setFlag(RectItem.ItemIsSelectable, False)
        self.setZValue(1e6)
        self.on_change = None
        self._drag = None

    def handle_at(self, pos):
        if self.mode != "crop":
            return None
        for name, pt in self.handles().items():
            if self.handle_rect(pt).contains(pos):
                return name
        return None

    def shape(self):
        path = QPainterPath()
        path.addRect(self.rect)
        if self.mode == "crop":
            for pt in self.handles().values():
                path.addRect(self.handle_rect(pt))
        return path

    def paint(self, p, option, widget=None):
        z = max(getattr(self.scene(), "zoom", 1.0), 0.02)
        full = self.scene().sceneRect()
        if self.mode == "crop":
            dim = QPainterPath()
            dim.addRect(full)
            inner = QPainterPath()
            inner.addRect(self.rect)
            p.fillPath(dim.subtracted(inner), QColor(0, 0, 0, 130))
            p.setPen(QPen(QColor("#ffffff"), 1.4 / z, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(self.rect)
            # rule-of-thirds guides
            p.setPen(QPen(QColor(255, 255, 255, 70), 1 / z))
            r = self.rect
            for i in (1, 2):
                p.drawLine(QPointF(r.left() + r.width() * i / 3, r.top()), QPointF(r.left() + r.width() * i / 3, r.bottom()))
                p.drawLine(QPointF(r.left(), r.top() + r.height() * i / 3), QPointF(r.right(), r.top() + r.height() * i / 3))
            for pt in self.handles().values():
                self.draw_handle(p, pt)
        else:
            p.setPen(QPen(QColor("#29b6f6"), 2 / z, Qt.DashLine))
            p.setBrush(QColor(41, 182, 246, 45))
            p.drawRect(self.rect)

    def resize_to(self, pos, keep_square=False):
        full = self.scene().sceneRect()
        pos = QPointF(min(max(pos.x(), full.left()), full.right()), min(max(pos.y(), full.top()), full.bottom()))
        super().resize_to(pos, False)
        self._changed()

    def _changed(self):
        if self.on_change:
            self.on_change(self.rect)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.mode == "crop":
            h = self.handle_at(e.pos())
            if h:
                self._h, self._anchor = h, QRectF(self.rect)
            else:
                self._drag = (e.pos(), QRectF(self.rect))
            e.accept()

    def mouseMoveEvent(self, e):
        if self._h:
            self.resize_to(e.pos())
        elif self._drag:
            d = e.pos() - self._drag[0]
            r = self._drag[1].translated(d)
            full = self.scene().sceneRect()
            dx = max(full.left() - r.left(), min(0, full.right() - r.right())) if True else 0
            r.translate(dx if r.left() < full.left() else (full.right() - r.right() if r.right() > full.right() else 0), 0)
            if r.top() < full.top():
                r.translate(0, full.top() - r.top())
            if r.bottom() > full.bottom():
                r.translate(0, full.bottom() - r.bottom())
            self.prepareGeometryChange()
            self.rect = r
            self.update()
            self._changed()
        e.accept()

    def mouseReleaseEvent(self, e):
        self._h = None
        self._drag = None
        e.accept()

    def hoverMoveEvent(self, e):
        h = self.handle_at(e.pos())
        from .items import CURSORS
        self.setCursor(CURSORS[h] if h else Qt.SizeAllCursor)


class EditorScene(QGraphicsScene):
    committed = Signal()
    tool_finished = Signal()
    picked = Signal(QColor)
    ocr_area = Signal(QRectF)
    crop_changed = Signal(QRectF)
    pos_changed = Signal(QPointF)
    area_changed = Signal()            # the marquee selection changed (made, changed or cleared)

    def __init__(self, image: QImage):
        super().__init__()
        self.base_image = image
        self.base_item = QGraphicsPixmapItem()
        self.base_item.setZValue(-1000)
        self.base_item.setTransformationMode(Qt.SmoothTransformation)
        self.addItem(self.base_item)
        self.zoom = 1.0
        self.tool = "select"
        self.props: dict = {}
        self.step = 1
        self.sticky = False
        self._z = 1.0
        self._creating = None
        self._poly = None
        self._erasing = False
        self._erased = False
        self._snapped = False
        self._snap_timer = QTimer(self)
        self._snap_timer.setSingleShot(True)
        self._snap_timer.setInterval(650)
        self._snap_timer.timeout.connect(self.snap_current)
        self._start = QPointF()
        self.crop_item: CropItem | None = None
        self.overlays = []                 # helper items on the canvas that are left out when the picture is rendered
        self.sel = selmod.SelectionItem(image.width(), image.height())
        self.addItem(self.sel)
        self._sel = None                   # marquee being drawn: {"shape", "op", "start", "pts"}
        self._smart = None                 # SmartGrab for the current base image
        self._smart_img = None
        self._pic = None                   # (key, picture with the pasted pictures)
        self.smart_level = 1
        self._smart_pos = None
        self._last_wand = None             # (x, y, op, mask before) - re-run when the tolerance changes
        self.set_base(image)
        from .objxform import TransformBox
        self.xbox = TransformBox(self)
        self.addItem(self.xbox)
        self.selectionChanged.connect(self.xbox.refresh)
        self.changed.connect(lambda *_: self.xbox.refresh())

    # ---- base image ----
    def set_base(self, img: QImage):
        self.base_image = img
        self.base_item.setPixmap(QPixmap.fromImage(img))
        self.setSceneRect(0, 0, img.width(), img.height())
        sel = getattr(self, "sel", None)
        if sel is not None and (sel.w, sel.h) != (img.width(), img.height()):
            had = sel.has()
            sel.resize(img.width(), img.height())
            self._last_wand = None
            if had:
                self.area_changed.emit()
        for it in self.ann_items():
            it.update()

    def commit(self):
        self.committed.emit()

    # ---- items ----
    def ann_items(self) -> list:
        items = [i for i in self.items() if isinstance(i, (AnnBase, TextItem)) and not isinstance(i, CropItem)]
        return sorted(items, key=lambda i: i.zValue())

    def next_z(self) -> float:
        self._z += 1
        return self._z

    def snapshot(self) -> dict:
        return {"img": self.base_image, "step": self.step, "items": [i.to_dict() for i in self.ann_items()]}

    def restore(self, snap: dict):
        self.clear_crop()
        for it in list(self.ann_items()):
            self.removeItem(it)
        self.set_base(snap["img"])
        self.step = snap["step"]
        for d in snap["items"]:
            it = item_from_dict(d)
            self.addItem(it)
            self._z = max(self._z, it.zValue())
        self.update()

    def picture(self) -> QImage:
        """The picture including pasted pictures, without text, arrows and other objects."""
        imgs = [i for i in self.ann_items() if isinstance(i, ImageItem) and i.isVisible()]
        if not imgs:
            return self.base_image
        key = (self.base_image.cacheKey(), [(i.image.cacheKey(), i.opacity(), i.sceneTransform()) for i in imgs])
        if self._pic is None or self._pic[0] != key:
            self._pic = (key, picture_part(self, self.base_image.rect()))
        return self._pic[1]

    def add_picture(self, img: QImage, center: QPointF | None = None) -> ImageItem:
        """Puts a picture on top as an object; one that would cover everything is shown smaller (its own size is kept)."""
        it = ImageItem(img, {"opacity": 100, "shadow": False})
        W, H = self.sceneRect().width(), self.sceneRect().height()
        w, h = it.rect.width(), it.rect.height()
        s = min(1.0, W * 0.8 / w, H * 0.8 / h) if w > W or h > H or (w > W * 0.95 and h > H * 0.95) else 1.0
        c = QPointF(center) if center is not None else self.sceneRect().center()
        taken = [o.mapToScene(o.rect.center()) for o in self.ann_items() if isinstance(o, ImageItem)]
        while any((o - c).manhattanLength() < 2 for o in taken):       # not exactly on top of the previous one
            c += QPointF(24, 24)
        if s < 1.0:
            it.setTransform(QTransform.fromScale(s, s))
        it.setPos(round(c.x() - w * s / 2), round(c.y() - h * s / 2))
        it.setZValue(self.next_z())
        self.addItem(it)
        return it

    def remove_annotations(self):
        for it in list(self.ann_items()):
            self.removeItem(it)

    def render_image(self) -> QImage:
        sel = self.selectedItems()
        fi = self.focusItem()
        if fi:
            fi.clearFocus()
        self.clearSelection()
        crop = self.crop_item
        if crop:
            crop.hide()
        sel_vis = self.sel.isVisible()
        self.sel.hide()
        shown = [o for o in self.overlays if o.isVisible()]
        for o in shown:
            o.hide()
        w, h = self.base_image.width(), self.base_image.height()
        out = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        self.render(p, QRectF(0, 0, w, h), QRectF(0, 0, w, h))
        p.end()
        if crop:
            crop.show()
        self.sel.setVisible(sel_vis)
        for o in shown:
            o.show()
        for s in sel:
            s.setSelected(True)
        return out.convertToFormat(QImage.Format_ARGB32)

    def delete_selected(self):
        sel = [i for i in self.selectedItems() if isinstance(i, (AnnBase, TextItem))]
        if not sel:
            return
        for i in sel:
            self.removeItem(i)
        self.commit()

    def reorder(self, front: bool):
        sel = self.selectedItems()
        if not sel:
            return
        zs = [i.zValue() for i in self.ann_items()]
        for it in sel:
            it.setZValue((max(zs) + 1) if front else (min(zs) - 1))
        self.commit()

    # ---- crop ----
    def start_crop(self):
        self.clear_crop()
        r = self.sceneRect()
        inset = min(r.width(), r.height()) * 0.08
        self.crop_item = CropItem(r.adjusted(inset, inset, -inset, -inset), "crop")
        self.crop_item.on_change = self.crop_changed.emit
        self.addItem(self.crop_item)
        self.crop_changed.emit(self.crop_item.rect)

    def clear_crop(self):
        if self.crop_item is not None:
            if self.crop_item.scene() is self:
                self.removeItem(self.crop_item)
            self.crop_item = None

    # ---- tool interaction ----
    def props_for(self, tool: str) -> dict:
        p = dict(self.props)
        if tool in ("highlight", "marker"):
            p["color"] = p.get("fill", "#ffeb3b")
        elif tool == "redact":
            p["color"] = "#000000"
        return p

    def mouseDoubleClickEvent(self, e):
        if self._sel is not None and self._sel["shape"] == "lasso":
            self.finish_lasso()
            e.accept()
            return
        if self._poly is not None:
            self.finish_poly()
            e.accept()
            return
        super().mouseDoubleClickEvent(e)

    def finish_poly(self, cancel=False):
        """Ends a polygon/curve that is being clicked together (double-click / Enter / tool change)."""
        it = self._poly
        if it is None:
            return
        self._poly = None
        pts = it.pts[:-1]                       # the last point is only the moving preview
        need = 3 if it.kind == "polygon" else 2
        if cancel or len(pts) < need:
            self.removeItem(it)
            return
        it.building = False
        it.set_points(pts)
        self._finish_item(it)

    # ---- smart eraser: removes touched objects, cuts pen strokes only where you touch them
    def _erase_at(self, p: QPointF):
        r = max(6.0, float(self.props.get("width", 4)) * 2 + 4)
        for it in self.ann_items():
            if not it.isVisible() or isinstance(it, ImageItem):      # a stroke on a pasted picture must not remove the picture
                continue
            local = it.mapFromScene(p)
            if isinstance(it, PathItem):
                pts = self._dense(it.pts, r / 2)
                keep, segs, cur = False, [], []
                for q in pts:
                    if math.hypot(q.x() - local.x(), q.y() - local.y()) < r:
                        keep = True
                        if len(cur) > 1:
                            segs.append(cur)
                        cur = []
                    else:
                        cur.append(q)
                if not keep:
                    continue
                if len(cur) > 1:
                    segs.append(cur)
                d = it.to_dict()
                z = it.zValue()
                self.removeItem(it)
                for seg in segs:
                    n = PathItem(d["kind"], d["props"], seg)
                    n.setPos(*d["pos"])
                    n.setZValue(z)
                    self.addItem(n)
                self._erased = True
            else:
                hit = QRectF(local.x() - r / 2, local.y() - r / 2, r, r)
                if it.shape().intersects(hit):
                    self.removeItem(it)
                    self._erased = True

    @staticmethod
    def _dense(pts, step):
        out = []
        for i, q in enumerate(pts):
            out.append(QPointF(q))
            if i + 1 < len(pts):
                n = pts[i + 1]
                dist = math.hypot(n.x() - q.x(), n.y() - q.y())
                k = int(dist // max(step, 1))
                for j in range(1, k + 1):
                    t = j / (k + 1)
                    out.append(QPointF(q.x() + (n.x() - q.x()) * t, q.y() + (n.y() - q.y()) * t))
        return out

    # ---- marquee selection (rectangle, square, ellipse, circle, freehand, lasso, magic wand, smart grab)
    def sel_shape(self) -> str:
        return self.props.get("sel_shape", "rect")

    @staticmethod
    def _sel_op(mods) -> str:
        if mods & Qt.AltModifier:
            return "subtract"
        if mods & Qt.ShiftModifier:
            return "add"
        return "replace"

    def has_area(self) -> bool:
        return self.sel.has()

    def clear_area(self):
        self._sel = None
        self._last_wand = None
        self.sel.set_preview(None)
        if self.sel.has():
            self.sel.clear()
            self.area_changed.emit()

    def _apply_area(self, op, mask, path):
        self.sel.combine(op, mask, path)
        self.area_changed.emit()

    def _apply_area_path(self, op, path: QPainterPath):
        w, h = self.base_image.width(), self.base_image.height()
        clip = QPainterPath()
        clip.addRect(QRectF(0, 0, w, h))
        path = path.intersected(clip)
        if path.boundingRect().width() < 2 or path.boundingRect().height() < 2:
            if op == "replace":
                self.clear_area()
            return
        self._apply_area(op, selmod.path_mask(path, w, h), path)

    def _smartgrab(self):
        pic = self.picture()
        if self._smart is None or self._smart_img is not pic:
            self._smart = selmod.SmartGrab(pic)
            self._smart_img = pic
        return self._smart

    def smart_rect(self, p: QPointF):
        boxes = self._smartgrab().boxes(int(p.x()), int(p.y()), self.smart_level)
        self.smart_level = min(self.smart_level, len(boxes))
        return QRectF(boxes[self.smart_level - 1]) if boxes else None

    def smart_hover(self, p: QPointF | None = None):
        if p is None:
            p = self._smart_pos
        if p is None or not self.sceneRect().contains(p):
            self.sel.set_preview(None)
            return
        self._smart_pos = QPointF(p)
        r = self.smart_rect(p)
        path = QPainterPath()
        if r is not None:
            path.addRect(r)
        self.sel.set_preview(path if r is not None else None)

    def smart_wheel(self, up: bool):
        self.smart_level = max(1, self.smart_level + (1 if up else -1))
        self.smart_hover()

    def rerun_wand(self, tol: int):
        if self._last_wand is None:
            return
        x, y, op, before = self._last_wand
        self.sel.mask, self.sel.path = before
        if before[0] is None:
            self.sel.clear()
        rgb = selmod.qimage_rgb(self.picture())
        self._apply_area(op, selmod.wand_mask(rgb, x, y, tol), None)

    def _sel_begin(self, p: QPointF, mods):
        shape = self.sel_shape()
        if not self.sceneRect().contains(p) and shape in ("wand", "smart"):
            return
        op = self._sel_op(mods)
        self._last_wand = None
        if shape == "wand":
            x, y = int(p.x()), int(p.y())
            before = (self.sel.mask, self.sel.path)
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                rgb = selmod.qimage_rgb(self.picture())
                self._apply_area(op, selmod.wand_mask(rgb, x, y, int(self.props.get("sel_tol", 32))), None)
            finally:
                QApplication.restoreOverrideCursor()
            self._last_wand = (x, y, op, before)
            return
        if shape == "smart":
            r = self.smart_rect(p)
            if r is not None:
                path = QPainterPath()
                path.addRect(r)
                self._apply_area_path(op, path)
            return
        if shape == "lasso":
            if self._sel is None:
                self._sel = {"shape": "lasso", "op": op, "pts": [QPointF(p), QPointF(p)]}
            else:
                self._sel["pts"][-1] = QPointF(p)
                self._sel["pts"].append(QPointF(p))
            self.sel.set_preview(selmod.poly_path(self._sel["pts"], close=False))
            return
        self._sel = {"shape": shape, "op": op, "start": QPointF(p), "pts": [QPointF(p)]}

    def _sel_move(self, p: QPointF, shift=False):
        s = self._sel
        if s["shape"] == "lasso":
            pts = s["pts"]
            q = snap_angle(pts[-2], p) if shift and len(pts) > 1 else QPointF(p)
            pts[-1] = q
            self.sel.set_preview(selmod.poly_path(pts, close=False))
        elif s["shape"] == "freehand":
            s["pts"].append(QPointF(p))
            self.sel.set_preview(selmod.poly_path(s["pts"], close=False))
        else:
            self.sel.set_preview(selmod.shape_path(s["shape"], s["start"], p))

    def _sel_end(self, p: QPointF):
        s = self._sel
        if s is None or s["shape"] == "lasso":
            return
        self._sel = None
        self.sel.set_preview(None)
        if s["shape"] == "freehand":
            if len(s["pts"]) > 2:
                self._apply_area_path(s["op"], selmod.poly_path(s["pts"]))
            elif s["op"] == "replace":
                self.clear_area()
            return
        if (p - s["start"]).manhattanLength() < 3:
            if s["op"] == "replace":           # a plain click deselects
                self.clear_area()
            return
        self._apply_area_path(s["op"], selmod.shape_path(s["shape"], s["start"], p))

    def finish_lasso(self, cancel=False):
        s = self._sel
        if s is None or s["shape"] != "lasso":
            return
        self._sel = None
        self.sel.set_preview(None)
        pts = s["pts"][:-1]
        if cancel or len(pts) < 3:
            return
        self._apply_area_path(s["op"], selmod.poly_path(pts))

    def _finish_item(self, item):
        item.setSelected(True)
        self.commit()
        if not self.sticky:
            self.tool_finished.emit()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.tool == "marquee":
            self._sel_begin(e.scenePos(), e.modifiers())
            e.accept()
            return
        if e.button() == Qt.LeftButton and self.tool != "select":
            fi = self.focusItem()
            if fi:
                fi.clearFocus()
            self._begin(e.scenePos())
            e.accept()
            return
        super().mousePressEvent(e)

    def _begin(self, p: QPointF):
        t = self.tool
        self._start = QPointF(p)
        props = self.props_for(t)
        if t in RECT_TOOLS:
            it = RectItem(t, props, QRectF(p, p))
        elif t in SPOT_TOOLS:
            props["oval"] = t == "spotlight_oval"
            it = SpotlightItem(props, QRectF(p, p))
        elif t in ("curve", "polygon"):
            if self._poly is None:
                it = PolyItem(t, props, [p, QPointF(p)])
                it.building = True
                it.setZValue(self.next_z())
                self.addItem(it)
                self._poly = it
            else:
                pts = self._poly.pts
                pts[-1] = QPointF(p)
                pts.append(QPointF(p))
                self._poly.set_points(pts)
            return
        elif t == "eraser":
            self.clearSelection()
            self._erasing, self._erased = True, False
            self._erase_at(p)
            return
        elif t == "bubble":
            props["text"] = "Text"
            it = BubbleItem(props, QRectF(p, p))
        elif t == "step":
            props["number"] = self.step
            size = max(30, props.get("font_size", 28) * 1.3)
            it = RectItem("step", props, QRectF(p.x() - size / 2, p.y() - size / 2, size, size))
            it.setZValue(self.next_z())
            self.addItem(it)
            self.step += 1
            self._finish_item(it)
            return
        elif t in ("line", "arrow"):
            it = LineItem(t, props, p, p)
        elif t in ("pen", "marker"):
            props["brush"] = props.get("brush_" + t) or ("chisel" if t == "marker" else "pen")
            it = PathItem(t, props, [p])
        elif t == "text":
            it = TextItem(props, "")
            it.setPos(p)
            it.setZValue(self.next_z())
            self.addItem(it)
            it.setSelected(True)
            it.start_edit()
            if not self.sticky:
                self.tool_finished.emit()
            return
        elif t == "ocr":
            it = CropItem(QRectF(p, p), "ocr")
        elif t == "picker":
            img = self.base_image
            x, y = int(p.x()), int(p.y())
            if 0 <= x < img.width() and 0 <= y < img.height():
                self.picked.emit(self.picture().pixelColor(x, y))
            return
        else:
            return
        if not isinstance(it, CropItem):
            it.setZValue(self.next_z())
        self.addItem(it)
        self._creating = it

    def mouseMoveEvent(self, e):
        self.pos_changed.emit(e.scenePos())
        if self.tool == "marquee":
            if self._sel is not None:
                self._sel_move(e.scenePos(), bool(e.modifiers() & Qt.ShiftModifier))
            elif self.sel_shape() == "smart" and not (e.buttons() & Qt.LeftButton):
                self.smart_hover(e.scenePos())
            e.accept()
            return
        it = self._creating
        if self._erasing:
            self._erase_at(e.scenePos())
            e.accept()
            return
        if self._poly is not None:
            pts = self._poly.pts
            q = e.scenePos()
            if e.modifiers() & Qt.ShiftModifier and len(pts) > 1:
                q = snap_angle(pts[-2], q)
            pts[-1] = QPointF(q)
            self._poly.set_points(pts)
            e.accept()
            return
        if it is None:
            super().mouseMoveEvent(e)
            return
        p = e.scenePos()
        shift = bool(e.modifiers() & Qt.ShiftModifier)
        if isinstance(it, (RectItem,)):
            end = QPointF(p)
            if shift and not isinstance(it, CropItem):
                dx, dy = end.x() - self._start.x(), end.y() - self._start.y()
                s = max(abs(dx), abs(dy))
                end = QPointF(self._start.x() + math.copysign(s, dx or 1), self._start.y() + math.copysign(s, dy or 1))
            it.prepareGeometryChange()
            it.rect = QRectF(self._start, end).normalized()
            it.update()
        elif isinstance(it, LineItem):
            it.prepareGeometryChange()
            it.p2 = snap_angle(self._start, p) if shift else QPointF(p)
            it.update()
        elif isinstance(it, PathItem):
            if not self._snapped:
                it.add_point(p)
                if SNAP["on"] and it.kind == "pen" and it.brush() == "pen":
                    self._snap_timer.start()
        e.accept()

    def snap_current(self):
        """Hold still while drawing with the pen: the stroke is straightened to a line / rectangle / oval."""
        it = self._creating
        if not isinstance(it, PathItem) or self._snapped:
            return None
        from .shapesnap import recognize
        r = recognize(it.pts)
        if r is None:
            return None
        kind, pts = r
        dense = []
        for a, b in zip(pts, pts[1:]):
            n = max(1, int(math.hypot(b.x() - a.x(), b.y() - a.y()) / 4))
            dense += [QPointF(a.x() + (b.x() - a.x()) * i / n, a.y() + (b.y() - a.y()) * i / n) for i in range(n)]
        dense.append(QPointF(pts[-1]))
        it.prepareGeometryChange()
        it.pts = dense
        it._rebuild()
        it.update()
        self._snapped = True
        return kind

    def mouseReleaseEvent(self, e):
        if self.tool == "marquee":
            if e.button() == Qt.LeftButton and self._sel is not None:
                self._sel_end(e.scenePos())
            e.accept()
            return
        it = self._creating
        if self._erasing:
            self._erasing = False
            if self._erased:
                self.commit()
            e.accept()
            return
        if self._poly is not None:
            e.accept()
            return
        if it is None:
            super().mouseReleaseEvent(e)
            return
        self._creating = None
        self._snap_timer.stop()
        self._snapped = False
        if isinstance(it, CropItem):
            rect = it.rect
            self.removeItem(it)
            if rect.width() > 4 and rect.height() > 4:
                self.ocr_area.emit(rect.intersected(self.sceneRect()))
            self.tool_finished.emit()
        elif isinstance(it, RectItem):
            if it.rect.width() < 3 or it.rect.height() < 3:
                self.removeItem(it)
            else:
                self._finish_item(it)
        elif isinstance(it, LineItem):
            if (it.p2 - it.p1).manhattanLength() < 4:
                self.removeItem(it)
            else:
                self._finish_item(it)
        elif isinstance(it, PathItem):
            self._finish_item(it)
        e.accept()


TOOL_KEYS = {Qt.Key_V: "select", Qt.Key_P: "pen", Qt.Key_M: "marker", Qt.Key_L: "line", Qt.Key_A: "arrow",
             Qt.Key_R: "rect", Qt.Key_E: "ellipse", Qt.Key_T: "text", Qt.Key_N: "step", Qt.Key_H: "highlight",
             Qt.Key_B: "blur", Qt.Key_X: "redact", Qt.Key_C: "crop", Qt.Key_I: "picker", Qt.Key_O: "ocr", Qt.Key_U: "bubble",
             Qt.Key_J: "curve", Qt.Key_G: "polygon", Qt.Key_S: "spotlight", Qt.Key_Z: "spotlight_oval", Qt.Key_Q: "eraser", Qt.Key_W: "magnify", Qt.Key_K: "stamp",
             Qt.Key_F: "marquee"}


class CanvasView(QGraphicsView):
    zoom_changed = Signal(float)
    tool_request = Signal(str)
    menu_request = Signal(object, object)          # position in the picture, position on the screen

    def __init__(self, scene: EditorScene):
        super().__init__(scene)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.viewport().setMouseTracking(True)
        self.setAcceptDrops(False)
        self.viewport().setAcceptDrops(False)
        self.setFrameShape(QGraphicsView.NoFrame)
        self._pan = False
        self._pan_pt = QPointF()
        self._space = False
        self._auto_fit = True

    # ---- zoom ----
    def set_zoom(self, z: float):
        z = max(0.02, min(32.0, z))
        self.resetTransform()
        self.scale(z, z)
        self._sync()

    def _sync(self):
        z = self.transform().m11()
        self.scene().zoom = z
        self.scene().update()
        self.zoom_changed.emit(z)

    def zoom_by(self, f: float):
        self._auto_fit = False
        self.set_zoom(self.transform().m11() * f)

    def fit(self, allow_upscale=False):
        r = self.scene().sceneRect()
        vp = self.viewport().size()
        if r.width() <= 0 or r.height() <= 0:
            return
        z = min((vp.width() - 24) / r.width(), (vp.height() - 24) / r.height())
        if not allow_upscale:
            z = min(z, 1.0)
        self._auto_fit = True
        self.set_zoom(max(z, 0.02))
        self.centerOn(r.center())

    def show_rect(self, r: QRectF):
        """Zoom the view so that scene rectangle r fills the window (used for the video camera preview)."""
        vp = self.viewport().size()
        if r.width() <= 0 or r.height() <= 0:
            return
        self._auto_fit = False
        self.set_zoom(min((vp.width() - 24) / r.width(), (vp.height() - 24) / r.height()))
        self.centerOn(r.center())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._auto_fit:
            self.fit()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.zoom_by(1.15 if e.angleDelta().y() > 0 else 1 / 1.15)
            e.accept()
        elif self.scene().tool == "marquee" and self.scene().sel_shape() == "smart" and e.angleDelta().y():
            self.scene().smart_wheel(e.angleDelta().y() > 0)
            e.accept()
        else:
            super().wheelEvent(e)

    # ---- pan ----
    def mousePressEvent(self, e):
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and self._space):
            self._pan = True
            self._pan_pt = e.position()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._pan:
            d = e.position() - self._pan_pt
            self._pan_pt = e.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._pan:
            self._pan = False
            self.viewport().unsetCursor() if self.scene().tool == "select" else self.viewport().setCursor(Qt.CrossCursor)
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def contextMenuEvent(self, e):
        sc: EditorScene = self.scene()
        fi = sc.focusItem()
        if isinstance(fi, TextItem) and fi.editing():
            super().contextMenuEvent(e)                    # the text's own menu (cut, copy, paste)
            return
        e.accept()
        if sc._poly is not None or sc._sel is not None or sc._creating is not None or sc.crop_item is not None:
            return
        pos = self.mapToScene(e.pos())
        if sc.tool == "select":
            hit = next((i for i in sc.items(pos) if isinstance(i, (AnnBase, TextItem)) and not isinstance(i, CropItem)), None)
            if hit is None:
                sc.clearSelection()
            elif not hit.isSelected():
                sc.clearSelection()
                hit.setSelected(True)
        self.menu_request.emit(pos, e.globalPos())

    def keyPressEvent(self, e):
        sc: EditorScene = self.scene()
        fi = sc.focusItem()
        if isinstance(fi, TextItem) and fi.editing():
            super().keyPressEvent(e)
            return
        k = e.key()
        if sc._poly is not None and k in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            sc.finish_poly(cancel=(k == Qt.Key_Escape))
            return
        if sc._sel is not None and sc._sel["shape"] == "lasso" and k in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            sc.finish_lasso(cancel=(k == Qt.Key_Escape))
            return
        if k == Qt.Key_Escape and sc.has_area() and sc.crop_item is None:
            sc.clear_area()
            return
        if k == Qt.Key_Space and not e.isAutoRepeat():
            self._space = True
            self.viewport().setCursor(Qt.OpenHandCursor)
            return
        if k in (Qt.Key_Delete, Qt.Key_Backspace):
            sc.delete_selected()
            return
        if k in TOOL_KEYS and e.modifiers() == Qt.NoModifier:
            if TOOL_KEYS[k] == "marquee" and sc.tool == "marquee":
                self.tool_request.emit("marquee:next")      # F again: next selection shape
                return
            self.tool_request.emit(TOOL_KEYS[k])
            return
        if k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and sc.selectedItems():
            step = 10 if e.modifiers() & Qt.ShiftModifier else 1
            dx = {Qt.Key_Left: -step, Qt.Key_Right: step}.get(k, 0)
            dy = {Qt.Key_Up: -step, Qt.Key_Down: step}.get(k, 0)
            for it in sc.selectedItems():
                it.moveBy(dx, dy)
            sc.commit()
            return
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._space = False
            self.viewport().unsetCursor() if self.scene().tool == "select" else self.viewport().setCursor(Qt.CrossCursor)
            return
        super().keyReleaseEvent(e)

    def drawBackground(self, p: QPainter, rect: QRectF):
        from .theme import current
        p.fillRect(rect, QColor(current()["canvas"]))
        r = self.scene().sceneRect()
        # checkerboard behind the image (shows transparency)
        p.save()
        p.setClipRect(r)
        s = max(8.0, 8.0 / max(self.scene().zoom, 0.05))
        p.fillRect(r, QColor("#ffffff"))
        light = QColor("#d9d9d9")
        x0, y0 = int(r.left() // s), int(r.top() // s)
        nx, ny = int(r.width() // s) + 2, int(r.height() // s) + 2
        if nx * ny < 40000:
            for iy in range(ny):
                for ix in range(nx):
                    if (ix + iy) % 2:
                        p.fillRect(QRectF((x0 + ix) * s, (y0 + iy) * s, s, s), light)
        p.restore()


class EditorTab(QWidget):
    status = Signal(str)
    state_changed = Signal()
    tool_changed = Signal(str)
    selection_changed = Signal()
    color_picked = Signal(QColor)
    ocr_area = Signal(QImage)
    stamp_request = Signal()
    area_action = Signal(str)          # "clip" (copy + save as clip), "copy", "tab" - handled by the main window

    def __init__(self, image: QImage, title="Untitled", path: str | None = None, props: dict | None = None):
        super().__init__()
        self.path = path
        self.title_text = title
        self.scene = self.make_scene(image)
        if props is not None:
            self.scene.props = props
        self.view = CanvasView(self.scene)
        self.history = [self.scene.snapshot()]
        self.hidx = 0
        self.saved_idx = 0 if path else -1
        self._restoring = False

        self.crop_bar = self._make_crop_bar()
        self.area_bar = self._make_area_bar()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.crop_bar)
        lay.addWidget(self.area_bar)
        lay.addWidget(self.view)

        self.view.tool_request.connect(self.set_tool)
        self.scene.committed.connect(self._on_commit)
        self.scene.tool_finished.connect(lambda: self.set_tool("select"))
        self.scene.selectionChanged.connect(self.selection_changed)
        self.scene.picked.connect(self.color_picked)
        self.scene.crop_changed.connect(self._crop_rect_changed)
        self.scene.ocr_area.connect(lambda r: self.ocr_area.emit(self.scene.picture().copy(r.toAlignedRect())))
        self.scene.area_changed.connect(self._area_changed)

    def make_scene(self, image: QImage) -> EditorScene:
        return EditorScene(image)

    # ---- crop bar ----
    def _make_crop_bar(self):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(8, 4, 8, 4)
        h.addWidget(QLabel("Crop:"))
        self.spins = {}
        for key in ("x", "y", "w", "h"):
            sp = QSpinBox()
            sp.setRange(0, 100000)
            sp.setPrefix(f"{key.upper()} ")
            sp.setSuffix(" px")
            sp.valueChanged.connect(self._spin_changed)
            self.spins[key] = sp
            h.addWidget(sp)
        ok = QPushButton("Apply crop (Enter)")
        ok.clicked.connect(self.apply_crop)
        no = QPushButton("Cancel (Esc)")
        no.clicked.connect(self.cancel_crop)
        h.addWidget(ok)
        h.addWidget(no)
        h.addStretch(1)
        w.hide()
        return w

    # ---- selection bar (marquee tool)
    def _make_area_bar(self):
        from .i18n import tr
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(8, 4, 8, 4)
        self.area_label = QLabel("")
        h.addWidget(self.area_label)
        for text, tip, fn in (
                ("Copy and save as clip (Ctrl+C)", "Copies the selected part to the clipboard and saves it as a clip in the Captures panel",
                 lambda: self.area_action.emit("clip")),
                ("Copy only", "Copies the selected part to the clipboard without saving a clip", lambda: self.area_action.emit("copy")),
                ("Open in new tab", "Opens the selected part as a new picture", lambda: self.area_action.emit("tab")),
                ("Crop to selection", "Crops the picture to the selection (outside a round or free shape becomes transparent)",
                 self.crop_to_area),
                ("Invert", "Select everything that is not selected now", self.invert_area),
                ("Deselect (Esc)", "Removes the selection", self.scene.clear_area)):
            b = QPushButton(tr(text))
            b.setToolTip(tr(tip))
            b.clicked.connect(fn)
            h.addWidget(b)
        h.addStretch(1)
        w.hide()
        return w

    def _area_changed(self):
        sc = self.scene
        if sc.has_area():
            r = sc.sel.bounds()
            from .i18n import tr
            self.area_label.setText(tr("Selection: {w} x {h} px", w=r.width(), h=r.height()))
            self.area_bar.show()
        else:
            self.area_bar.hide()

    def has_area(self) -> bool:
        return self.scene.has_area()

    def area_image(self) -> QImage:
        """The selected part of the picture as you see it (annotations included), transparent outside the shape."""
        return self.scene.sel.cut(self.scene.render_image())

    def invert_area(self):
        self.scene.sel.invert()
        self._area_changed()

    def crop_to_area(self):
        sc = self.scene
        if not sc.has_area():
            return
        r = sc.sel.bounds()
        keep_shape = not sc.sel.is_rect()
        part = sc.sel.cut(sc.base_image) if keep_shape else None
        sc.clear_area()
        self.crop_to(r)
        if keep_shape:
            self._restoring = True
            sc.set_base(part)
            self._restoring = False
            self.history[self.hidx] = sc.snapshot()

    def _crop_rect_changed(self, r: QRectF):
        self.crop_bar.show()
        for k, v in zip("xywh", (r.x(), r.y(), r.width(), r.height())):
            sp = self.spins[k]
            sp.blockSignals(True)
            sp.setValue(int(round(v)))
            sp.blockSignals(False)

    def _spin_changed(self):
        ci = self.scene.crop_item
        if not ci:
            return
        s = {k: sp.value() for k, sp in self.spins.items()}
        r = QRectF(s["x"], s["y"], max(1, s["w"]), max(1, s["h"])).intersected(self.scene.sceneRect())
        ci.prepareGeometryChange()
        ci.rect = r
        ci.update()

    def start_crop(self):
        self.set_tool("select")
        self.scene.start_crop()
        self.view.setFocus()

    def cancel_crop(self):
        self.scene.clear_crop()
        self.crop_bar.hide()

    def apply_crop(self):
        ci = self.scene.crop_item
        if not ci:
            return
        r = ci.rect.toAlignedRect().intersected(self.scene.base_image.rect())
        self.cancel_crop()
        if r.width() < 1 or r.height() < 1:
            return
        self.crop_to(r)

    def crop_to(self, r: QRect):
        new = self.scene.base_image.copy(r)
        for it in self.scene.ann_items():
            it.moveBy(-r.x(), -r.y())
        self.scene.set_base(new)
        self._commit_state()
        self.view.fit()
        self.status.emit(f"Cropped to {r.width()} x {r.height()}")

    # ---- tools ----
    def set_tool(self, tool: str):
        if tool == "marquee:next":
            self.tool_changed.emit(tool)
            return
        if tool == "stamp":
            self.stamp_request.emit()
            return
        if tool == "crop":
            self.start_crop()
            return
        if tool != "select" and self.scene.crop_item:
            self.cancel_crop()
        self.scene.finish_poly()
        if tool != "marquee":
            self.scene.finish_lasso(cancel=True)
            self.scene.sel.set_preview(None)
        self.scene.tool = tool
        self.view.viewport().setCursor(Qt.ArrowCursor if tool == "select" else Qt.CrossCursor)
        if tool != "select":
            self.scene.clearSelection()
        self.scene.xbox.refresh()
        self.tool_changed.emit(tool)

    # ---- history ----
    def _on_commit(self):
        if not self._restoring:
            self._commit_state()

    def _commit_state(self):
        del self.history[self.hidx + 1:]
        self.history.append(self.scene.snapshot())
        if len(self.history) > HISTORY_LIMIT:
            self.history.pop(0)
            self.saved_idx -= 1
        self.hidx = len(self.history) - 1
        self.state_changed.emit()

    def undo(self):
        if self.hidx > 0:
            self.cancel_crop()
            self.hidx -= 1
            self._load(self.history[self.hidx])

    def redo(self):
        if self.hidx < len(self.history) - 1:
            self.cancel_crop()
            self.hidx += 1
            self._load(self.history[self.hidx])

    def _load(self, snap):
        self._restoring = True
        self.scene.restore(snap)
        self._restoring = False
        self.state_changed.emit()

    def can_undo(self):
        return self.hidx > 0

    def can_redo(self):
        return self.hidx < len(self.history) - 1

    @property
    def modified(self) -> bool:
        return self.hidx != self.saved_idx

    def mark_saved(self, path: str | None = None):
        if path:
            self.path = path
            self.title_text = os.path.basename(path)
        self.saved_idx = self.hidx
        self.state_changed.emit()

    def display_title(self) -> str:
        return ("* " if self.modified else "") + self.title_text

    # ---- image ----
    def export_image(self) -> QImage:
        return self.scene.render_image()

    def image_size(self):
        return self.scene.base_image.width(), self.scene.base_image.height()

    def apply_op(self, fn, label="", flatten=False, base_only=True):
        """fn(PIL.Image) -> PIL.Image. flatten=True bakes annotations into the image first."""
        self.cancel_crop()
        self._restoring = True
        if flatten and self.scene.ann_items():
            img = self.scene.render_image()
            self.scene.remove_annotations()
            self.scene.step = 1
        else:
            img = self.scene.base_image
        out = fn(imaging.qimage_to_pil(img))
        self.scene.set_base(imaging.pil_to_qimage(out))
        self._restoring = False
        self._commit_state()
        if label:
            self.status.emit(label)

    def replace_image(self, img: QImage):
        self._restoring = True
        self.scene.remove_annotations()
        self.scene.set_base(img)
        self._restoring = False
        self._commit_state()
        self.view.fit()

    def apply_props(self, **kw):
        sel = [i for i in self.scene.selectedItems() if isinstance(i, (AnnBase, TextItem))]
        for it in sel:
            it.set_props(**kw)
        if sel:
            self.scene.commit()

    def selected_item(self):
        try:
            sel = [i for i in self.scene.selectedItems() if isinstance(i, (AnnBase, TextItem))]
        except RuntimeError:      # scene destroyed while closing
            return None
        return sel[0] if len(sel) == 1 else None

    def duplicate_selected(self):
        new = []
        for it in [i for i in self.scene.selectedItems() if isinstance(i, (AnnBase, TextItem))]:
            c = item_from_dict(it.to_dict())
            c.setZValue(self.scene.next_z())
            self.scene.addItem(c)
            c.moveBy(16, 16)
            new.append(c)
        if new:
            self.scene.clearSelection()
            for c in new:
                c.setSelected(True)
            self.scene.commit()

    def add_rect_items(self, rects, kind="blur", props=None, pad=3.0):
        """Add several rectangle annotations at once (one undo step)."""
        p = dict(self.scene.props)
        p.update(props or {})
        for (x, y, w, h) in rects:
            it = RectItem(kind, p, QRectF(x - pad, y - pad, w + 2 * pad, h + 2 * pad))
            it.setZValue(self.scene.next_z())
            self.scene.addItem(it)
        if rects:
            self.scene.commit()

    def add_translation_overlays(self, lines):
        """lines: [(rect (x,y,w,h), translated text)] - paints a background box + text over each line."""
        from PySide6.QtGui import QFont, QFontMetricsF
        img = self.scene.picture()
        for (x, y, w, h), text in lines:
            if not text.strip():
                continue
            # sample the background colour around the line
            pts = [(x - 2, y - 2), (x + w + 2, y - 2), (x - 2, y + h + 2), (x + w + 2, y + h + 2), (x + w / 2, y - 2),
                   (x + w / 2, y + h + 2)]
            cols = [img.pixelColor(int(min(max(px, 0), img.width() - 1)), int(min(max(py, 0), img.height() - 1))) for px, py in pts]
            r = sum(c.red() for c in cols) // len(cols)
            g = sum(c.green() for c in cols) // len(cols)
            b = sum(c.blue() for c in cols) // len(cols)
            bg = QColor(r, g, b)
            fg = QColor("#000000") if bg.lightness() > 128 else QColor("#ffffff")
            box = RectItem("redact", {"color": bg.name(), "opacity": 100}, QRectF(x - 3, y - 2, w + 6, h + 4))
            box.setZValue(self.scene.next_z())
            self.scene.addItem(box)
            size = max(8, int(h * 0.85))
            f = QFont("Segoe UI")
            f.setPixelSize(size)
            while size > 8 and QFontMetricsF(f).horizontalAdvance(text) > w * 1.35:
                size -= 1
                f.setPixelSize(size)
            ti = TextItem({"color": fg.name(), "font_size": size, "bold": False, "opacity": 100}, text)
            ti.setPos(x - 2, y + (h - QFontMetricsF(f).height()) / 2 - 4)
            ti.setZValue(self.scene.next_z())
            self.scene.addItem(ti)
        self.scene.commit()

    def paste_pictures(self, images: list, center: QPointF | None = None) -> list:
        """Places pictures as objects (one undo step) in the middle of what is visible, or at center."""
        images = [i for i in images if not i.isNull()]
        if not images:
            return []
        self.cancel_crop()
        self.set_tool("select")                    # so the next click moves the picture instead of drawing
        sc = self.scene
        if center is None:
            seen = self.view.mapToScene(self.view.viewport().rect()).boundingRect().intersected(sc.sceneRect())
            center = (seen if not seen.isEmpty() else sc.sceneRect()).center()
        items = [sc.add_picture(i, center) for i in images]
        sc.clearSelection()
        for it in items:
            it.setSelected(True)
        sc.commit()
        self.view.setFocus()
        return items

    def select_all(self):
        for it in self.scene.ann_items():
            it.setSelected(True)

    def keyPressEvent(self, e):
        if self.scene.crop_item:
            if e.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.apply_crop()
                return
            if e.key() == Qt.Key_Escape:
                self.cancel_crop()
                return
        super().keyPressEvent(e)
