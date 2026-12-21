"""Vector icons drawn with QPainter (crisp at any DPI, follow the theme colour)."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

_cache = {}


def _pen(c, w=2.2):
    return QPen(QColor(c), w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


def _draw(kind: str, p: QPainter, c: str):
    p.setPen(_pen(c))
    p.setBrush(Qt.NoBrush)
    R = QRectF
    if kind == "select":
        poly = QPolygonF([QPointF(8, 5), QPointF(8, 24), QPointF(13, 19), QPointF(17, 27), QPointF(20, 25.5),
                          QPointF(16, 18), QPointF(23, 18)])
        p.setBrush(QColor(c)); p.drawPolygon(poly)
    elif kind == "pen":
        p.drawLine(7, 25, 22, 10); p.drawLine(22, 10, 25, 7); p.drawLine(7, 25, 6, 27)
        p.drawLine(6, 27, 10, 26)
    elif kind == "marker":
        col = QColor(c); col.setAlpha(120)
        p.setPen(QPen(col, 9, Qt.SolidLine, Qt.FlatCap)); p.drawLine(8, 20, 24, 9)
        p.setPen(_pen(c)); p.drawLine(6, 26, 26, 26)
    elif kind == "line":
        p.drawLine(7, 25, 25, 7)
    elif kind == "arrow":
        p.drawLine(6, 26, 24, 8); p.setBrush(QColor(c))
        p.drawPolygon(QPolygonF([QPointF(26, 6), QPointF(17, 8), QPointF(24, 15)]))
    elif kind == "rect":
        p.drawRect(R(6, 8, 20, 16))
    elif kind == "ellipse":
        p.drawEllipse(R(5, 7, 22, 18))
    elif kind == "text":
        p.drawLine(7, 8, 25, 8); p.drawLine(16, 8, 16, 26); p.drawLine(12, 26, 20, 26)
    elif kind == "bubble":
        path = QPainterPath(); path.addRoundedRect(R(5, 6, 22, 15), 5, 5)
        tail = QPainterPath(QPointF(10, 21)); tail.lineTo(8, 27); tail.lineTo(16, 21); path.addPath(tail)
        p.drawPath(path.simplified())
    elif kind == "curve":
        path = QPainterPath(QPointF(5, 22)); path.cubicTo(10, 4, 18, 4, 16, 16); path.cubicTo(15, 24, 24, 26, 27, 9)
        p.drawPath(path)
    elif kind == "polygon":
        p.drawPolygon(QPolygonF([QPointF(6, 22), QPointF(10, 7), QPointF(24, 6), QPointF(27, 20), QPointF(16, 27)]))
    elif kind in ("spotlight", "spotlight_oval"):
        col = QColor(c); col.setAlpha(110)
        p.setBrush(col); p.setPen(Qt.NoPen); p.drawRoundedRect(R(3, 4, 26, 24), 3, 3)
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        (p.drawEllipse if kind == "spotlight_oval" else p.drawRect)(R(10, 10, 12, 12))
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.setBrush(Qt.NoBrush); p.setPen(_pen(c, 1.8))
        (p.drawEllipse if kind == "spotlight_oval" else p.drawRect)(R(10, 10, 12, 12))
    elif kind == "magnify":
        p.setBrush(Qt.NoBrush); p.drawRect(R(3, 17, 9, 9)); p.drawRect(R(15, 4, 14, 14)); p.drawLine(12, 17, 15, 14)
    elif kind == "stamp":
        p.drawEllipse(R(5, 5, 22, 22)); p.drawArc(R(10, 11, 12, 11), 200 * 16, 140 * 16); p.drawPoint(12, 12); p.drawPoint(20, 12)
    elif kind == "eraser":
        p.setBrush(QColor(c)); p.drawPolygon(QPolygonF([QPointF(5, 20), QPointF(17, 6), QPointF(27, 14), QPointF(17, 26), QPointF(11, 26)]))
        p.setBrush(Qt.NoBrush); p.drawLine(12, 13, 22, 21)
    elif kind == "spark":
        p.setBrush(QColor(c)); p.setPen(Qt.NoPen)
        for cx, cy, r in ((14, 17, 10), (24, 8, 5)):
            pts = []
            for i in range(8):
                a = i * math.pi / 4 - math.pi / 2
                rr = r if i % 2 == 0 else r * 0.28
                pts.append(QPointF(cx + math.cos(a) * rr, cy + math.sin(a) * rr))
            p.drawPolygon(QPolygonF(pts))
    elif kind == "play":
        p.setBrush(QColor(c)); p.drawPolygon(QPolygonF([QPointF(10, 6), QPointF(10, 26), QPointF(26, 16)]))
    elif kind == "pause":
        p.setBrush(QColor(c)); p.drawRect(R(8, 7, 5, 18)); p.drawRect(R(19, 7, 5, 18))
    elif kind == "stepback":
        p.drawLine(9, 7, 9, 25); p.setBrush(QColor(c)); p.drawPolygon(QPolygonF([QPointF(25, 7), QPointF(25, 25), QPointF(12, 16)]))
    elif kind == "stepfwd":
        p.drawLine(23, 7, 23, 25); p.setBrush(QColor(c)); p.drawPolygon(QPolygonF([QPointF(7, 7), QPointF(7, 25), QPointF(20, 16)]))
    elif kind == "studio":                      # a picture with adjustment sliders under it
        p.drawRect(R(5, 4, 22, 14)); p.drawPolyline(QPolygonF([QPointF(6, 17), QPointF(12, 10), QPointF(16, 14), QPointF(20, 9), QPointF(26, 16)]))
        p.drawLine(5, 23, 27, 23); p.drawLine(5, 28, 27, 28)
        p.setBrush(QColor(c)); p.drawEllipse(R(9, 21, 4, 4)); p.drawEllipse(R(19, 26, 4, 4))
    elif kind == "video":
        p.drawRect(R(4, 8, 17, 16)); p.setBrush(QColor(c)); p.drawPolygon(QPolygonF([QPointF(23, 14), QPointF(28, 10), QPointF(28, 22), QPointF(23, 18)]))
    elif kind == "step":
        p.drawEllipse(R(5, 5, 22, 22)); f = QFont("Segoe UI"); f.setBold(True); f.setPixelSize(14); p.setFont(f)
        p.drawText(R(5, 5, 22, 22), Qt.AlignCenter, "1")
    elif kind == "highlight":
        col = QColor(c); col.setAlpha(110); p.fillRect(R(5, 9, 22, 14), col); p.drawRect(R(5, 9, 22, 14))
    elif kind == "blur":
        for i in range(3):
            for j in range(3):
                col = QColor(c); col.setAlpha(70 + ((i + j) % 2) * 150)
                p.fillRect(R(6 + i * 7, 6 + j * 7, 6, 6), col)
    elif kind == "redact":
        p.setBrush(QColor(c)); p.drawRect(R(5, 9, 22, 14))
    elif kind == "crop":
        p.drawLine(10, 4, 10, 22); p.drawLine(10, 22, 28, 22); p.drawLine(4, 10, 22, 10); p.drawLine(22, 10, 22, 28)
    elif kind == "picker":
        p.drawLine(9, 23, 20, 12); p.drawEllipse(R(19, 5, 8, 8)); p.drawLine(7, 25, 9, 23)
    elif kind == "ocr":
        for (x, y, dx, dy) in ((5, 5, 1, 1), (27, 5, -1, 1), (5, 27, 1, -1), (27, 27, -1, -1)):
            p.drawLine(x, y, x + 6 * dx, y); p.drawLine(x, y, x, y + 6 * dy)
        p.drawLine(11, 12, 21, 12); p.drawLine(11, 16, 21, 16); p.drawLine(11, 20, 17, 20)
    elif kind == "region":
        pen = _pen(c); pen.setStyle(Qt.DashLine); p.setPen(pen); p.drawRect(R(5, 7, 22, 18))
        p.setPen(_pen(c)); p.drawLine(16, 12, 16, 20); p.drawLine(12, 16, 20, 16)
    elif kind == "window":
        p.drawRect(R(5, 6, 22, 20)); p.drawLine(5, 12, 27, 12)
    elif kind == "element":
        pen = _pen(c); pen.setStyle(Qt.DashLine); p.setPen(pen); p.drawRect(R(4, 5, 24, 22))
        p.setPen(_pen(c)); p.drawRect(R(9, 11, 14, 8)); p.drawLine(16, 22, 20, 26); p.drawLine(16, 22, 16, 27)
    elif kind == "colorpick":
        p.drawEllipse(R(4, 4, 14, 14)); p.drawLine(15, 15, 27, 27); p.setBrush(QColor(c)); p.drawEllipse(R(9, 9, 4, 4))
    elif kind == "ruler":
        p.drawRect(R(3, 11, 26, 10))
        for x in (8, 13, 18, 23): p.drawLine(x, 11, x, 16)
    elif kind == "pin":
        p.drawRect(R(6, 6, 20, 17)); p.setBrush(QColor(c)); p.drawEllipse(R(13, 3, 6, 6)); p.drawLine(16, 23, 16, 29)
    elif kind == "fullscreen":
        p.drawRect(R(4, 6, 24, 16)); p.drawLine(16, 22, 16, 27); p.drawLine(10, 27, 22, 27)
    elif kind == "active":
        p.drawRect(R(5, 6, 22, 20)); p.drawLine(5, 12, 27, 12); p.setBrush(QColor(c)); p.drawEllipse(R(8, 7.5, 3, 3))
    elif kind == "freehand":
        pen = _pen(c); pen.setStyle(Qt.DashLine); p.setPen(pen)
        path = QPainterPath(QPointF(6, 20)); path.cubicTo(4, 6, 20, 4, 26, 12); path.cubicTo(30, 22, 14, 28, 6, 20)
        p.drawPath(path)
    elif kind == "scroll":
        p.drawRect(R(7, 4, 18, 24)); p.drawLine(16, 9, 16, 23); p.drawLine(12, 13, 16, 9); p.drawLine(20, 13, 16, 9)
        p.drawLine(12, 19, 16, 23); p.drawLine(20, 19, 16, 23)
    elif kind == "open":
        p.drawPath(_poly([(4, 9), (12, 9), (14, 12), (26, 12), (26, 25), (4, 25)]))
    elif kind == "save":
        p.drawRect(R(5, 5, 22, 22)); p.drawRect(R(10, 5, 12, 8)); p.drawRect(R(9, 18, 14, 9))
    elif kind == "copy":
        p.drawRect(R(11, 11, 15, 15)); p.drawPath(_poly([(8, 21), (6, 21), (6, 6), (21, 6), (21, 8)]))
    elif kind == "undo":
        path = QPainterPath(QPointF(9, 12)); path.cubicTo(24, 8, 28, 24, 14, 24)
        p.drawPath(path); p.drawLine(9, 12, 14, 7); p.drawLine(9, 12, 15, 15)
    elif kind == "redo":
        path = QPainterPath(QPointF(23, 12)); path.cubicTo(8, 8, 4, 24, 18, 24)
        p.drawPath(path); p.drawLine(23, 12, 18, 7); p.drawLine(23, 12, 17, 15)
    elif kind == "settings":
        p.drawEllipse(R(11, 11, 10, 10))
        for i in range(8):
            a = i * math.pi / 4
            p.drawLine(16 + math.cos(a) * 8, 16 + math.sin(a) * 8, 16 + math.cos(a) * 12, 16 + math.sin(a) * 12)
    elif kind == "trash":
        p.drawLine(7, 9, 25, 9); p.drawRect(R(10, 9, 12, 17)); p.drawLine(13, 6, 19, 6); p.drawLine(13, 13, 13, 22)
        p.drawLine(19, 13, 19, 22)
    elif kind in ("marquee", "sel_rect", "sel_square", "sel_ellipse", "sel_circle", "sel_freehand", "sel_lasso"):
        pen = _pen(c, 2.0); pen.setStyle(Qt.CustomDashLine); pen.setDashPattern([2, 1.6]); p.setPen(pen)
        if kind in ("marquee", "sel_rect"):
            p.drawRect(R(5, 8, 22, 16))
        elif kind == "sel_square":
            p.drawRect(R(7, 7, 18, 18))
        elif kind == "sel_ellipse":
            p.drawEllipse(R(4, 9, 24, 14))
        elif kind == "sel_circle":
            p.drawEllipse(R(6, 6, 20, 20))
        elif kind == "sel_freehand":
            path = QPainterPath(QPointF(8, 10))
            path.cubicTo(QPointF(16, 2), QPointF(29, 8), QPointF(25, 17))
            path.cubicTo(QPointF(22, 27), QPointF(9, 27), QPointF(7, 20))
            path.cubicTo(QPointF(5, 15), QPointF(10, 16), QPointF(8, 10))
            p.drawPath(path)
        else:
            p.drawPath(_poly([(6, 9), (21, 5), (27, 18), (15, 27), (8, 21)]))
        if kind == "marquee":
            p.setPen(_pen(c)); p.drawLine(20, 20, 27, 27); p.drawLine(20, 20, 20, 26); p.drawLine(20, 20, 26, 20)
    elif kind == "sel_wand":
        p.drawLine(6, 26, 19, 13)
        p.setBrush(QColor(c))
        p.drawPolygon(_star(22, 10, 6, 2.6))
    elif kind == "sel_smart":
        pen = _pen(c); pen.setStyle(Qt.DashLine); p.setPen(pen); p.drawRect(R(4, 5, 24, 22))
        p.setPen(_pen(c)); p.drawRect(R(9, 11, 14, 8)); p.drawLine(16, 22, 20, 26); p.drawLine(16, 22, 16, 27)
    elif kind == "app":
        p.setBrush(QColor("#1e88e5")); p.setPen(Qt.NoPen); p.drawRoundedRect(R(2, 2, 28, 28), 7, 7)
        p.setPen(QPen(QColor("#ffffff"), 2.4)); p.setBrush(Qt.NoBrush)
        for (x, y, dx, dy) in ((8, 8, 1, 1), (24, 8, -1, 1), (8, 24, 1, -1), (24, 24, -1, -1)):
            p.drawLine(x, y, x + 5 * dx, y); p.drawLine(x, y, x, y + 5 * dy)
        p.setBrush(QColor("#ffffff")); p.setPen(Qt.NoPen); p.drawEllipse(R(12.5, 12.5, 7, 7))


def _star(cx, cy, r1, r2, n=5):
    pts = []
    for i in range(n * 2):
        a = -math.pi / 2 + i * math.pi / n
        r = r1 if i % 2 == 0 else r2
        pts.append(QPointF(cx + math.cos(a) * r, cy + math.sin(a) * r))
    return QPolygonF(pts)


def _poly(pts):
    path = QPainterPath(QPointF(*pts[0]))
    for pt in pts[1:]:
        path.lineTo(QPointF(*pt))
    path.closeSubpath()
    return path


def icon(kind: str, color: str | None = None) -> QIcon:
    if color is None:
        from PySide6.QtWidgets import QApplication
        color = QApplication.palette().windowText().color().name() if QApplication.instance() else "#e6e6e6"
    key = (kind, color)
    if key in _cache:
        return _cache[key]
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2, 2)
    _draw(kind, p, color)
    p.end()
    ic = QIcon(pm)
    _cache[key] = ic
    return ic
