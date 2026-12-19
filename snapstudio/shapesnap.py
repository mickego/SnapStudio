"""Recognises a roughly drawn line, rectangle or ellipse from a freehand stroke (hold still at the end to snap)."""
import math

from PySide6.QtCore import QPointF


def _len(pts):
    return sum(math.hypot(b.x() - a.x(), b.y() - a.y()) for a, b in zip(pts, pts[1:]))


def _dist_seg(p, a, b):
    dx, dy = b.x() - a.x(), b.y() - a.y()
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(p.x() - a.x(), p.y() - a.y())
    t = max(0, min(1, ((p.x() - a.x()) * dx + (p.y() - a.y()) * dy) / L2))
    return math.hypot(p.x() - (a.x() + t * dx), p.y() - (a.y() + t * dy))


def recognize(pts, min_len=40):
    """Returns ("line", [a, b]) / ("rect", [tl, tr, br, bl, tl]) / ("ellipse", [points...]) or None."""
    if len(pts) < 8 or _len(pts) < min_len:
        return None
    xs, ys = [p.x() for p in pts], [p.y() for p in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    w, h = x1 - x0, y1 - y0
    diag = math.hypot(w, h)
    if diag < 20:
        return None
    a, b = pts[0], pts[-1]
    # straight line: every point close to the chord and the end far from the start
    chord = math.hypot(b.x() - a.x(), b.y() - a.y())
    if chord > 0.85 * _len(pts) and max(_dist_seg(p, a, b) for p in pts) < 0.06 * chord + 3:
        ang = math.degrees(math.atan2(b.y() - a.y(), b.x() - a.x()))
        for snap in (0, 90, 180, -90, -180):             # snap near horizontal / vertical
            if abs(ang - snap) < 4:
                if snap in (0, 180, -180):
                    b = QPointF(b.x(), a.y())
                else:
                    b = QPointF(a.x(), b.y())
                break
        return "line", [QPointF(a), QPointF(b)]
    closed = chord < 0.28 * _len(pts) or chord < 0.25 * diag
    if not closed or w < 10 or h < 10:
        return None
    # rectangle: points hug the bounding box edge
    edge = [min(abs(p.x() - x0), abs(p.x() - x1), abs(p.y() - y0), abs(p.y() - y1)) for p in pts]
    tol = 0.09 * min(w, h) + 3
    if sum(e < tol for e in edge) / len(pts) > 0.88:
        return "rect", [QPointF(x0, y0), QPointF(x1, y0), QPointF(x1, y1), QPointF(x0, y1), QPointF(x0, y0)]
    # ellipse: points on the ellipse inscribed in the bounding box
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, w / 2, h / 2
    err = [abs(math.hypot((p.x() - cx) / rx, (p.y() - cy) / ry) - 1) for p in pts]
    if sum(e < 0.2 for e in err) / len(pts) > 0.9:
        n = 72
        return "ellipse", [QPointF(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]
    return None
