"""Dialog 'Sharpen and enlarge (AI)': before / after preview, strength, noise reduction, size, progress and cancel."""
import threading
import time

import numpy as np
from PIL import Image
from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSlider,
                               QSpinBox, QVBoxLayout, QWidget)

from . import enhance as X
from . import imaging
from .i18n import tr
from .jobs import Job


class CompareView(QWidget):
    """Shows the same part of the picture before (left) and after (right) with a line that can be dragged.
    Dragging anywhere else moves to another part of the picture."""
    moved = Signal()

    def __init__(self, src: QImage):
        super().__init__()
        self.src = src
        self.centre = QPointF(src.width() / 2, src.height() / 2)
        self._zoom = 2.0
        self.split = 0.5
        self.after = None               # (QImage, source rectangle)
        self._drag = None
        self.setMinimumSize(520, 400)
        self.setMouseTracking(True)

    @property
    def zoom(self) -> float:
        """Never shows more than one tile, so the whole visible part gets a preview."""
        n = X.TILE - 2 * X.PAD
        return max(self._zoom, self.width() / n, self.height() / n)

    def region(self) -> QRect:
        """The visible part, in pixels of the picture."""
        w = min(self.src.width(), max(1, int(np.ceil(self.width() / self.zoom - 1e-6))))
        h = min(self.src.height(), max(1, int(np.ceil(self.height() / self.zoom - 1e-6))))
        x = max(0, min(self.src.width() - w, round(self.centre.x() - w / 2)))
        y = max(0, min(self.src.height() - h, round(self.centre.y() - h / 2)))
        return QRect(x, y, w, h)

    def _origin(self, r: QRect) -> QPointF:
        return QPointF((self.width() - r.width() * self.zoom) / 2, (self.height() - r.height() * self.zoom) / 2)

    def _target(self, r: QRect, within: QRect) -> QRectF:
        o = self._origin(within)
        return QRectF(o.x() + (r.x() - within.x()) * self.zoom, o.y() + (r.y() - within.y()) * self.zoom,
                      r.width() * self.zoom, r.height() * self.zoom)

    def set_after(self, img, rect):
        self.after = (img, QRect(rect)) if img is not None else None
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#202024"))
        r = self.region()
        p.drawImage(self._target(r, r), self.src, QRectF(r))
        sx = self.width() * self.split
        if self.after:
            p.save()
            p.setClipRect(QRectF(sx, 0, self.width() - sx, self.height()))
            t = self._target(self.after[1], r)
            p.fillRect(t, QColor("#202024"))
            p.drawImage(t, self.after[0])
            p.restore()
        p.setPen(QPen(QColor(0, 0, 0, 160), 4))
        p.drawLine(QPointF(sx, 0), QPointF(sx, self.height()))
        p.setPen(QPen(QColor("white"), 2))
        p.drawLine(QPointF(sx, 0), QPointF(sx, self.height()))
        p.setBrush(QColor("white"))
        p.drawEllipse(QPointF(sx, self.height() / 2), 7, 7)
        fm = p.fontMetrics()
        for text, left in ((tr("Before"), True), (tr("After"), False)):
            w = fm.horizontalAdvance(text) + 14
            box = QRectF(8 if left else self.width() - w - 8, 8, w, fm.height() + 6)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 170))
            p.drawRoundedRect(box, 5, 5)
            p.setPen(QColor("white"))
            p.drawText(box, Qt.AlignCenter, text)

    def _on_line(self, x):
        return abs(x - self.width() * self.split) < 12

    def mousePressEvent(self, e):
        pos = e.position()
        self._drag = "line" if self._on_line(pos.x()) else (pos, QPointF(self.region().center()))

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self._drag == "line":
            self.split = max(0.02, min(0.98, pos.x() / max(1, self.width())))
            self.update()
        elif self._drag:
            start, c = self._drag
            self.centre = c - (pos - start) / self.zoom
            self.update()
        else:
            self.setCursor(Qt.SplitHCursor if self._on_line(pos.x()) else Qt.OpenHandCursor)

    def mouseReleaseEvent(self, _e):
        panned = self._drag and self._drag != "line"
        self._drag = None
        if panned:
            self.centre = QPointF(self.region().center())
            self.moved.emit()

    def wheelEvent(self, e):
        self._zoom = max(1.0, min(8.0, self.zoom * (1.25 if e.angleDelta().y() > 0 else 0.8)))
        self.update()
        self.moved.emit()

    def resizeEvent(self, _e):
        self.moved.emit()


class EnhanceDialog(QDialog):
    """After exec(): result (PIL picture) and label."""
    progress = Signal(float)

    def __init__(self, img: QImage, cfg, parent=None, flat: QImage | None = None):
        """flat: the picture with its drawings; used when enlarging, so the drawings follow along."""
        super().__init__(parent)
        self.setWindowTitle(tr("Sharpen and enlarge (AI)"))
        self.cfg = cfg
        self.base = imaging.qimage_to_pil(img)
        self.flat = imaging.qimage_to_pil(flat) if flat is not None else self.base
        self.result = None
        self.label = ""
        self._cancel = threading.Event()
        self._jobs = set()
        self._running = False
        self._closing = False
        self._pv_busy = False
        self._pv_again = False
        self._rate = None                # seconds per million source pixels, measured by the preview
        saved = cfg.get("enhance") or {}

        self.view = CompareView(img)
        self.what = QComboBox()
        for lbl, k in ((tr("Sharpen, same size"), 1), (tr("Enlarge 2x"), 2), (tr("Enlarge 3x"), 3), (tr("Enlarge 4x"), 4), (tr("Own width (px)..."), 0)):
            self.what.addItem(lbl, k)
        self.width_px = QSpinBox()
        self.width_px.setRange(img.width(), max(img.width(), 30000))
        self.width_px.setValue(img.width() * 2)
        self.width_px.setSuffix(" px")
        self.method = QComboBox()
        if X.ENGINE.available():
            self.method.addItem(tr("AI (on this computer)"), "ai")
        self.method.addItem(tr("Classic (fast, no AI)"), "classic")
        self.strength, self.l_strength = self._slider(0, 150, saved.get("strength", 100))
        self.denoise, self.l_denoise = self._slider(0, 100, saved.get("denoise", 50))
        self.what.setCurrentIndex(max(0, self.what.findData(saved.get("what", 1))))
        self.method.setCurrentIndex(max(0, self.method.findData(saved.get("method", "ai"))))

        f = QFormLayout()
        f.addRow(tr("Do this:"), self.what)
        self.lbl_width = QLabel(tr("Width:"))
        f.addRow(self.lbl_width, self.width_px)
        f.addRow(tr("Method:"), self.method)
        f.addRow(tr("Strength:"), self._row(self.strength, self.l_strength))
        f.addRow(tr("Noise reduction:"), self._row(self.denoise, self.l_denoise))
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.info.setMinimumHeight(self.info.fontMetrics().lineSpacing() * 3 + 12)
        self.hint = QLabel(tr("The AI guesses missing details. Very small or blurry text can turn into wrong letters - check it in the preview, or choose Classic."))
        if self.method.findData("ai") < 0:
            self.hint.setText(tr("The AI engine is not installed (pip install onnxruntime-directml). The classic method is used."))
            self.hint.setToolTip(X.ENGINE.error)
        self.hint.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        self.ok = QPushButton(tr("Apply"))
        self.ok.setDefault(True)
        self.no = QPushButton(tr("Cancel"))
        self.ok.clicked.connect(self.start)
        self.no.clicked.connect(self.reject)
        side = QVBoxLayout()
        side.addLayout(f)
        side.addWidget(self.info)
        side.addWidget(self.hint)
        side.addStretch(1)
        side.addWidget(self.bar)
        b = QHBoxLayout()
        b.addStretch(1)
        b.addWidget(self.ok)
        b.addWidget(self.no)
        side.addLayout(b)
        panel = QWidget()
        panel.setLayout(side)
        panel.setFixedWidth(360)
        left = QVBoxLayout()
        left.addWidget(self.view, 1)
        left.addWidget(QLabel(tr("Drag the white line to compare. Drag the picture to move, mouse wheel to zoom.")))
        lay = QHBoxLayout(self)
        lay.addLayout(left, 1)
        lay.addWidget(panel)
        self.resize(1080, 640)

        self._tm = QTimer(self)
        self._tm.setSingleShot(True)
        self._tm.setInterval(250)
        self._tm.timeout.connect(self._preview)
        for c in (self.what, self.method):
            c.currentIndexChanged.connect(self._changed)
        for s in (self.strength, self.denoise):
            s.valueChanged.connect(self._changed)
        self.width_px.valueChanged.connect(self._changed)
        self.view.moved.connect(self._tm.start)
        self.progress.connect(lambda v: self.bar.setValue(int(v * 1000)))
        self._changed()

    @staticmethod
    def _slider(lo, hi, v):
        s = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setValue(int(v))
        lb = QLabel(f"{s.value()}%")
        lb.setMinimumWidth(40)
        lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        s.valueChanged.connect(lambda x: lb.setText(f"{x}%"))
        return s, lb

    @staticmethod
    def _row(*widgets):
        r = QHBoxLayout()
        for w in widgets:
            r.addWidget(w)
        return r

    # ------------------------------------------------------------------ values
    def size_px(self):
        k = self.what.currentData()
        return X.target_size(self.base.width, self.base.height, k or 1, 0 if k else self.width_px.value())

    @property
    def im(self) -> Image.Image:
        same = self.what.currentData() == 1 or self.what.currentData() == 0 and self.width_px.value() == self.base.width
        return self.base if same else self.flat

    def _args(self):
        return self.method.currentData(), self.strength.value() / 100, self.denoise.value() / 100

    def _changed(self, *_):
        own = self.what.currentData() == 0
        self.width_px.setVisible(own)
        self.lbl_width.setVisible(own)
        self._show_info()
        self._tm.start()

    def _show_info(self):
        w, h = self.size_px()
        text = tr("Result: {w} x {h} pixels").replace("{w}", str(w)).replace("{h}", str(h))
        big = w * h > X.MAX_PIXELS
        self.ok.setEnabled(not big and not self._running)
        if big:
            text += "\n" + tr("Too large - the limit is 100 million pixels. Choose a smaller size.")
        elif self.method.currentData() == "ai" and self._rate is not None:
            sec = max(1, round(self._rate * self.im.width * self.im.height / 1e6))
            t = tr("{n} s").replace("{n}", str(sec)) if sec < 90 else tr("{n} min").replace("{n}", str(round(sec / 60)))
            dev = tr("graphics card") if X.ENGINE.device() == "gpu" else tr("processor")
            text += "\n" + tr("Estimated time: {t} ({device})").replace("{t}", t).replace("{device}", dev)
        self.info.setText(text)

    # ------------------------------------------------------------------ background work
    def _start(self, fn, done, error):
        j = Job(fn, parent=self)
        self._jobs.add(j)
        j.done.connect(done)
        j.error.connect(error)
        j.finished.connect(lambda: self._finished(j))
        j.start()

    def _finished(self, j):
        self._jobs.discard(j)
        if self._closing and not self._jobs:
            super().reject()

    def _preview(self):
        if self._running or self._closing:
            return
        if self._pv_busy:
            self._pv_again = True
            return
        r = self.view.region()
        n = X.TILE - 2 * X.PAD
        w, h = r.width(), r.height()     # at most one tile (see CompareView.zoom), so the preview is quick
        k = self.size_px()[0] / self.im.width
        # a margin of real picture around the part, so its edges look the same as in the finished picture
        m = 0 if self.method.currentData() == "ai" and (w == n or h == n) else 16
        big = r.adjusted(-m, -m, m, m).intersected(QRect(0, 0, self.im.width, self.im.height))
        if big.width() > n or big.height() > n:
            big = QRect(r)
        part = self.im.crop((big.x(), big.y(), big.x() + big.width(), big.y() + big.height()))
        size = X.target_size(part.width, part.height, k)
        args = self._args()
        self._pv_busy = True

        def work():
            if args[0] == "ai" and not X.ENGINE.device():
                X.enhance(part.crop((0, 0, 8, 8)), None, *args)          # loading must not count in the time
            t = time.perf_counter()
            out = X.enhance(part, size, *args)
            return out, time.perf_counter() - t

        def done(res):
            out, sec = res
            self._pv_busy = False
            if args[0] == "ai":
                self._rate = sec / (n * n / 1e6)
                self._show_info()
            self.view.set_after(imaging.pil_to_qimage(out), big)
            again()

        def bad(e):
            self._pv_busy = False
            self.info.setText("⚠️ " + tr(str(e)))
            again()

        def again():
            if self._pv_again:
                self._pv_again = False
                self._tm.start()
        self._start(work, done, bad)

    def start(self):
        if self._running:
            return
        self._running = True
        self._tm.stop()
        self._cancel.clear()
        self.bar.setValue(0)
        self.bar.show()
        for w in (self.ok, self.what, self.method, self.strength, self.denoise, self.width_px):
            w.setEnabled(False)
        im, size, args = self.im, self.size_px(), self._args()
        self.cfg.set("enhance", {"what": self.what.currentData(), "method": args[0], "strength": self.strength.value(), "denoise": self.denoise.value()})

        def work():
            return X.enhance(im, size, *args, self.progress.emit, self._cancel)

        def done(out):
            if self._closing:
                return
            self.result = out
            self.label = tr("Sharpened") if size == im.size else tr("Enlarged to {w} x {h}").replace("{w}", str(size[0])).replace("{h}", str(size[1]))
            self.accept()

        def bad(e):
            self._running = False
            self.bar.hide()
            for w in (self.what, self.method, self.strength, self.denoise, self.width_px):
                w.setEnabled(True)
            self._show_info()
            if not self._cancel.is_set():
                self.info.setText("⚠️ " + tr(str(e)))
        self._start(work, done, bad)

    def reject(self):
        """Cancel stops a running job first; a second click (or Cancel while idle) closes."""
        if self._running and not self._cancel.is_set():
            self._cancel.set()
            return
        self._cancel.set()
        if self._jobs:                   # a thread may not be destroyed while it works: close when it is done
            self._closing = True
            self.setEnabled(False)
            return
        super().reject()

    def closeEvent(self, e):
        if self._jobs:
            e.ignore()
            self._running = False
            self.reject()
        else:
            super().closeEvent(e)


def run(tab, cfg, parent) -> bool:
    """Opens the dialog for an editor or Image Studio tab and puts the result in the tab (Ctrl+Z undoes it)."""
    tab.cancel_crop()
    if hasattr(tab, "finish_local"):
        tab.finish_local()
    d = EnhanceDialog(tab.scene.base_image, cfg, parent, tab.scene.render_image() if tab.scene.ann_items() else None)
    ok = d.exec() == QDialog.DialogCode.Accepted and d.result is not None
    for j in list(d._jobs):              # a preview may still be working
        j.wait()
    d.deleteLater()
    if not ok:
        return False
    result = d.result
    tab.apply_op(lambda _im: result, d.label, result.size != tab.image_size())
    tab.view.fit()
    return True
