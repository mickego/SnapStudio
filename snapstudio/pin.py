"""Pin to screen: a captured image floats above all other windows like a sticky note."""
from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QCursor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QWidget

from .i18n import tr

_PINS: list = []


class PinWindow(QWidget):
    """Drag with the left button, mouse wheel = zoom, Ctrl+wheel = transparency, double-click or Esc = close,
    right-click = menu (copy, save, edit, transparency, close)."""
    edit_requested = Signal(QImage)
    closed = Signal(object)

    def __init__(self, img: QImage, title: str = ""):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.img = QImage(img)
        self.pm = QPixmap.fromImage(self.img)
        self.scale = 1.0
        self._drag = None
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(title or "Pinned")
        self.setToolTip(tr("Drag to move, mouse wheel to zoom, Ctrl+wheel for transparency, double-click to close"))
        self.setFocusPolicy(Qt.StrongFocus)
        self.setWindowOpacity(1.0)
        # never bigger than 80 % of the screen at first
        scr = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        av = scr.availableGeometry()
        dpr = scr.devicePixelRatio()
        w, h = img.width() / dpr, img.height() / dpr
        k = min(1.0, av.width() * 0.8 / max(1, w), av.height() * 0.8 / max(1, h))
        self.scale = k
        self._resize()
        self.move(av.center() - QPoint(self.width() // 2, self.height() // 2))
        _PINS.append(self)

    def _resize(self):
        dpr = (QApplication.primaryScreen().devicePixelRatio() or 1.0)
        self.resize(max(24, int(self.img.width() / dpr * self.scale)), max(24, int(self.img.height() / dpr * self.scale)))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(self.rect(), self.pm)
        p.setPen(QPen(QColor(0, 176, 255, 200), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
        elif e.button() == Qt.RightButton:
            self._menu(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None

    def mouseDoubleClickEvent(self, e):
        self.close()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close()

    def wheelEvent(self, e):
        d = e.angleDelta().y()
        if e.modifiers() & Qt.ControlModifier:
            self.setWindowOpacity(min(1.0, max(0.15, self.windowOpacity() + (0.08 if d > 0 else -0.08))))
        else:
            old_c = self.geometry().center()
            self.scale = min(8.0, max(0.1, self.scale * (1.12 if d > 0 else 1 / 1.12)))
            self._resize()
            g = self.geometry(); g.moveCenter(old_c); self.setGeometry(g)
        e.accept()

    def _menu(self, pos):
        m = QMenu(self)
        m.addAction(tr("Copy"), lambda: QApplication.clipboard().setImage(self.img))
        m.addAction(tr("Save as..."), self._save)
        m.addAction(tr("Open in the editor"), lambda: self.edit_requested.emit(self.img))
        m.addSeparator()
        om = m.addMenu(tr("Transparency"))
        for pct in (100, 80, 60, 40, 25):
            a = QAction(f"{pct} %", om)
            a.triggered.connect(lambda _=False, v=pct: self.setWindowOpacity(v / 100.0))
            om.addAction(a)
        zm = m.addMenu(tr("Size"))
        for pct in (25, 50, 75, 100, 150, 200):
            a = QAction(f"{pct} %", zm)
            a.triggered.connect(lambda _=False, v=pct: self._set_scale(v / 100.0))
            zm.addAction(a)
        m.addSeparator()
        m.addAction(tr("Close"), self.close)
        m.addAction(tr("Close all pinned"), close_all)
        m.exec(pos)

    def _set_scale(self, s):
        c = self.geometry().center()
        self.scale = s
        self._resize()
        g = self.geometry(); g.moveCenter(c); self.setGeometry(g)

    def _save(self):
        path, _ = QFileDialog.getSaveFileName(self, tr("Save as..."), "pinned.png", "PNG (*.png);;JPEG (*.jpg)")
        if path:
            self.img.save(path)

    def closeEvent(self, e):
        if self in _PINS:
            _PINS.remove(self)
        self.closed.emit(self)
        super().closeEvent(e)


def close_all():
    for w in list(_PINS):
        w.close()


def count() -> int:
    return len(_PINS)
