"""Brush types for the pen and marker tools: pencil, chalk, crayon, charcoal, airbrush, watercolour, calligraphy, neon ...

Solid brushes are painted as a normal stroked path.  Textured brushes stamp small pre-made 'tips' along the stroke
(with grain and a little jitter) - the result is deterministic, so a stroke looks the same when redrawn or exported."""
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap

NV = 8                                   # tip variants per brush (different grain)

# mode: solid | stamp | neon.  size: tip diameter in multiples of the width.  grain: 0 = smooth .. 0.8 = very rough.
BRUSHES = {
    # ---- pens
    "pen": dict(label="Pen", mode="solid", marker=False),
    "felt": dict(label="Felt-tip", mode="solid", alpha=0.82, wmul=1.25, marker=False),
    "pencil": dict(label="Pencil", mode="stamp", size=1.1, hard=0.75, grain=0.22, alpha=0.8, space=0.08, jit=0.10, clump=1, marker=False),
    "chalk": dict(label="Chalk", mode="stamp", size=1.8, hard=0.6, grain=0.30, alpha=1.0, space=0.12, jit=0.2, clump=2, marker=False),
    "crayon": dict(label="Crayon", mode="stamp", size=1.4, hard=0.85, grain=0.24, alpha=0.95, space=0.10, jit=0.10, clump=3, marker=False),
    "charcoal": dict(label="Charcoal", mode="stamp", size=2.0, hard=0.5, grain=0.34, alpha=0.8, space=0.12, jit=0.25, clump=2, marker=False),
    "airbrush": dict(label="Airbrush", mode="stamp", size=2.4, hard=0.0, grain=0.0, alpha=0.11, space=0.07, jit=0.0, clump=0, marker=False),
    "watercolor": dict(label="Watercolour", mode="stamp", size=2.4, hard=0.35, grain=0.12, alpha=0.10, space=0.09, jit=0.05, clump=3, mult=True, ring=True, marker=False),
    "calligraphy": dict(label="Calligraphy", mode="stamp", size=1.6, hard=0.95, grain=0.0, alpha=1.0, space=0.06, jit=0.0, clump=0, ellipse=(1.0, 0.22, 40), marker=False),
    "neon": dict(label="Neon glow", mode="neon", marker=False),
    "dashed": dict(label="Dashed", mode="solid", style=Qt.DashLine, cap=Qt.FlatCap, marker=False),
    "dotted": dict(label="Dotted", mode="solid", style=Qt.DotLine, cap=Qt.RoundCap, marker=False),
    # ---- markers (highlighters)
    "chisel": dict(label="Highlighter (flat)", mode="solid", mult=True, wmul=3.0, cap=Qt.FlatCap, marker=True),
    "hilite": dict(label="Highlighter (round)", mode="solid", mult=True, wmul=3.0, cap=Qt.RoundCap, marker=True),
    "hilite_tex": dict(label="Textured highlighter", mode="stamp", size=3.0, hard=0.55, grain=0.22, alpha=0.5, space=0.12, jit=0.08, clump=3, mult=True, marker=True),
}
PEN_BRUSHES = [k for k, v in BRUSHES.items() if not v["marker"]]
MARKER_BRUSHES = [k for k, v in BRUSHES.items() if v["marker"]]


def info(brush: str, kind: str = "pen") -> dict:
    b = BRUSHES.get(brush)
    return b if b is not None else BRUSHES["chisel" if kind == "marker" else "pen"]


def brush_of(props: dict, kind: str) -> str:
    b = props.get("brush")
    return b if b in BRUSHES else ("chisel" if kind == "marker" else "pen")


# --------------------------------------------------------------------------- tips
_cache: dict = {}


def _noise(rng, n, clump):
    a = rng.random((n, n)).astype(np.float32)
    for _ in range(clump):                                   # clumpy grain: average with the neighbours
        a = (a + np.roll(a, 1, 0) + np.roll(a, -1, 0) + np.roll(a, 1, 1) + np.roll(a, -1, 1)) / 5.0
    a = (a - a.min()) / max(1e-6, a.max() - a.min())
    return a


def make_tips(brush: str, w: float, color: QColor):
    key = (brush, round(float(w), 1), color.rgb())
    hit = _cache.get(key)
    if hit is not None:
        return hit
    if len(_cache) > 300:
        _cache.clear()
    b = BRUSHES[brush]
    d = max(3, int(round(b["size"] * w)))
    n = d + 4
    c = (n - 1) / 2.0
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    dx, dy = xx - c, yy - c
    if "ellipse" in b:                                       # flat nib at an angle
        ax, ay, ang = b["ellipse"]
        a = math.radians(ang)
        u = (dx * math.cos(a) + dy * math.sin(a)) / (d / 2 * ax)
        v = (-dx * math.sin(a) + dy * math.cos(a)) / (d / 2 * ay)
        r = np.hypot(u, v)
    else:
        r = np.hypot(dx, dy) / (d / 2.0)
    soft = max(1e-3, 1.0 - b["hard"])
    mask = np.clip((1.0 - r) / soft, 0, 1)
    if b.get("ring"):                                        # watercolour: darker rim where the pigment gathers
        mask = mask * (0.75 + 0.5 * np.clip((r - 0.55) / 0.45, 0, 1) * (r < 1))
    tips = []
    base = (color.red(), color.green(), color.blue())
    for v in range(NV):
        rng = np.random.default_rng(1000 + v * 7 + len(brush))
        al = mask.copy()
        if b["grain"] > 0:
            t = _noise(rng, n, b["clump"])
            al = al * np.clip((t - b["grain"]) / max(0.05, 1 - b["grain"]) * 2.2, 0, 1)
        al = np.clip(al * b["alpha"], 0, 1)
        arr = np.empty((n, n, 4), np.uint8)
        arr[..., 0] = base[2] * al
        arr[..., 1] = base[1] * al
        arr[..., 2] = base[0] * al
        arr[..., 3] = al * 255
        img = QImage(arr.data, n, n, n * 4, QImage.Format_ARGB32_Premultiplied).copy()
        tips.append(QPixmap.fromImage(img))
    _cache[key] = tips
    return tips


class Stamper:
    """Turns mouse points into stamp positions, incrementally (cheap while drawing)."""

    def __init__(self, brush: str, w: float):
        self.b = BRUSHES[brush]
        self.w = max(1.0, float(w))
        self.d = max(3, int(round(self.b.get("size", 1) * self.w)))
        self.step = max(0.7, self.b.get("space", 0.1) * self.d)
        self.stamps: list = []
        self._last = None
        self._carry = 0.0

    def _put(self, x, y):
        i = len(self.stamps)
        h = (i * 2654435761 + 12345) & 0xFFFFFFFF
        j = self.b.get("jit", 0.0) * self.d
        jx = (((h >> 3) & 255) / 255.0 - 0.5) * 2 * j
        jy = (((h >> 11) & 255) / 255.0 - 0.5) * 2 * j
        self.stamps.append((x + jx, y + jy, (h >> 19) % NV))

    def add(self, p: QPointF):
        if self._last is None:
            self._put(p.x(), p.y())
            self._last = QPointF(p)
            return
        a, dist = self._last, math.hypot(p.x() - self._last.x(), p.y() - self._last.y())
        if dist <= 1e-6:
            return
        pos = self._carry if self._carry > 0 else self.step
        while pos <= dist:
            t = pos / dist
            self._put(a.x() + (p.x() - a.x()) * t, a.y() + (p.y() - a.y()) * t)
            pos += self.step
        self._carry = pos - dist
        self._last = QPointF(p)


def draw_stamps(p: QPainter, st: Stamper, brush: str, color: QColor):
    b = BRUSHES[brush]
    tips = make_tips(brush, st.w, color)
    half = tips[0].width() / 2.0
    p.save()
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    if b.get("mult"):
        p.setCompositionMode(QPainter.CompositionMode_Multiply)
    for x, y, v in st.stamps:
        p.drawPixmap(QPointF(x - half, y - half), tips[v])
    p.restore()


def margin(brush: str, w: float) -> float:
    b = BRUSHES[brush]
    m = max(b.get("wmul", 1.0), b.get("size", 1.0), 3.0 if b["mode"] == "neon" else 1.0) * w
    return m + 8


def paint_solid(p: QPainter, path: QPainterPath, brush: str, color: QColor, w: float):
    b = BRUSHES[brush]
    c = QColor(color)
    if b["mode"] == "neon":
        p.setBrush(Qt.NoBrush)
        for k, a in ((3.4, 38), (2.4, 80), (1.5, 150)):
            g = QColor(c)
            g.setAlpha(a)
            p.setPen(QPen(g, w * k, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
        core = c.lighter(230)
        p.setPen(QPen(core, max(1.0, w * 0.7), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        return
    if "alpha" in b:
        c.setAlpha(int(255 * b["alpha"]))
    else:
        c.setAlpha(255)
    pen = QPen(c, w * b.get("wmul", 1.0), b.get("style", Qt.SolidLine), b.get("cap", Qt.RoundCap), Qt.RoundJoin)
    p.setBrush(Qt.NoBrush)
    p.save()
    if b.get("mult"):
        p.setCompositionMode(QPainter.CompositionMode_Multiply)
    p.setPen(pen)
    p.drawPath(path)
    p.restore()


def preview_icon(brush: str, kind="pen", w=7, size=(120, 26), color="#2b2b2b") -> QIcon:
    """A little wavy stroke for the brush list."""
    W, H = size
    pm = QPixmap(W, H)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    col = QColor("#7aa2ff") if info(brush, kind)["marker"] else QColor("#dcdcdc")
    pts = [QPointF(8 + i * (W - 16) / 60.0, H / 2 + math.sin(i / 60.0 * 2 * math.pi) * H * 0.25) for i in range(61)]
    b = BRUSHES[brush]
    ww = min(w, H / 3.2) if not b["marker"] else min(w, H / 5.0)
    if b["mode"] == "stamp":
        st = Stamper(brush, ww)
        for q in pts:
            st.add(q)
        draw_stamps(p, st, brush, col)
    else:
        path = QPainterPath(pts[0])
        for q in pts[1:]:
            path.lineTo(q)
        paint_solid(p, path, brush, col, ww)
    p.end()
    return QIcon(pm)
