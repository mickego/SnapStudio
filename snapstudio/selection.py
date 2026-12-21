"""Area selection in the editor ("marquee" tool).

Shapes: rectangle, square, ellipse, circle, freehand, polygon lasso, magic wand and smart grab.
The selection is kept as an 8-bit mask (0 = outside, 255 = inside, soft edges for shapes) so that
Shift (add) and Alt (subtract) work the same for every shape. A vector outline is kept as well as long
as only vector shapes were used, so the marching ants stay crisp at every zoom level.

Smart grab works on the pixels of the picture: it finds the box (button, panel, field, picture ...) under
the mouse that is surrounded by visible edges. The mouse wheel steps out to the surrounding box and back.
"""
import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QGraphicsItem

SHAPES = [("rect", "Rectangle"), ("square", "Square"), ("ellipse", "Ellipse"), ("circle", "Circle"),
          ("freehand", "Freehand"), ("lasso", "Polygon lasso"), ("wand", "Magic wand"), ("smart", "Smart grab")]
SHAPE_HINTS = {
    "rect": "Drag a rectangle   |   Shift: add   |   Alt: subtract   |   Ctrl+C: copy and save as clip   |   Esc: deselect",
    "square": "Drag a square   |   Shift: add   |   Alt: subtract   |   Ctrl+C: copy and save as clip   |   Esc: deselect",
    "ellipse": "Drag an ellipse   |   Shift: add   |   Alt: subtract   |   Ctrl+C: copy and save as clip   |   Esc: deselect",
    "circle": "Drag a circle   |   Shift: add   |   Alt: subtract   |   Ctrl+C: copy and save as clip   |   Esc: deselect",
    "freehand": "Draw around the area   |   Shift: add   |   Alt: subtract   |   Ctrl+C: copy and save as clip   |   Esc: deselect",
    "lasso": "Click corner points, double-click or Enter to close   |   Shift: add   |   Alt: subtract   |   Esc: cancel",
    "wand": "Click a colour - similar connected pixels are selected (Tolerance)   |   Shift: add   |   Alt: subtract",
    "smart": "Point at a button, panel or picture and click   |   mouse wheel: larger / smaller   |   Shift: add   |   Alt: subtract",
}
MAX_FILL_PX = 3_500_000          # wand / smart grab work on a smaller copy of bigger pictures


# ---------------------------------------------------------------------------------------------- helpers
def qimage_rgb(img: QImage) -> np.ndarray:
    q = img.convertToFormat(QImage.Format_RGBA8888)
    w, h, bpl = q.width(), q.height(), q.bytesPerLine()
    arr = np.frombuffer(bytes(q.constBits()), dtype=np.uint8).reshape(h, bpl)
    return arr[:, : w * 4].reshape(h, w, 4)[:, :, :3].copy()


def path_mask(path: QPainterPath, w: int, h: int) -> np.ndarray:
    """Rasterise a closed path to an anti-aliased 0..255 mask."""
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.fillPath(path, QColor(255, 255, 255))
    p.end()
    arr = np.frombuffer(bytes(img.constBits()), dtype=np.uint8).reshape(h, img.bytesPerLine())
    return arr[:, : w * 4].reshape(h, w, 4)[:, :, 3].copy()


def flood(passable: np.ndarray, x: int, y: int) -> np.ndarray:
    """Scan-line flood fill: the 4-connected region of True pixels that contains (x, y)."""
    h, w = passable.shape
    out = np.zeros((h, w), dtype=bool)
    if not (0 <= x < w and 0 <= y < h) or not passable[y, x]:
        return out
    blocked = ~passable
    stack = [(x, y)]
    while stack:
        x, y = stack.pop()
        if out[y, x]:
            continue
        b = blocked[y]
        nz = np.flatnonzero(b[x::-1])
        left = x - nz[0] + 1 if nz.size else 0
        nz = np.flatnonzero(b[x:])
        right = x + nz[0] - 1 if nz.size else w - 1
        out[y, left:right + 1] = True
        for ny in (y - 1, y + 1):
            if 0 <= ny < h:
                seg = passable[ny, left:right + 1] & ~out[ny, left:right + 1]
                if seg.any():
                    d = np.diff(np.concatenate(([0], seg.view(np.int8), [0])))
                    for s in np.flatnonzero(d == 1):
                        stack.append((left + int(s), ny))
    return out


def _scale_for(w, h):
    n = w * h
    return 1 if n <= MAX_FILL_PX else int(np.ceil(np.sqrt(n / MAX_FILL_PX)))


def _upscale(mask: np.ndarray, f: int, w: int, h: int) -> np.ndarray:
    if f == 1:
        return mask
    return np.repeat(np.repeat(mask, f, axis=0), f, axis=1)[:h, :w]


def wand_mask(rgb: np.ndarray, x: int, y: int, tol: int) -> np.ndarray:
    """Magic wand: connected pixels whose colour is within tol (0..255 per channel) of the clicked pixel."""
    h, w = rgb.shape[:2]
    f = _scale_for(w, h)
    small = rgb[::f, ::f]
    sx, sy = min(x // f, small.shape[1] - 1), min(y // f, small.shape[0] - 1)
    seed = small[sy, sx].astype(np.int16)
    diff = np.abs(small.astype(np.int16) - seed).max(axis=2)
    reg = flood(diff <= tol, sx, sy)
    return _upscale(reg, f, w, h).astype(np.uint8) * 255


class SmartGrab:
    """Finds boxes surrounded by edges in a picture (made for screenshots: buttons, fields, panels, images)."""
    EDGE = 22
    MARGIN = 4
    PAD = 2

    def __init__(self, img: QImage):
        rgb = qimage_rgb(img)
        self.w, self.h = rgb.shape[1], rgb.shape[0]
        self.f = _scale_for(self.w, self.h)
        s = rgb[::self.f, ::self.f].astype(np.int16)
        edge = np.zeros(s.shape[:2], dtype=bool)
        dx = np.abs(np.diff(s, axis=1)).max(axis=2) > self.EDGE
        dy = np.abs(np.diff(s, axis=0)).max(axis=2) > self.EDGE
        edge[:, 1:] |= dx                     # both pixels of a jump count as edge, so that the
        edge[:, :-1] |= dx                    # box found inside can be grown symmetrically
        edge[1:, :] |= dy
        edge[:-1, :] |= dy
        self.passable = ~edge
        self._cache_key = None
        self._cache = []                       # [(region mask level 0, [boxes...])]

    def boxes(self, x: int, y: int, levels: int) -> list:
        """Boxes (QRect, picture coordinates) around (x, y): the innermost first, then the surrounding ones."""
        f = self.f
        sx, sy = min(max(x // f, 0), self.passable.shape[1] - 1), min(max(y // f, 0), self.passable.shape[0] - 1)
        if self._cache and self._cache[0][sy, sx] and len(self._cache[1]) >= levels:
            return self._cache[1][:levels]
        passable = self.passable.copy()
        passable[sy, sx] = True
        sh, sw = passable.shape
        out, first = [], None
        m = self.MARGIN
        for _ in range(max(levels, 1) + 6):
            reg = flood(passable, sx, sy)
            if first is None:
                first = reg
            ys = np.flatnonzero(reg.any(axis=1))
            xs = np.flatnonzero(reg.any(axis=0))
            x0, x1, y0, y1 = int(xs[0]), int(xs[-1]), int(ys[0]), int(ys[-1])
            whole = x0 == 0 and y0 == 0 and x1 == sw - 1 and y1 == sh - 1
            big_enough = (x1 - x0) >= 6 // f and (y1 - y0) >= 6 // f
            if big_enough or whole:
                r = QRect(x0 * f, y0 * f, (x1 - x0 + 1) * f, (y1 - y0 + 1) * f).adjusted(-self.PAD, -self.PAD, self.PAD, self.PAD)
                r = r.intersected(QRect(0, 0, self.w, self.h))
                if not out or r != out[-1]:
                    out.append(r)
            if whole or len(out) >= levels:
                break
            passable[max(0, y0 - m):y1 + m + 1, max(0, x0 - m):x1 + m + 1] = True
        if first is not None:
            self._cache = (first, out)
        return out[:levels] if out else [QRect(0, 0, self.w, self.h)]


# ---------------------------------------------------------------------------------------------- the item
class SelectionItem(QGraphicsItem):
    """Shows the selection (dimmed outside, marching ants) and the shape being drawn. Never saved."""

    def __init__(self, w: int, h: int):
        super().__init__()
        self.setZValue(9e5)
        self.setAcceptedMouseButtons(Qt.NoButton)
        self.w, self.h = w, h
        self.mask: np.ndarray | None = None
        self.path: QPainterPath | None = None       # vector outline (None after the magic wand)
        self.preview: QPainterPath | None = None    # shape being drawn / smart-grab candidate
        self._overlay: QImage | None = None
        self._dash = 0.0
        self._timer = QTimer()
        self._timer.setInterval(160)
        self._timer.timeout.connect(self._tick)

    # geometry
    def boundingRect(self):
        return QRectF(-4, -4, self.w + 8, self.h + 8)

    def resize(self, w, h):
        self.prepareGeometryChange()
        self.w, self.h = w, h
        self.clear()

    # state
    def has(self) -> bool:
        return self.mask is not None

    def clear(self):
        self.mask, self.path, self._overlay = None, None, None
        self._timer.stop()
        self.update()

    def set_preview(self, path: QPainterPath | None):
        self.preview = path
        self.update()

    def combine(self, op: str, mask: np.ndarray, path: QPainterPath | None):
        """op: replace / add / subtract."""
        if op == "replace" or self.mask is None:
            if op == "subtract":
                return
            new, newpath = mask, path
        elif op == "add":
            new = np.maximum(self.mask, mask)
            newpath = self.path.united(path) if (self.path is not None and path is not None) else None
        else:
            new = np.minimum(self.mask, 255 - mask)
            newpath = self.path.subtracted(path) if (self.path is not None and path is not None) else None
        if not (new > 127).any():
            self.clear()
            return
        self.mask, self.path = new, newpath
        self._overlay = self._make_overlay()
        self._timer.start()
        self.update()

    def invert(self):
        if self.mask is None:
            return
        full = QPainterPath()
        full.addRect(QRectF(0, 0, self.w, self.h))
        self.mask = 255 - self.mask
        self.path = full.subtracted(self.path) if self.path is not None else None
        if not (self.mask > 127).any():
            self.clear()
            return
        self._overlay = self._make_overlay()
        self.update()

    def bounds(self) -> QRect:
        if self.mask is None:
            return QRect()
        inside = self.mask > 8
        ys = np.flatnonzero(inside.any(axis=1))
        xs = np.flatnonzero(inside.any(axis=0))
        if not ys.size:
            return QRect()
        return QRect(int(xs[0]), int(ys[0]), int(xs[-1] - xs[0] + 1), int(ys[-1] - ys[0] + 1))

    def is_rect(self) -> bool:
        r = self.bounds()
        if r.isEmpty():
            return False
        return bool((self.mask[r.top():r.bottom() + 1, r.left():r.right() + 1] == 255).all())

    def cut(self, img: QImage) -> QImage:
        """The selected part of img, cropped to the selection, transparent outside the shape."""
        r = self.bounds()
        if r.isEmpty():
            return QImage()
        part = img.copy(r).convertToFormat(QImage.Format_RGBA8888)
        if self.is_rect():
            return part.convertToFormat(QImage.Format_ARGB32)
        w, h, bpl = part.width(), part.height(), part.bytesPerLine()
        arr = np.frombuffer(bytes(part.constBits()), dtype=np.uint8).reshape(h, bpl)[:, : w * 4].reshape(h, w, 4).copy()
        m = self.mask[r.top():r.bottom() + 1, r.left():r.right() + 1].astype(np.uint16)
        arr[:, :, 3] = (arr[:, :, 3].astype(np.uint16) * m // 255).astype(np.uint8)
        arr = np.ascontiguousarray(arr)
        return QImage(arr.data, w, h, w * 4, QImage.Format_RGBA8888).copy().convertToFormat(QImage.Format_ARGB32)

    # painting
    def _make_overlay(self) -> QImage:
        m = self.mask
        h, w = m.shape
        ov = np.zeros((h, w, 4), dtype=np.uint8)          # BGRA (Format_ARGB32 little endian)
        ov[:, :, 3] = ((255 - m.astype(np.uint16)) * 105 // 255).astype(np.uint8)
        if self.path is None:                              # raster outline for the magic wand
            ins = m > 127
            edge = np.zeros_like(ins)
            edge[1:, :] |= ins[1:, :] != ins[:-1, :]
            edge[:, 1:] |= ins[:, 1:] != ins[:, :-1]
            ov[edge] = (246, 182, 41, 255)
        return QImage(ov.data, w, h, w * 4, QImage.Format_ARGB32_Premultiplied).copy()

    def _tick(self):
        if self.scene() is None or not self.isVisible():
            return
        self._dash = (self._dash + 1) % 8
        if self.path is not None:
            self.update()

    def paint(self, p: QPainter, option, widget=None):
        if self._overlay is not None:
            p.drawImage(0, 0, self._overlay)
        if self.path is not None:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#ffffff"), 0))
            p.drawPath(self.path)
            pen = QPen(QColor("#111111"), 0, Qt.CustomDashLine)
            pen.setDashPattern([4, 4])
            pen.setDashOffset(self._dash)
            p.setPen(pen)
            p.drawPath(self.path)
        if self.preview is not None:
            p.setBrush(QColor(41, 182, 246, 40))
            p.setPen(QPen(QColor("#29b6f6"), 0, Qt.DashLine))
            p.drawPath(self.preview)


def shape_path(shape: str, a: QPointF, b: QPointF) -> QPainterPath:
    """Path for rect / square / ellipse / circle dragged from a to b."""
    if shape in ("square", "circle"):
        dx, dy = b.x() - a.x(), b.y() - a.y()
        s = max(abs(dx), abs(dy))
        b = QPointF(a.x() + (s if dx >= 0 else -s), a.y() + (s if dy >= 0 else -s))
    r = QRectF(a, b).normalized()
    path = QPainterPath()
    if shape in ("ellipse", "circle"):
        path.addEllipse(r)
    else:
        path.addRect(r)
    return path


def poly_path(pts, close=True) -> QPainterPath:
    path = QPainterPath()
    if pts:
        path.addPolygon(QPolygonF([QPointF(p) for p in pts]))
        if close:
            path.closeSubpath()
    return path
