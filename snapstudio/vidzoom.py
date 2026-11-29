"""Zoom / camera moves for the video editor: zoom into a part of the picture for a while, optionally panning."""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
                               QLabel, QListWidget, QPushButton, QVBoxLayout, QWidget)

from . import videoengine as ve
from .i18n import tr


def _smooth(k: float) -> float:
    k = min(1.0, max(0.0, k))
    return k * k * (3 - 2 * k)


def _lerp_rect(a, b, u, W, H):
    """Interpolates centre and width; height follows the video's aspect ratio."""
    cx = (a[0] + a[2] / 2) * (1 - u) + (b[0] + b[2] / 2) * u
    cy = (a[1] + a[3] / 2) * (1 - u) + (b[1] + b[3] / 2) * u
    w = a[2] * (1 - u) + b[2] * u
    h = w * H / W
    x = min(max(0.0, cx - w / 2), max(0.0, W - w))
    y = min(max(0.0, cy - h / 2), max(0.0, H - h))
    return (x, y, w, h)


def _hold_rect(z, t, W, H):
    """Camera while zoomed in. Either glides from area a to area b, or follows 'keys' = [[t, cx, cy], ...]
    (stays on a point, then moves to the next one during the last 0.7 s before its time)."""
    a = tuple(z["a"])
    keys = z.get("keys")
    if keys:
        move = 0.7
        cx, cy = keys[0][1], keys[0][2]
        for k0, k1 in zip(keys, keys[1:]):
            if t >= k1[0]:
                cx, cy = k1[1], k1[2]
            elif t > k1[0] - move:
                u = _smooth((t - (k1[0] - move)) / move)
                cx, cy = k0[1] * (1 - u) + k1[1] * u, k0[2] * (1 - u) + k1[2] * u
                break
            else:
                cx, cy = k0[1], k0[2]
                break
        w = a[2]
        h = w * H / W
        return (min(max(0.0, cx - w / 2), max(0.0, W - w)), min(max(0.0, cy - h / 2), max(0.0, H - h)), w, h)
    b = tuple(z["b"]) if z.get("b") else a
    h0, h1 = z["t0"] + z.get("ease", 0.5), z["t1"] - z.get("ease", 0.5)
    return _lerp_rect(a, b, _smooth((t - h0) / max(1e-6, h1 - h0)), W, H)


def camera_at(zooms, t: float, W: int, H: int):
    """The visible part of the picture (x, y, w, h) at time t, or None when the whole picture is shown."""
    full = (0.0, 0.0, float(W), float(H))
    for z in zooms:
        t0, t1 = z["t0"], z["t1"]
        if not (t0 <= t <= t1):
            continue
        ease = max(0.01, min(float(z.get("ease", 0.5)), (t1 - t0) / 2))
        z = dict(z, ease=ease)
        h0, h1 = t0 + ease, t1 - ease
        if t < h0:
            r = _lerp_rect(full, _hold_rect(z, h0, W, H), _smooth((t - t0) / ease), W, H)
        elif t > h1:
            r = _lerp_rect(_hold_rect(z, h1, W, H), full, _smooth((t - h1) / ease), W, H)
        else:
            r = _hold_rect(z, t, W, H)
        if r[2] >= W - 0.5:
            return None
        return r
    return None


def apply_camera(img: QImage, cam):
    """Crops img (in place) to cam and scales it back to full size, smoothly."""
    src = img.copy()
    p = QPainter(img)
    p.setRenderHints(QPainter.SmoothPixmapTransform | QPainter.Antialiasing)
    p.drawImage(QRectF(0, 0, img.width(), img.height()), src, QRectF(*cam))
    p.end()


def default_rect(W, H, factor=2.0, cx=None, cy=None):
    w = W / factor
    h = w * H / W
    cx = W / 2 if cx is None else cx
    cy = H / 2 if cy is None else cy
    return [min(max(0.0, cx - w / 2), W - w), min(max(0.0, cy - h / 2), H - h), w, h]


# ------------------------------------------------------------------------------ UI
class RectPicker(QWidget):
    """Shows a frame; click = zoom area centred there (with the chosen factor), drag = draw the area."""
    changed = Signal(list)

    def __init__(self, W, H, parent=None):
        super().__init__(parent)
        self.W, self.H = W, H
        self.image = QImage()
        self.area = default_rect(W, H)
        self.factor = 2.0
        self._start = None
        self._drag = None
        self.setMinimumSize(420, 240)
        self.setCursor(Qt.CrossCursor)

    def set_image(self, img):
        self.image = img if img is not None else QImage()
        self.update()

    def _box(self):
        s = min(self.width() / self.W, self.height() / self.H)
        w, h = self.W * s, self.H * s
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h), s

    def _to_img(self, pt):
        box, s = self._box()
        return QPointF((pt.x() - box.x()) / s, (pt.y() - box.y()) / s)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#101216"))
        box, s = self._box()
        if not self.image.isNull():
            p.drawImage(box, self.image)
        r = QRectF(box.x() + self.area[0] * s, box.y() + self.area[1] * s, self.area[2] * s, self.area[3] * s)
        dim = QColor(0, 0, 0, 150)
        for part in (QRectF(box.x(), box.y(), box.width(), r.y() - box.y()),
                     QRectF(box.x(), r.bottom(), box.width(), box.bottom() - r.bottom()),
                     QRectF(box.x(), r.y(), r.x() - box.x(), r.height()),
                     QRectF(r.right(), r.y(), box.right() - r.right(), r.height())):
            p.fillRect(part, dim)
        p.setPen(QPen(QColor("#3ecf8e"), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r)

    def mousePressEvent(self, e):
        self._start = self._to_img(e.position())
        self._drag = False

    def mouseMoveEvent(self, e):
        if self._start is None:
            return
        cur = self._to_img(e.position())
        if abs(cur.x() - self._start.x()) * self._box()[1] > 6:
            self._drag = True
        if self._drag:
            w = max(self.W / 12, abs(cur.x() - self._start.x()))
            h = w * self.H / self.W
            x = self._start.x() if cur.x() >= self._start.x() else self._start.x() - w
            y = self._start.y() if cur.y() >= self._start.y() else self._start.y() - h
            self._set([min(max(0, x), self.W - w), min(max(0, y), self.H - h), w, h])

    def mouseReleaseEvent(self, e):
        if self._start is not None and not self._drag:
            self._set(default_rect(self.W, self.H, self.factor, self._start.x(), self._start.y()))
        self._start = None

    def _set(self, r):
        self.area = [float(v) for v in r]
        self.update()
        self.changed.emit(self.area)

    def set_rect(self, r):
        self.area = [float(v) for v in r]
        self.update()

    def set_factor(self, f):
        self.factor = f
        cx, cy = self.area[0] + self.area[2] / 2, self.area[1] + self.area[3] / 2
        self._set(default_rect(self.W, self.H, f, cx, cy))


def fmt(t):
    return f"{int(t // 60)}:{t % 60:04.1f}"


class ZoomDialog(QDialog):
    def __init__(self, tab, zooms, t_now, parent=None):
        super().__init__(parent)
        self.tab, self.info = tab, tab.info
        self.zooms = [dict(z, a=list(z["a"]), b=list(z["b"]) if z.get("b") else None) for z in zooms]   # keys (auto) are kept
        self.t_now = t_now
        self.setWindowTitle(tr("Zoom in the video"))
        self.resize(900, 560)
        W, H = self.info.w, self.info.h
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("Zoom into a part of the picture for a while. Click on the picture to zoom there, or drag an area. "
                                "Tick \"Move to a second area\" to let the camera glide from one place to another.")))
        row = QHBoxLayout()
        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.setMaximumWidth(220)
        self.list.currentRowChanged.connect(self._load)
        b_add, b_del = QPushButton(tr("Add zoom")), QPushButton(tr("Remove"))
        b_add.setAutoDefault(False)
        b_del.setAutoDefault(False)
        b_add.clicked.connect(self._add)
        b_del.clicked.connect(self._remove)
        left.addWidget(self.list, 1)
        left.addWidget(b_add)
        left.addWidget(b_del)
        row.addLayout(left)
        right = QVBoxLayout()
        f = QFormLayout()
        dur = self.info.duration

        def spin(lo, hi, step, suf=" s"):
            s = QDoubleSpinBox()
            s.setRange(lo, hi)
            s.setSingleStep(step)
            s.setDecimals(2)
            s.setSuffix(suf)
            return s
        self.t0, self.t1, self.ease = spin(0, dur, 0.5), spin(0, dur, 0.5), spin(0.05, 5, 0.1)
        self.factor = spin(1.1, 8, 0.25, " x")
        self.factor.setValue(2.0)
        self.factor.setToolTip(tr("How much to zoom in when you click on the picture"))
        f.addRow(tr("From:"), self.t0)
        f.addRow(tr("To:"), self.t1)
        f.addRow(tr("Zoom in / out takes:"), self.ease)
        f.addRow(tr("Zoom factor for clicks:"), self.factor)
        self.pan = QCheckBox(tr("Move to a second area"))
        self.which = QComboBox()
        self.which.addItem(tr("Editing: the first area"), 0)
        self.which.addItem(tr("Editing: the second area"), 1)
        self.which.setEnabled(False)
        f.addRow(self.pan)
        f.addRow(self.which)
        right.addLayout(f)
        self.picker = RectPicker(W, H)
        right.addWidget(self.picker, 1)
        row.addLayout(right, 1)
        lay.addLayout(row, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._loading = False
        self.t0.valueChanged.connect(self._edited)
        self.t1.valueChanged.connect(self._edited)
        self.ease.valueChanged.connect(self._edited)
        self.pan.toggled.connect(self._pan_toggled)
        self.which.currentIndexChanged.connect(lambda _: self._show_rect())
        self.factor.valueChanged.connect(self.picker.set_factor)
        self.picker.changed.connect(self._rect_edited)
        self._refresh()
        if self.zooms:
            self.list.setCurrentRow(0)
        else:
            self._add()

    def _refresh(self, keep=None):
        self.list.blockSignals(True)
        self.list.clear()
        for z in self.zooms:
            x = self.info.w / z["a"][2]
            self.list.addItem(f"{fmt(z['t0'])} - {fmt(z['t1'])}   {x:.1f}x" + ("  →" if z.get("b") else "") + ("  auto" if z.get("keys") else ""))
        self.list.blockSignals(False)
        if keep is not None and self.zooms:
            self.list.setCurrentRow(min(keep, len(self.zooms) - 1))

    def _cur(self):
        r = self.list.currentRow()
        return self.zooms[r] if 0 <= r < len(self.zooms) else None

    def _add(self):
        d = self.info.duration
        t0 = min(self.t_now, max(0.0, d - 1.0))
        self.zooms.append({"t0": round(t0, 2), "t1": round(min(d, t0 + 4.0), 2), "ease": 0.5,
                           "a": default_rect(self.info.w, self.info.h, 2.0), "b": None})
        self.zooms.sort(key=lambda z: z["t0"])
        i = next(i for i, z in enumerate(self.zooms) if z["t0"] == round(t0, 2))
        self._refresh(i)
        self._load(i)

    def _remove(self):
        r = self.list.currentRow()
        if 0 <= r < len(self.zooms):
            del self.zooms[r]
            self._refresh(r)

    def _load(self, r):
        z = self._cur()
        if z is None:
            return
        self._loading = True
        self.t0.setValue(z["t0"])
        self.t1.setValue(z["t1"])
        self.ease.setValue(z.get("ease", 0.5))
        self.pan.setChecked(bool(z.get("b")))
        self.which.setEnabled(bool(z.get("b")))
        self.which.setCurrentIndex(0)
        self._loading = False
        self.picker.set_image(ve.read_frame(self.info, min(self.info.duration - 0.05, z["t0"] + 0.1)))
        self._show_rect()

    def _show_rect(self):
        z = self._cur()
        if z is None:
            return
        self.picker.set_rect(z["b"] if self.which.currentData() == 1 and z.get("b") else z["a"])

    def _edited(self, *_):
        z = self._cur()
        if z is None or self._loading:
            return
        z["t0"], z["t1"], z["ease"] = self.t0.value(), max(self.t1.value(), self.t0.value() + 0.2), self.ease.value()
        r = self.list.currentRow()
        self._refresh(r)

    def _pan_toggled(self, on):
        z = self._cur()
        if z is None or self._loading:
            return
        self.which.setEnabled(on)
        if on and not z.get("b"):
            z["b"] = list(z["a"])
        if not on:
            z["b"] = None
            self.which.setCurrentIndex(0)
        self._refresh(self.list.currentRow())

    def _rect_edited(self, r):
        z = self._cur()
        if z is None:
            return
        z.pop("keys", None)                 # a hand-edited area replaces the automatic camera path
        if self.which.currentData() == 1 and z.get("b"):
            z["b"] = list(r)
        else:
            z["a"] = list(r)
            if z.get("b") is None:
                pass
        self._refresh(self.list.currentRow())

    def values(self):
        out = []
        for z in self.zooms:
            if z["t1"] - z["t0"] >= 0.2:
                out.append(z)
        return sorted(out, key=lambda z: z["t0"])


class ZoomMixin:
    """Mixed into VideoTab."""

    def edit_zoom(self):
        self.pause()
        d = ZoomDialog(self, self.zooms, self.t, self)
        if d.exec() == QDialog.Accepted:
            self.zooms = d.values()
            self.timeline.update()
            self._update_labels()
            self._apply_camera(self.t)

    def auto_zoom(self):
        from PySide6.QtWidgets import QMessageBox
        from .vidauto import AutoZoomDialog, load_events
        ev = load_events(self.path, self.info.w, self.info.h)
        if ev is None or not (ev["clicks"] or ev["cursor"]):
            QMessageBox.information(self, tr("Auto-zoom"), tr("This video has no saved pointer data. Auto-zoom works for videos "
                                                              "recorded with SnapStudio (Windows) while \"Save pointer movements and clicks\" was on."))
            return
        self.pause()
        d = AutoZoomDialog(ev, self.info.w, self.info.h, self.info.duration, self)
        if d.exec() == QDialog.Accepted:
            new = d.zooms()
            self.zooms = (new if d.replace.isChecked() else sorted(self.zooms + new, key=lambda z: z["t0"]))
            self.timeline.update()
            self._update_labels()
            self._apply_camera(self.t)

    def _apply_camera(self, t):
        """Preview: the editor view follows the camera while the playhead is inside a zoom."""
        chk = getattr(self, "chk_zoom", None)
        if chk is None:
            return
        cam = camera_at(self.zooms, t, self.info.w, self.info.h) if (chk.isChecked() and self.zooms) else None
        v = self.view
        if cam is None:
            if getattr(self, "_cam_on", False):
                self._cam_on = False
                v.fit()
            return
        if not getattr(self, "_cam_on", False):
            self._cam_on = True
        v.show_rect(QRectF(*cam))
