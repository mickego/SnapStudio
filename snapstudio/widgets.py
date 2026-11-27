from PySide6.QtCore import QPoint, QTimer, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPixmap, QImage
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget


class Toast(QWidget):
    """Small popup in the bottom-right corner with a thumbnail. Click to open."""
    clicked = Signal()

    def __init__(self, img: QImage | None, title: str, text: str, ms=4500):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet("Toast{background:#242424;border:1px solid #1e88e5;border-radius:8px;}"
                           "QLabel{color:#eee;}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 10, 12, 10)
        if img is not None and not img.isNull():
            th = QLabel()
            th.setPixmap(QPixmap.fromImage(img.scaled(180, 110, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
            lay.addWidget(th)
        col = QVBoxLayout()
        a = QLabel(f"<b>{title}</b>")
        b = QLabel(text + "<br><span style='color:#888'>Click to open</span>")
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

    def __init__(self, region_logical, screen_geo):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        from PySide6.QtWidgets import QPushButton
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet("RecordBar{background:#b71c1c;border-radius:8px;} QLabel{color:white;font-weight:bold;}"
                           "QPushButton{background:#fff;color:#b71c1c;border-radius:4px;padding:3px 10px;font-weight:bold;}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 6, 8, 6)
        self.lbl = QLabel("● REC 00:00")
        btn = QPushButton("■ Stop")
        btn.clicked.connect(self.stop_clicked)
        lay.addWidget(self.lbl); lay.addWidget(btn)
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

    def set_time(self, t: float):
        self.lbl.setText(f"● REC {int(t // 60):02d}:{int(t % 60):02d}")
