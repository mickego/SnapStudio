from PySide6.QtCore import QPoint, QRect, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from .i18n import tr


class Toast(QWidget):
    """Small popup in the bottom-right corner with a thumbnail. Click to open."""
    clicked = Signal()

    def __init__(self, img: QImage | None, title: str, text: str, ms=4500):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        from .theme import current
        c = current()
        self.setStyleSheet(f"Toast{{background:{c['surface']};border:1px solid {c['accent']};border-radius:14px;}}"
                           f"QLabel{{color:{c['text']};background:transparent;}}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 10, 12, 10)
        if img is not None and not img.isNull():
            th = QLabel()
            th.setPixmap(QPixmap.fromImage(img.scaled(180, 110, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
            lay.addWidget(th)
        col = QVBoxLayout()
        a = QLabel(f"<b>{title}</b>")
        b = QLabel(text + "<br><span style='color:#8d94a8'>Click to open</span>")
        b.setWordWrap(True)
        col.addWidget(a); col.addWidget(b)
        lay.addLayout(col)
        self.adjustSize()
        scr = QGuiApplication.primaryScreen().availableGeometry()
        self.move(scr.right() - self.width() - 16, scr.bottom() - self.height() - 16)
        QTimer.singleShot(ms, self.close)

    def mousePressEvent(self, e):
        self.clicked.emit()
        self.close()


class AreaFrame(QWidget):
    """A coloured frame drawn just OUTSIDE the chosen area, so you can see which area is being recorded /
    photographed. It lies outside the captured rectangle, so it never ends up in the video or the pictures.
    Normally mouse clicks go straight through it. With adjustable=True the frame can be grabbed while recording:
    drag an edge to MOVE the area, drag a corner to make it larger / smaller (the proportions are kept)."""
    rect_changed = Signal(object)                  # the new area, logical coordinates

    def __init__(self, region_logical, color="#d32f3f", adjustable=False):
        flags = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
        if not adjustable:
            flags |= Qt.WindowTransparentForInput
        super().__init__(None, flags)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.adjustable = adjustable
        self.T, self.M = (10, 3) if adjustable else (4, 3)       # thickness, gap to the captured area
        self.color = QColor(color)
        self.base = QColor(color)
        self.region = QRect(region_logical)
        self.aspect = max(0.1, region_logical.width() / max(1, region_logical.height()))
        self._drag = None
        self.setMouseTracking(adjustable)
        self._layout()

    @property
    def o(self):
        return self.T + self.M + 2                 # 2 px of air between the frame and the captured area

    def _layout(self):
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QRegion
        o = self.o
        self.setGeometry(self.region.adjusted(-o, -o, o, o))
        outer = QRect(0, 0, self.width(), self.height())
        inner = outer.adjusted(o - 2, o - 2, -(o - 2), -(o - 2))
        mid = outer.adjusted(self.M, self.M, -self.M, -self.M)
        reg = QRegion(mid).subtracted(QRegion(inner))
        if self.adjustable:                          # bigger square handles in the corners
            c = o - 2
            for x, y in ((0, 0), (self.width() - c, 0), (0, self.height() - c), (self.width() - c, self.height() - c)):
                reg = reg.united(QRegion(QRect(x, y, c, c)))
        self.setMask(reg)
        self.update()

    def set_color(self, c):
        self.base = QColor(c)
        self.color = QColor(c)
        self.update()

    def flash(self, ms=160):
        self.color = QColor("#ffffff")
        self.update()
        QTimer.singleShot(ms, lambda: (setattr(self, "color", QColor(self.base)), self.update()))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), self.color)
        if self.adjustable:
            c = self.o - 2
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#ffffff"))
            for x, y in ((0, 0), (self.width() - c, 0), (0, self.height() - c), (self.width() - c, self.height() - c)):
                p.drawRect(x + 2, y + 2, c - 4, c - 4)

    # ---- dragging
    def _corner_at(self, pos):
        c = self.o - 2
        left, right = pos.x() < c, pos.x() >= self.width() - c
        top, bottom = pos.y() < c, pos.y() >= self.height() - c
        if (left or right) and (top or bottom):
            return ("l" if left else "r") + ("t" if top else "b")
        return None

    def mouseMoveEvent(self, e):
        if not self.adjustable:
            return
        if self._drag is None:
            k = self._corner_at(e.position().toPoint())
            self.setCursor(Qt.SizeFDiagCursor if k in ("lt", "rb") else Qt.SizeBDiagCursor if k else Qt.SizeAllCursor)
            return
        mode, p0, base = self._drag
        g = e.globalPosition().toPoint()
        if mode == "move":
            self.region = base.translated(g - p0)
        else:
            ax = base.right() if mode[0] == "l" else base.left()            # the opposite corner stays put
            ay = base.bottom() if mode[1] == "t" else base.top()
            dx, dy = abs(g.x() - ax), abs(g.y() - ay)
            w = max(100, dx, int(dy * self.aspect))
            h = int(round(w / self.aspect))
            x = ax - w + 1 if mode[0] == "l" else ax
            y = ay - h + 1 if mode[1] == "t" else ay
            self.region = QRect(x, y, w, h)
        self._layout()
        self.rect_changed.emit(QRect(self.region))

    def mousePressEvent(self, e):
        if self.adjustable and e.button() == Qt.LeftButton:
            k = self._corner_at(e.position().toPoint())
            self._drag = (k or "move", e.globalPosition().toPoint(), QRect(self.region))

    def mouseReleaseEvent(self, _e):
        self._drag = None


class RecordBar(QWidget):
    stop_clicked = Signal()
    pause_clicked = Signal()

    def __init__(self, region_logical, screen_geo):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        from PySide6.QtWidgets import QPushButton
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("RecordBar{background:#d32f3f;border-radius:18px;} "
                           "QLabel{color:white;font-weight:bold;background:transparent;}"
                           "QPushButton{background:#fff;color:#d32f3f;border:0;border-radius:12px;padding:4px 14px;font-weight:bold;min-height:16px;}"
                           "QPushButton:hover{background:#ffe3e6;}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 6, 8, 6)
        self.lbl = QLabel("● REC 00:00")
        btn = QPushButton("■ Stop")
        btn.clicked.connect(self.stop_clicked)
        self.btn_pause = QPushButton(tr("⏸ Pause"))
        self.btn_pause.clicked.connect(self.pause_clicked)
        self.paused = False
        lay.addWidget(self.lbl); lay.addWidget(self.btn_pause); lay.addWidget(btn)
        self.adjustSize()
        self.visible_ok = self._place(region_logical, screen_geo)

    def _place(self, region, geo):
        from PySide6.QtCore import QRect
        w, h = self.width(), self.height()
        cands = [QPoint(geo.center().x() - w // 2, geo.top() + 6), QPoint(geo.right() - w - 8, geo.top() + 6),
                 QPoint(geo.left() + 8, geo.top() + 6), QPoint(geo.center().x() - w // 2, geo.bottom() - h - 6),
                 QPoint(geo.right() - w - 8, geo.bottom() - h - 6), QPoint(geo.left() + 8, geo.bottom() - h - 6)]
        for p in cands:
            if not QRect(p.x(), p.y(), w, h).adjusted(-6, -6, 6, 6).intersects(region):
                self.move(p)
                return True
        return False

    def set_saving(self):
        self.lbl.setText("Saving the recording...")
        for b in self.findChildren(type(self.layout().itemAt(2).widget())):
            b.setEnabled(False)
            b.setText("...")
        self.adjustSize()

    def set_time(self, t: float):
        self._t = t
        self._show()

    def _show(self):
        t = getattr(self, "_t", 0.0)
        txt = tr("⏸ PAUSED") if self.paused else tr("● REC")
        self.lbl.setText(f"{txt} {int(t // 60):02d}:{int(t % 60):02d}")

    def set_paused(self, on: bool):
        self.paused = on
        self.btn_pause.setText(tr("▶ Resume") if on else tr("⏸ Pause"))
        self.setStyleSheet(self.styleSheet().replace("#d32f3f;border-radius:18px", "#e08a00;border-radius:18px") if on
                           else self.styleSheet().replace("#e08a00;border-radius:18px", "#d32f3f;border-radius:18px"))
        self._show()
        self.adjustSize()
