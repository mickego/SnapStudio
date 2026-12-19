from PySide6.QtCore import QPoint, QTimer, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPixmap, QImage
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
