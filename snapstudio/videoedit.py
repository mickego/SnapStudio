"""Video editor tab: annotations with time ranges, opacity and fades on a timeline; exports a new video."""
import os
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QKeySequence, QPainter, QPen, QPixmap, QPolygonF, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel, QMenu, QMessageBox, QProgressDialog,
                               QPushButton, QScrollArea, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import imaging, videoengine as ve
from .i18n import tr
from . import clipmodel
from . import vidgrade as vg
from .editor import EditorScene, EditorTab
from .icons import icon
from .items import AnnBase, TextItem, item_from_dict
from .theme import current
from .vidtrack_ui import TrackMixin
from .vidgrade_ui import GradeMixin
from .vidzoom import ZoomMixin, camera_at, apply_camera
from . import vidtrack

DEFAULT_LEN = 3.0      # seconds a new annotation is shown
DEFAULT_FADE = 0.25


def fmt_t(t: float, ms=True) -> str:
    t = max(0.0, t)
    m, s = divmod(t, 60)
    return f"{int(m):02d}:{s:05.2f}" if ms else f"{int(m):02d}:{int(s):02d}"


# ============================================================================== scene
class VideoScene(EditorScene):
    """Editor scene whose base image is the current video frame; undo only tracks annotations."""

    def snapshot(self) -> dict:
        return {"img": None, "step": self.step, "items": [i.to_dict() for i in self.ann_items()]}

    def restore(self, snap: dict):
        self.clear_crop()
        for it in list(self.ann_items()):
            self.removeItem(it)
        self.step = snap["step"]
        for d in snap["items"]:
            it = item_from_dict(d)
            self.addItem(it)
            self._z = max(self._z, it.zValue())
        self.update()

    def set_frame(self, img: QImage):
        """Fast base replacement (same size) - keeps the item coordinates."""
        self.base_image = img
        self.base_item.setPixmap(QPixmap.fromImage(img))
        for it in self.ann_items():
            if getattr(it, "kind", "") == "blur" and it.isVisible():
                it.update()

    def commit(self):
        # a tracked item that was dragged at the current time: keep the correction as the new base position
        t = getattr(self, "cur_t", None)
        if t is not None:
            for it in self.ann_items():
                tr = it.props.get("track")
                if tr:
                    dx, dy = vidtrack.track_offset(tr, t)
                    it.props["track_base"] = [it.pos().x() - dx, it.pos().y() - dy]
        super().commit()

    def apply_time(self, t: float, duration: float, preview=True) -> bool:
        any_visible = False
        self.cur_t = t
        grab = self.mouseGrabberItem()
        for it in self.ann_items():
            tr = it.props.get("track")
            if tr and it is not grab:
                b = it.props.get("track_base", [0.0, 0.0])
                dx, dy = vidtrack.track_offset(tr, t)
                if abs(it.pos().x() - (b[0] + dx)) > 0.01 or abs(it.pos().y() - (b[1] + dy)) > 0.01:
                    it.setPos(b[0] + dx, b[1] + dy)
            a = ve.item_alpha(it.props, t, duration)
            ghost = preview and it.isSelected() and a <= 0.003
            it.setVisible(a > 0.003 or ghost)
            it.setOpacity(0.28 if ghost else a)
            any_visible = any_visible or a > 0.003
        cb = getattr(self, "on_time", None)
        if preview and cb is not None:
            cb(t)
        return any_visible


# ============================================================================== timeline
class TimelineWidget(QWidget):
    seek = Signal(float)
    timing_changed = Signal()       # live while dragging
    timing_committed = Signal()     # mouse released after editing
    trim_changed = Signal()
    context = Signal(object, object)   # item, global pos

    RULER = 30
    CLIPLANE = 28
    LANE = 22
    PAD = 14
    EDGE = 6

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.setMouseTracking(True)
        self.setMinimumHeight(self.RULER + self.CLIPLANE + self.LANE + 6)
        self._drag = None
        self._last_clip = None
        self._dirty = False
        self._lanes = []

    # ---- geometry
    def dur(self) -> float:
        return max(0.001, self.tab.info.duration)

    def x_of(self, t: float) -> float:
        return self.PAD + t / self.dur() * (self.width() - 2 * self.PAD)

    def t_of(self, x: float) -> float:
        return min(max(0.0, (x - self.PAD) / max(1, self.width() - 2 * self.PAD) * self.dur()), self.dur())

    def refresh(self):
        self._lanes = self.tab.scene.ann_items()
        self._lanes.sort(key=lambda i: (float(i.props.get("t_start", 0)), i.zValue()))
        self.setMinimumHeight(self.TOP + max(1, len(self._lanes)) * self.LANE + 8)
        self.update()

    def _span(self, it):
        d = self.dur()
        ts = max(0.0, float(it.props.get("t_start", 0.0)))
        te = min(d, float(it.props.get("t_end", d)))
        return ts, max(ts, te)

    @property
    def TOP(self):
        return self.RULER + self.CLIPLANE

    def _lane_y(self, i):
        return self.TOP + i * self.LANE

    def _bar_rect(self, i, it) -> QRectF:
        ts, te = self._span(it)
        return QRectF(self.x_of(ts), self._lane_y(i) + 3, max(4.0, self.x_of(te) - self.x_of(ts)), self.LANE - 6)

    # ---- painting
    def paintEvent(self, ev):
        c = current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(c["surface"]))
        tab = self.tab
        # speed ranges
        for a, b, sp in getattr(tab, "speed_segments", ()):
            xa, xb = self.x_of(a), self.x_of(b)
            col = (QColor("#ff4d4f") if sp <= 0 else QColor("#8d94a8") if abs(sp - 1) < 1e-3
                   else (QColor("#3aa0ff") if sp < 1 else QColor("#ff9f43")))
            band = QColor(col); band.setAlpha(45)
            p.fillRect(QRectF(xa, 0, xb - xa, h), band)
            if sp <= 0:                                           # hatch the removed part
                p.setPen(QPen(QColor(255, 77, 79, 120), 1))
                x = xa
                while x < xb:
                    p.drawLine(QPointF(x, h), QPointF(min(x + h, xb), max(0.0, h - (min(x + h, xb) - x))))
                    x += 8
        for z in getattr(tab, "zooms", ()):
            xa, xb = self.x_of(z["t0"]), self.x_of(z["t1"])
            col = QColor("#3ecf8e")
            band = QColor(col); band.setAlpha(38)
            p.fillRect(QRectF(xa, 0, xb - xa, h), band)
            lab = f"zoom {tab.info.w / z['a'][2]:.1f}x"
            f2 = QFont(self.font()); f2.setPixelSize(10); f2.setBold(True); p.setFont(f2)
            tw = p.fontMetrics().horizontalAdvance(lab) + 8
            p.setPen(Qt.NoPen); p.setBrush(col)
            p.drawRoundedRect(QRectF(xa + 2, 17, min(tw, max(10, xb - xa - 4)), 13), 4, 4)
            p.setPen(QColor("#101010")); p.drawText(QPointF(xa + 6, 27), lab)
        # lanes background
        for i, it in enumerate(self._lanes):
            y = self._lane_y(i)
            if it.isSelected():
                p.fillRect(0, y, w, self.LANE, QColor(c["accent"]).darker(300) if c["dark"] else QColor(c["surface3"]))
            elif i % 2:
                p.fillRect(0, y, w, self.LANE, QColor(c["surface2"]))
        # ruler ticks
        p.setPen(QColor(c["muted"]))
        f = QFont(self.font()); f.setPixelSize(10); p.setFont(f)
        span_px = max(1, w - 2 * self.PAD)
        steps = (0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800)
        step = next((s for s in steps if s / self.dur() * span_px >= 70), steps[-1])
        t = 0.0
        while t <= self.dur() + 1e-6:
            x = self.x_of(t)
            p.drawLine(QPointF(x, self.RULER - 9), QPointF(x, self.RULER - 2))
            p.drawText(QPointF(x + 3, self.RULER - 12), fmt_t(t, ms=step < 1))
            t += step
        p.setPen(QPen(QColor(c["border"]), 1))
        p.drawLine(0, self.RULER - 1, w, self.RULER - 1)
        self._paint_clips(p, c, w)
        # bars
        for i, it in enumerate(self._lanes):
            r = self._bar_rect(i, it)
            col = QColor(it.props.get("fill", "#ffeb3b") if it.kind == "bubble" or it.props.get("fill_on")
                         else it.props.get("color", "#e53935"))
            if not col.isValid():
                col = QColor("#e53935")
            ts, te = self._span(it)
            fi = min(float(it.props.get("fade_in", 0)), te - ts)
            fo = min(float(it.props.get("fade_out", 0)), te - ts)
            base = QColor(col); base.setAlpha(70)
            p.setPen(Qt.NoPen); p.setBrush(base)
            p.drawRoundedRect(r, 5, 5)
            op = max(0.1, it.props.get("opacity", 100) / 100.0)
            top = r.bottom() - r.height() * op
            fx_in = self.x_of(ts + fi) - r.left()
            fx_out = r.right() - self.x_of(te - fo)
            env = QPolygonF([QPointF(r.left(), r.bottom()), QPointF(r.left() + fx_in, top),
                             QPointF(r.right() - fx_out, top), QPointF(r.right(), r.bottom())])
            solid = QColor(col); solid.setAlpha(210)
            p.setBrush(solid)
            p.save(); p.setClipRect(r); p.drawPolygon(env); p.restore()
            p.setPen(QPen(QColor(c["accent"]) if it.isSelected() else col.darker(130), 2 if it.isSelected() else 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r, 5, 5)
            label = self._label(it)
            p.setPen(QColor("#ffffff") if solid.lightness() < 150 else QColor("#101010"))
            fm = p.fontMetrics()
            p.save(); p.setClipRect(r.adjusted(3, 0, -3, 0))
            p.drawText(QPointF(r.left() + 6, r.center().y() + fm.ascent() / 2 - 1), label)
            p.restore()
        if not self._lanes:
            p.setPen(QColor(c["muted"]))
            p.drawText(QPointF(self.PAD, self.TOP + 17),
                       tr("Draw on the video (text, boxes, arrows, bubbles...) - each item gets its own bar here."))
        # trim shading
        shade = QColor(0, 0, 0, 110 if c["dark"] else 60)
        x_in, x_out = self.x_of(tab.trim_in), self.x_of(tab.trim_out)
        p.fillRect(QRectF(0, 0, x_in, h), shade)
        p.fillRect(QRectF(x_out, 0, w - x_out, h), shade)
        for x, left in ((x_in, True), (x_out, False)):
            p.setPen(Qt.NoPen); p.setBrush(QColor("#f5a623"))
            d = 1 if left else -1
            p.drawPolygon(QPolygonF([QPointF(x, 0), QPointF(x + 9 * d, 0), QPointF(x, 12)]))
            p.setPen(QPen(QColor("#f5a623"), 1)); p.drawLine(QPointF(x, 0), QPointF(x, h))
        # playhead
        x = self.x_of(tab.t)
        p.setPen(QPen(QColor("#ff4d5a"), 2)); p.drawLine(QPointF(x, 0), QPointF(x, h))
        p.setPen(Qt.NoPen); p.setBrush(QColor("#ff4d5a"))
        p.drawPolygon(QPolygonF([QPointF(x - 6, 0), QPointF(x + 6, 0), QPointF(x, 10)]))

    # ---- clips between the markers
    def _clip_color(self, sp):
        return (QColor("#ff4d4f") if sp <= 0 else QColor("#8d94a8") if abs(sp - 1) < 1e-3
                else (QColor("#3aa0ff") if sp < 1 else QColor("#ff9f43")))

    def _paint_clips(self, p, c, w):
        tab = self.tab
        y0, hh = self.RULER, self.CLIPLANE
        p.fillRect(0, y0, w, hh, QColor(c["surface2"]))
        cl = tab.clip_list()
        f = QFont(self.font()); f.setPixelSize(11); f.setBold(True); p.setFont(f)
        for i, (a, b, sp) in enumerate(cl):
            r = QRectF(self.x_of(a) + 1, y0 + 3, max(2.0, self.x_of(b) - self.x_of(a) - 2), hh - 6)
            col = self._clip_color(sp)
            sel = tab.clip_is_selected(a, b)
            fill = QColor(col); fill.setAlpha(150 if sel else 80)
            p.setPen(QPen(QColor(c["accent"]), 2.5) if sel else QPen(col.darker(120), 1))
            p.setBrush(fill)
            p.drawRoundedRect(r, 5, 5)
            if sp <= 0:
                p.save(); p.setClipRect(r); p.setPen(QPen(QColor(255, 77, 79, 150), 1))
                x = r.left() - r.height()
                while x < r.right():
                    p.drawLine(QPointF(x, r.bottom()), QPointF(x + r.height(), r.top())); x += 7
                p.restore()
            lab = tr("cut") if sp <= 0 else f"{sp:.3g}x"
            if r.width() > 62:
                lab += f"  {b - a:.1f}s"
            if vg.own(tab.grades, a, b):                          # a stripe: this clip has adjustments of its own
                p.fillRect(QRectF(r.left() + 3, r.bottom() - 4, r.width() - 6, 3), QColor(c["accent"]))
            p.setPen(QColor(c["text"]))
            p.save(); p.setClipRect(r.adjusted(3, 0, -3, 0))
            p.drawText(QPointF(r.left() + 6, r.center().y() + p.fontMetrics().ascent() / 2 - 1), lab)
            p.restore()
        if len(cl) == 1:
            p.setPen(QColor(c["muted"]))
            f2 = QFont(self.font()); f2.setPixelSize(10); p.setFont(f2)
            p.drawText(QPointF(self.PAD + 80, y0 + hh / 2 + 4), tr("Press M (or double-click the ruler) to place markers; right-click a clip for speed / cut"))
        for a, b, _ in cl[1:]:                                     # markers
            x = self.x_of(a)
            p.setPen(QPen(QColor("#ffd60a"), 2)); p.drawLine(QPointF(x, y0), QPointF(x, y0 + hh))
            p.setPen(Qt.NoPen); p.setBrush(QColor("#ffd60a"))
            p.drawPolygon(QPolygonF([QPointF(x - 5, y0), QPointF(x + 5, y0), QPointF(x, y0 + 8)]))

    @staticmethod
    def _label(it) -> str:
        if isinstance(it, TextItem):
            return "T  " + it.toPlainText().replace("\n", " ")[:40]
        txt = it.props.get("text") if it.kind == "bubble" else ""
        return it.kind + (f"  {txt}" if txt else "")

    # ---- mouse
    def _hit(self, pos):
        if pos.y() < self.TOP:
            return None, None
        i = int((pos.y() - self.TOP) // self.LANE)
        if 0 <= i < len(self._lanes):
            it = self._lanes[i]
            r = self._bar_rect(i, it)
            if abs(pos.x() - r.left()) <= self.EDGE and r.adjusted(-self.EDGE, 0, self.EDGE, 0).contains(pos):
                return it, "start"
            if abs(pos.x() - r.right()) <= self.EDGE and r.adjusted(-self.EDGE, 0, self.EDGE, 0).contains(pos):
                return it, "end"
            if r.contains(pos):
                return it, "move"
        return None, None

    def mousePressEvent(self, e):
        pos = e.position()
        in_clips = self.RULER <= pos.y() < self.TOP
        if e.button() == Qt.RightButton and (in_clips or pos.y() < self.RULER):
            self.tab.timeline_menu(self.t_of(pos.x()), in_clips, e.globalPosition().toPoint())
            return
        if e.button() == Qt.LeftButton and in_clips:
            tab = self.tab
            hit = clipmodel.nearest_boundary(tab.speed_segments, tab.marks(), self.dur(), self.t_of(pos.x()),
                                             6 / max(1, self.width() - 2 * self.PAD) * self.dur())
            if hit is not None:
                self._drag = ("marker", hit, 0.0, 0.0)
                tab.clip_sel = []
                return
            t = self.t_of(pos.x())
            cl = tab.clip_list()
            idx = next((i for i, (a, b, _) in enumerate(cl) if a <= t <= b), None)
            if idx is not None:
                tab.click_clip(idx, bool(e.modifiers() & Qt.ControlModifier), bool(e.modifiers() & Qt.ShiftModifier))
                self.seek.emit(cl[idx][0])
            self._drag = ("none", None, 0.0, 0.0)
            return
        if e.button() == Qt.RightButton:
            it, _ = self._hit(pos)
            if it is not None:
                self._select(it)
                self.context.emit(it, e.globalPosition().toPoint())
            return
        if e.button() != Qt.LeftButton:
            return
        if pos.y() < self.RULER:
            for key, t in (("in", self.tab.trim_in), ("out", self.tab.trim_out)):
                if abs(pos.x() - self.x_of(t)) <= 8 and pos.y() < 16:
                    self._drag = (key, None, 0.0, 0.0)
                    return
            self._drag = ("head", None, 0.0, 0.0)
            self.seek.emit(self.t_of(pos.x()))
            return
        it, part = self._hit(pos)
        if it is None:
            self.tab.scene.clearSelection()
            self._drag = ("head", None, 0.0, 0.0)
            self.seek.emit(self.t_of(pos.x()))
            return
        self._select(it, additive=bool(e.modifiers() & Qt.ControlModifier))
        ts, te = self._span(it)
        self._drag = (part, it, self.t_of(pos.x()), 0.0, ts, te)
        self._dirty = False

    def _select(self, it, additive=False):
        if not additive:
            self.tab.scene.clearSelection()
        it.setSelected(True)

    def mouseMoveEvent(self, e):
        pos = e.position()
        d = self._drag
        if d is None:
            if self.RULER <= pos.y() < self.TOP:
                near = clipmodel.nearest_boundary(self.tab.speed_segments, self.tab.marks(), self.dur(), self.t_of(pos.x()),
                                                  6 / max(1, self.width() - 2 * self.PAD) * self.dur())
                self.setCursor(Qt.SizeHorCursor if near is not None else Qt.PointingHandCursor)
                return
            it, part = self._hit(pos)
            self.setCursor(Qt.SizeHorCursor if part in ("start", "end") else
                           (Qt.OpenHandCursor if part == "move" else Qt.ArrowCursor))
            return
        kind = d[0]
        t = self.t_of(pos.x())
        if kind == "none":
            return
        if kind == "marker":
            new = self.tab.move_marker(d[1], t)
            self._drag = ("marker", new, 0.0, 0.0)
            self.update()
            return
        if kind == "head":
            self.seek.emit(t)
        elif kind in ("in", "out"):
            if kind == "in":
                self.tab.trim_in = min(t, self.tab.trim_out - 0.05)
            else:
                self.tab.trim_out = max(t, self.tab.trim_in + 0.05)
            self.trim_changed.emit()
            self.update()
        else:
            it, t0, _, ts, te = d[1], d[2], d[3], d[4], d[5]
            dt = t - t0
            dur = self.dur()
            if kind == "move":
                length = te - ts
                ns = min(max(0.0, ts + dt), dur - length)
                it.props["t_start"], it.props["t_end"] = round(ns, 3), round(ns + length, 3)
            elif kind == "start":
                it.props["t_start"] = round(min(max(0.0, ts + dt), te - 0.05), 3)
                it.props["t_end"] = round(te, 3)
            elif kind == "end":
                it.props["t_end"] = round(max(min(dur, te + dt), ts + 0.05), 3)
                it.props["t_start"] = round(ts, 3)
            self._dirty = True
            self.timing_changed.emit()
            self.update()

    def mouseDoubleClickEvent(self, e):
        pos = e.position()
        if e.button() == Qt.LeftButton and pos.y() < self.RULER:
            self.tab.add_marker_at(self.t_of(pos.x()))
            return
        super().mouseDoubleClickEvent(e)

    def mouseReleaseEvent(self, e):
        d, self._drag = self._drag, None
        if d and d[0] in ("move", "start", "end") and getattr(self, "_dirty", False):
            self.timing_committed.emit()


# ============================================================================== speed segments
class SpeedDialog(QDialog):
    """Table of time ranges with their own speed (everything else plays at the base speed)."""

    def __init__(self, segments, duration, playhead, trim_in, trim_out, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Speed changes and cuts")
        self.duration, self.playhead = duration, playhead
        self.resize(560, 360)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(tr('Give a time range its own speed, or cut it out. Outside the ranges the film plays at normal speed.') + "\n" + tr('Example: 15-20 s at 0.333x (a third of normal speed), 35-50 s at 2x (twice as fast). Speed "Cut" (the lowest value) removes that part from the film.')))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr("From (s)"), tr("To (s)"), tr("Speed")])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        v.addWidget(self.table, 1)
        row = QHBoxLayout()
        b_add = QPushButton("Add range"); b_cut = QPushButton("Add cut"); b_rm = QPushButton("Remove selected")
        b_add.clicked.connect(lambda: self.add_row(self.playhead, min(duration, self.playhead + 5.0), 0.5))
        b_cut.setToolTip("Add a part that will be removed from the film")
        b_cut.clicked.connect(lambda: self.add_row(self.playhead, min(duration, self.playhead + 3.0), 0.0))
        b_rm.clicked.connect(self._remove)
        row.addWidget(b_add); row.addWidget(b_cut); row.addWidget(b_rm); row.addStretch(1)
        self.lbl = QLabel("")
        row.addWidget(self.lbl)
        v.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        v.addWidget(bb)
        for a, b, sp in segments:
            self.add_row(a, b, sp)
        self._upd()

    def add_row(self, a, b, sp):
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, (val, lo, hi, dec, suf) in enumerate(((a, 0, self.duration, 2, " s"), (b, 0, self.duration, 2, " s"),
                                                     (sp, 0.0, 20, 3, " x"))):
            s = QDoubleSpinBox(); s.setRange(lo, hi); s.setDecimals(dec); s.setSuffix(suf)
            if c == 2:
                s.setSpecialValueText(tr("Cut (remove)"))
                s.setMinimum(0.0)
            s.setSingleStep(0.25 if c == 2 else 0.5); s.setValue(val)
            s.valueChanged.connect(self._upd)
            self.table.setCellWidget(r, c, s)
        self._upd()

    def _remove(self):
        for r in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(r)
        self._upd()

    def values(self):
        out = []
        for r in range(self.table.rowCount()):
            a, b, sp = (self.table.cellWidget(r, c).value() for c in range(3))
            if b - a >= 0.05:
                out.append((round(a, 3), round(b, 3), round(sp, 4)))
        return sorted(out)

    def _upd(self, *_):
        vals = self.values()
        if not vals:
            self.lbl.setText("")
            return
        m = ve.build_speed_map(0.0, self.duration, 1.0, vals)
        self.lbl.setText(f"Whole film: {self.duration:.1f} s -> {ve.out_length(m):.1f} s")

    def _ok(self):
        vals = self.values()
        for (a1, b1, _), (a2, b2, _) in zip(vals, vals[1:]):
            if a2 < b1 - 1e-6:
                QMessageBox.warning(self, "Speed changes",
                                    f"The ranges {a1:.2f}-{b1:.2f} s and {a2:.2f}-{b2:.2f} s overlap.")
                return
        self.accept()


class ClipsDialog(QDialog):
    """Length and speed for every selected clip, and the transition between them."""

    def __init__(self, clips, fps, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Make a video of the selected clips"))
        self.resize(640, 440)
        self.clips = clips
        v = QVBoxLayout(self)
        v.addWidget(QLabel(tr("The clips play in time order. Length = how much of the clip is used (from its start). "
                              "Speed can be chosen from the list or typed, e.g. 0.25, 0.5, 1, 1.25, 1.5, 2.")))
        self.table = QTableWidget(len(clips), 4)
        self.table.setHorizontalHeaderLabels([tr("Clip"), tr("Length (s)"), tr("Speed"), tr("Result")])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 160); self.table.setColumnWidth(1, 110); self.table.setColumnWidth(2, 120)
        self.len_w, self.spd_w, self.res_w = [], [], []
        for r, (a, b, sp) in enumerate(clips):
            self.table.setItem(r, 0, QTableWidgetItem(f"{r + 1}:  {fmt_t(a)} - {fmt_t(b)}"))
            ls = QDoubleSpinBox(); ls.setRange(0.1, max(0.1, b - a)); ls.setDecimals(2); ls.setSingleStep(0.5)
            ls.setValue(b - a); ls.setSuffix(" s")
            cb = QComboBox(); cb.setEditable(True)
            for x in clipmodel.SPEEDS:
                cb.addItem(f"{x:g}x", x)
            cb.setCurrentText(f"{(sp if sp > 0 else 1.0):g}x")
            res = QLabel("")
            ls.valueChanged.connect(self._upd); cb.editTextChanged.connect(self._upd)
            self.table.setCellWidget(r, 1, ls); self.table.setCellWidget(r, 2, cb); self.table.setCellWidget(r, 3, res)
            self.len_w.append(ls); self.spd_w.append(cb); self.res_w.append(res)
        v.addWidget(self.table, 1)
        f = QFormLayout()
        self.join = QComboBox()
        for lbl, val in ((tr("Hard cut"), "none"), (tr("Dissolve (soft blend)"), "dissolve"),
                         (tr("Flash (white)"), "flash"), (tr("Fade in from black"), "black")):
            self.join.addItem(lbl, val)
        self.join.setCurrentIndex(1)
        self.jdur = QDoubleSpinBox(); self.jdur.setRange(0.1, 3.0); self.jdur.setSingleStep(0.1); self.jdur.setDecimals(1)
        self.jdur.setValue(0.5); self.jdur.setSuffix(" s")
        self.join.currentIndexChanged.connect(lambda *_: self.jdur.setEnabled(self.join.currentData() != "none"))
        f.addRow(tr("Between the clips:"), self.join); f.addRow(tr("Transition length:"), self.jdur)
        self.total = QLabel("")
        f.addRow(tr("Total length:"), self.total)
        v.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(tr("Continue to export..."))
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._upd()

    @staticmethod
    def _speed_of(cb):
        try:
            return min(20.0, max(0.05, float(cb.currentText().lower().replace("x", "").replace(",", ".").strip())))
        except ValueError:
            return None

    def _upd(self, *_):
        tot = 0.0
        for ls, cb, res in zip(self.len_w, self.spd_w, self.res_w):
            sp = self._speed_of(cb)
            if sp is None:
                res.setText("?")
                continue
            o = ls.value() / sp
            tot += o
            res.setText(f"{o:.1f} s")
        self.total.setText(f"{tot:.1f} s")

    def _ok(self):
        if any(self._speed_of(cb) is None for cb in self.spd_w):
            QMessageBox.warning(self, self.windowTitle(), tr("Check the speed values."))
            return
        self.accept()

    def values(self):
        chosen = [(a, b, ls.value(), self._speed_of(cb)) for (a, b, _), ls, cb in zip(self.clips, self.len_w, self.spd_w)]
        return chosen, self.join.currentData(), self.jdur.value()


# ============================================================================== export dialog
class ExportVideoDialog(QDialog):
    def __init__(self, info: ve.VideoInfo, t_in: float, t_out: float, segments=(), parent=None):
        super().__init__(parent)
        self.segments = tuple(segments)
        self.t_in, self.t_out = t_in, t_out
        self.setWindowTitle("Export video")
        f = QFormLayout(self)
        self.fmt = QComboBox(); self.fmt.addItems(["MP4 (H.264)", "WebM (VP9)", "Animated GIF"])
        self.q = QComboBox(); self.q.addItems(["High quality", "Balanced", "Small file"]); self.q.setCurrentIndex(1)
        self.audio = QCheckBox("Keep the audio"); self.audio.setChecked(info.has_audio)
        self.audio.setEnabled(info.has_audio)
        self._has_audio = info.has_audio
        self.gfps = QSpinBox(); self.gfps.setRange(5, 30); self.gfps.setValue(15); self.gfps.setSuffix(" fps")
        self.gw = QSpinBox(); self.gw.setRange(120, 3840); self.gw.setValue(min(800, info.w)); self.gw.setSuffix(" px wide")
        f.addRow("Format:", self.fmt)
        f.addRow("Quality:", self.q)
        f.addRow("", self.audio)
        self.speed = QDoubleSpinBox(); self.speed.setRange(0.1, 10.0); self.speed.setDecimals(3)
        self.speed.setSingleStep(0.25); self.speed.setValue(1.0); self.speed.setSuffix(" x")
        self.speed.setToolTip("Below 1 = slow motion (longer film), above 1 = faster (shorter film)")
        self.newlen = QDoubleSpinBox(); self.newlen.setRange(0.5, 36000); self.newlen.setDecimals(1)
        self.newlen.setSuffix(" s"); self.newlen.setValue(max(0.5, t_out - t_in))
        self.smooth = QCheckBox("Smooth slow motion (interpolate frames - slower export)")
        self._src = max(0.05, t_out - t_in)
        f.addRow(tr("Base speed:") if segments else tr("Speed:"), self.speed)
        f.addRow("New length:", self.newlen)
        self.newlen.setEnabled(not segments)
        self.outlen = QLabel("")
        f.addRow("", self.smooth)
        self.speed.valueChanged.connect(self._speed_changed)
        self.newlen.valueChanged.connect(self._len_changed)
        self.join = QComboBox()
        self.join.addItems([tr("Hard cut"), tr("Dissolve (soft blend)"), tr("Flash (white)"), tr("Fade in from black")])
        self.join_dur = QDoubleSpinBox(); self.join_dur.setRange(0.1, 3.0); self.join_dur.setSingleStep(0.1)
        self.join_dur.setDecimals(1); self.join_dur.setValue(0.4); self.join_dur.setSuffix(" s")
        has_cut = any(s[2] <= 0 for s in segments)
        self.join.setEnabled(has_cut); self.join_dur.setEnabled(has_cut)
        self.join.setToolTip("What the viewer sees where a cut-out part has been removed")
        f.addRow("Where parts are joined:", self.join)
        f.addRow("Transition length:", self.join_dur)
        f.addRow("GIF speed:", self.gfps)
        f.addRow("GIF size:", self.gw)
        f.addRow(QLabel(f"{tr('Range:')} {fmt_t(t_in)} - {fmt_t(t_out)}  ({t_out - t_in:.1f} s)  {info.w} x {info.h}"
                        + (f"\n{len(segments)} " + tr("speed range(s) set") if segments else "")))
        f.addRow("Result:", self.outlen)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Export")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.fmt.currentIndexChanged.connect(self._upd)
        self.join.currentIndexChanged.connect(lambda *_: self.join_dur.setEnabled(has_cut and self.join.currentIndex() > 0))
        self.join_dur.setEnabled(False)
        self._upd()
        self._refresh_len()

    def _speed_changed(self, v):
        if not self.segments:
            self.newlen.blockSignals(True); self.newlen.setValue(self._src / max(v, 0.01)); self.newlen.blockSignals(False)
        self._refresh_len()

    def _len_changed(self, v):
        sp = min(max(self._src / max(v, 0.01), 0.1), 10.0)
        self.speed.blockSignals(True); self.speed.setValue(round(sp, 3)); self.speed.blockSignals(False)
        self._refresh_len()

    def _refresh_len(self):
        m = ve.build_speed_map(self.t_in, self.t_out, self.speed.value(), self.segments)
        self.outlen.setText(f"{ve.out_length(m):.1f} s")
        self.smooth.setEnabled(any(0 < sp < 0.99 for _, _, sp in m))

    def _upd(self):
        gif = self.fmt.currentIndex() == 2
        self.gfps.setEnabled(gif); self.gw.setEnabled(gif)
        self.q.setEnabled(not gif)
        self.audio.setEnabled(not gif and self._has_audio)

    def options(self, info, t_in, t_out) -> ve.ExportOptions:
        fmt = ("mp4", "webm", "gif")[self.fmt.currentIndex()]
        crf = (17, 21, 27)[self.q.currentIndex()]
        return ve.ExportOptions(fmt, crf, self.audio.isChecked() and info.has_audio, self.gfps.value(),
                                self.gw.value(), t_in, t_out, self.speed.value(),
                                self.smooth.isChecked(), self.segments,
                                ("none", "dissolve", "flash", "black")[self.join.currentIndex()], self.join_dur.value())

    def extension(self):
        return ("mp4", "webm", "gif")[self.fmt.currentIndex()]


# ============================================================================== tab
class VideoTab(GradeMixin, ZoomMixin, TrackMixin, EditorTab):
    """EditorTab for a video: the canvas shows the current frame, annotations live in time."""
    is_video = True

    def __init__(self, path: str, props: dict | None = None):
        info = ve.probe(path)
        first = ve.read_frame(info, 0.0)
        if first is None:
            raise RuntimeError("Could not decode the first frame.")
        super().__init__(first, os.path.basename(path), path, props)
        self.info = info
        self.t = 0.0
        self.trim_in = 0.0
        self.trim_out = info.duration
        self.playing = False
        self._play = None
        self._play_t0 = None
        self._audio_started = False
        self.apreview = None
        if self.info.has_audio:
            from .vidaudio import AudioPreview
            ap = AudioPreview(self.path)
            self.apreview = ap if ap.ok else None
        self._pend = None
        self._play_start = 0.0
        self._exporting = False
        self.init_grades(first)
        self.speed_segments = []
        self.markers = []            # extra boundaries between clips (times, seconds)
        self.clip_sel = []           # selected clips as (from, to)
        self._clip_anchor = None
        self.zooms = []
        self._cam_on = False
        self.scene.on_time = self._apply_camera
        self.saved_idx = 0          # nothing to save until annotations are added
        self.crop_bar.hide()
        self.scene.apply_time(0.0, self.info.duration)

        self.seeker = ve.SeekWorker(self.info, self)
        self.seeker.frame.connect(self._frame_ready)
        self.seeker.start()
        self._pending_seek = None
        self._commit_timer = QTimer(self); self._commit_timer.setSingleShot(True)
        self._commit_timer.timeout.connect(self.scene.commit)
        self._play_timer = QTimer(self); self._play_timer.setInterval(10)
        self._play_timer.timeout.connect(self._tick)

        lay = self.layout()
        lay.addWidget(self._build_transport())
        self.timeline = TimelineWidget(self)
        self.timeline.seek.connect(self.seek_to)
        self.timeline.timing_changed.connect(self._timing_live)
        self.timeline.timing_committed.connect(self._timing_committed)
        self.timeline.trim_changed.connect(self._trim_changed)
        self.timeline.context.connect(self._bar_menu)
        sa = QScrollArea(); sa.setWidgetResizable(True); sa.setWidget(self.timeline)
        sa.setFrameShape(QScrollArea.NoFrame)
        self.tl_scroll = sa
        lay.addWidget(sa)
        lay.setStretchFactor(self.view, 1)
        lay.addWidget(self._build_timing_panel())
        self.scene.selectionChanged.connect(self._selection_changed)
        self.state_changed.connect(self._after_state)
        for key, fn in ((",", lambda: self.step_frames(-1)), (".", lambda: self.step_frames(1)),
                        ("K", self.toggle_play), ("[", self.set_in_here), ("]", self.set_out_here),
                        ("M", self.add_marker_here), ("X", self.toggle_cut_selected), ("Shift+M", self.remove_marker_near)):
            sc = QShortcut(QKeySequence(key), self); sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        self._refresh_timeline()
        self._update_labels()
        self._selection_changed()

    def make_scene(self, image):
        return VideoScene(image)

    # ---- UI parts
    def _build_transport(self) -> QWidget:
        w = QWidget(); rows = QVBoxLayout(w); rows.setContentsMargins(10, 6, 10, 2); rows.setSpacing(4)
        h, h2 = QHBoxLayout(), QHBoxLayout()               # two rows: one would be wider than many screens
        rows.addLayout(h); rows.addLayout(h2)
        def btn(ic, tip, fn, text=""):
            b = QPushButton(icon(ic), text); b.setProperty("ik", ic); b.setToolTip(tip); b.clicked.connect(fn)
            b.setIconSize(QSize(18, 18)); return b
        self.b_back = btn("stepback", "Previous frame  ( , )", lambda: self.step_frames(-1))
        self.b_play = btn("play", "Play / pause  ( K )", self.toggle_play)
        self.b_fwd = btn("stepfwd", "Next frame  ( . )", lambda: self.step_frames(1))
        self.lbl_time = QLabel("00:00.00 / 00:00.00"); self.lbl_time.setMinimumWidth(150)
        f = self.lbl_time.font(); f.setBold(True); self.lbl_time.setFont(f)
        self.b_in = QPushButton("Trim start  [ "); self.b_in.setToolTip("Start the exported video here  ( [ )")
        self.b_out = QPushButton("Trim end  ] "); self.b_out.setToolTip("End the exported video here  ( ] )")
        self.b_trim_clear = QPushButton("Whole video")
        self.lbl_trim = QLabel("")
        self.b_in.clicked.connect(self.set_in_here); self.b_out.clicked.connect(self.set_out_here)
        self.b_trim_clear.clicked.connect(self.clear_trim)
        self.b_hide = QPushButton("Hide text...")
        self.b_hide.setToolTip("Find personal numbers, e-mail addresses and other sensitive text in the whole film and blur it")
        self.b_hide.clicked.connect(self.hide_text_dialog)
        self.b_zoom = QPushButton("Zoom...")
        self.b_zoom.setToolTip("Zoom into a part of the picture for a while (camera moves)")
        self.b_zoom.clicked.connect(self.edit_zoom)
        self.b_autozoom = QPushButton("Auto-zoom...")
        self.b_autozoom.setToolTip("Create zoom areas automatically from the clicks and pointer movements saved with a recording")
        self.b_autozoom.clicked.connect(self.auto_zoom)
        self.chk_sound = QCheckBox("Sound")
        self.chk_sound.setChecked(True)
        self.chk_sound.setToolTip("Play the film's sound while previewing")
        self.chk_sound.setVisible(bool(self.info.has_audio))
        self.chk_sound.toggled.connect(lambda on: self.apreview and self.apreview.set_enabled(on))
        self.chk_zoom = QCheckBox("Preview zoom")
        self.chk_zoom.setChecked(True)
        self.chk_zoom.setToolTip("Let the editor view follow the zoom while you play or scrub")
        self.chk_zoom.toggled.connect(lambda _: self._apply_camera(self.t))
        self.b_marker = QPushButton("＋ Marker  M")
        self.b_marker.setToolTip("Place a marker at the playhead. The markers divide the film into clips: click a clip on the "
                                 "timeline, right-click it to cut it out or change its speed. Ctrl/Shift+click selects several.")
        self.b_marker.clicked.connect(self.add_marker_here)
        self.b_gen = QPushButton("Video from clips...")
        self.b_gen.setToolTip("Make a new video of the selected clips: choose the length, speed and transition for each clip")
        self.b_gen.clicked.connect(self.generate_from_clips)
        self.b_adjust = QPushButton(icon("studio"), " Adjustments"); self.b_adjust.setProperty("ik", "studio")
        self.b_adjust.setCheckable(True)
        self.b_adjust.setToolTip("Light, colour, sharpness and your presets from Image Studio - for the whole film or single clips  ( Ctrl+I )")
        self.b_adjust.clicked.connect(lambda on: self.show_adjust(on))
        self.b_speed = QPushButton("Speed / cut...")
        self.b_speed.setToolTip("Slow motion / fast forward for parts of the film")
        self.b_speed.clicked.connect(self.edit_speed)
        self.b_frame = QPushButton("Save frame..."); self.b_frame.clicked.connect(self.save_frame)
        self.b_parts = QPushButton("Export parts...")
        self.b_parts.setToolTip("Save the parts between the cuts (or every marked part) as separate files")
        self.b_parts.clicked.connect(self.export_parts)
        self.b_export = QPushButton(icon("video"), "  Export video...")
        self.b_export.setDefault(True); self.b_export.clicked.connect(lambda: self.export_dialog())
        for x in (self.b_back, self.b_play, self.b_fwd, self.lbl_time, self.b_in, self.b_out, self.b_trim_clear,
                  self.lbl_trim):
            h.addWidget(x)
        h.addStretch(1)
        h.addWidget(self.chk_sound); h.addWidget(self.chk_zoom); h.addWidget(self.b_export)
        for x in (self.b_adjust, self.b_marker, self.b_speed, self.b_gen, self.b_zoom, self.b_autozoom, self.b_hide,
                  self.b_frame, self.b_parts):
            h2.addWidget(x)
        h2.addStretch(1)
        return w

    def _build_timing_panel(self) -> QWidget:
        w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(10, 2, 10, 8)
        self.sel_lbl = QLabel("Selected item:")
        def sp(lo, hi, tip, suffix=" s", dec=2, step=0.1):
            s = QDoubleSpinBox(); s.setRange(lo, hi); s.setDecimals(dec); s.setSingleStep(step); s.setSuffix(suffix)
            s.setToolTip(tip); return s
        d = self.info.duration
        self.s_from = sp(0, d, "Show from")
        self.s_to = sp(0, d, "Show until")
        self.s_fin = sp(0, 30, "Fade in duration")
        self.s_fout = sp(0, 30, "Fade out duration")
        self.s_op = sp(5, 100, "Opacity of the item (when fully visible)", suffix=" %", dec=0, step=5)
        for lbl, s in (("From", self.s_from), ("to", self.s_to), ("Fade in", self.s_fin), ("Fade out", self.s_fout),
                       ("Opacity", self.s_op)):
            s.valueChanged.connect(self._spin_changed)
        self.b_set_from = QPushButton("From = now"); self.b_set_to = QPushButton("To = now")
        self.b_whole = QPushButton("Whole video")
        self.b_set_from.clicked.connect(lambda: self._set_timing(t_start=self.t))
        self.b_set_to.clicked.connect(lambda: self._set_timing(t_end=self.t))
        self.b_whole.clicked.connect(lambda: self._set_timing(t_start=0.0, t_end=self.info.duration))
        h.addWidget(self.sel_lbl)
        for lbl, s in (("From", self.s_from), ("to", self.s_to), ("Fade in", self.s_fin), ("Fade out", self.s_fout),
                       ("Opacity", self.s_op)):
            h.addWidget(QLabel(lbl)); h.addWidget(s)
        h.addWidget(self.b_set_from); h.addWidget(self.b_set_to); h.addWidget(self.b_whole)
        self.b_follow = QPushButton("Follow object")
        self.b_follow.setToolTip("Make the selected item follow the picture content under it (for blurs, boxes, arrows ...)")
        self.b_follow.clicked.connect(self.follow_selected)
        self.b_unfollow = QPushButton("Stop following")
        self.b_unfollow.clicked.connect(self.stop_following)
        h.addWidget(self.b_follow); h.addWidget(self.b_unfollow)
        h.addStretch(1)
        self.timing_panel = w
        return w

    # ---- time / frames
    def seek_to(self, t: float, fetch=True):
        self.t = min(max(0.0, t), self.info.duration)
        if self.playing:
            self.pause()
        self.scene.apply_time(self.t, self.info.duration)
        if fetch:
            self.seeker.request(self.t)
        self._update_labels()
        self.timeline.update()

    def step_frames(self, n: int):
        self.seek_to(round(self.t * self.info.fps + n) / self.info.fps)

    def _frame_ready(self, t, img):
        if self.playing or abs(t - self.t) > 1.0 / self.info.fps:
            return
        if img.size() == self.scene.base_image.size():
            self.show_raw(img, t)

    def toggle_play(self):
        self.pause() if self.playing else self.play()

    def play(self):
        if self._exporting:
            return
        if self.t >= self.trim_out - 0.05 or self.t < self.trim_in - 1e-6:
            self.t = self.trim_in
        self.begin_play()
        self._play = ve.PlayThread(self.info, self.t, self.trim_out, self, self.grade_fn(fast=True))
        self._play.start()
        self._play_start = self.t
        self._play_t0 = None
        self._pend = None
        self._audio_started = False
        self.playing = True
        self.b_play.setIcon(icon("pause")); self.b_play.setProperty("ik", "pause")
        self._play_timer.start()

    def pause(self):
        if not self.playing:
            return
        self.playing = False
        self._play_timer.stop()
        if self.apreview:
            self.apreview.stop()
        if self._play:
            self._play.stop()
            self._play = None
        self.b_play.setIcon(icon("play")); self.b_play.setProperty("ik", "play")
        self.scene.apply_time(self.t, self.info.duration)
        self.seeker.request(self.t)            # the exact frame, with every adjustment

    def _next_pending(self, pl):
        if self._pend is None:
            try:
                item = pl.q.get_nowait()
            except Exception:
                return None
            self._pend = item if item is not None else "end"
        return self._pend

    def _tick(self):
        pl = self._play
        if pl is None:
            return
        if self._play_t0 is None:           # start the clock when the first frame is ready
            if self._next_pending(pl) is None:
                return
            self._play_t0 = time.monotonic()
            if self.apreview and not self._audio_started:
                self._audio_started = True
                self.apreview.play(self._play_start)
        target = int((time.monotonic() - self._play_t0) * self.info.fps)
        frame = None
        ended = False
        while True:
            pend = self._next_pending(pl)
            if pend is None:
                break
            if isinstance(pend, str):
                ended = True
                break
            if pend[0] > target:
                break
            frame, self._pend = pend, None
        if frame is not None:
            i, buf = frame
            self.t = min(self._play_start + i / self.info.fps, self.trim_out)
            if self.apreview and i % 15 == 0:
                self.apreview.sync(self.t)
            self.scene.set_frame(ve.image_from_buf(buf, self.info.w, self.info.h))
            self.scene.apply_time(self.t, self.info.duration)
            self._update_labels()
            self.timeline.update()
        if ended:
            self.pause()

    def _update_labels(self):
        self.lbl_time.setText(f"{fmt_t(self.t)} / {fmt_t(self.info.duration)}")
        whole = self.trim_in <= 1e-3 and self.trim_out >= self.info.duration - 1e-3
        txt = "" if whole else f"  Export range {fmt_t(self.trim_in)} - {fmt_t(self.trim_out)}"
        if self.speed_segments:
            n_cut = sum(1 for s in self.speed_segments if s[2] <= 0)
            txt += f"  {len(self.speed_segments) - n_cut} speed range(s)" + (f"  {n_cut} cut(s)" if n_cut else "")
        if self.zooms:
            txt += f"  {len(self.zooms)} zoom(s)"
        self.lbl_trim.setText(txt)

    # ---- speed ranges
    def edit_speed(self):
        self.pause()
        d = SpeedDialog(self.speed_segments, self.info.duration, self.t, self.trim_in, self.trim_out, self)
        if d.exec() == QDialog.Accepted:
            self.speed_segments = clipmodel.normalize(d.values())
            self.clip_sel = []
            self.timeline.update()
            self._update_labels()

    # ---- markers and clips
    def clip_list(self):
        return clipmodel.clips(self.speed_segments, self.marks(), self.info.duration)

    def clip_is_selected(self, a, b) -> bool:
        m = (a + b) / 2
        return any(x - 1e-6 <= m <= y + 1e-6 for x, y in self.clip_sel)

    def selected_clips(self):
        return [c for c in self.clip_list() if self.clip_is_selected(c[0], c[1])]

    def _clips_changed(self):
        self.timeline.update()
        self._update_labels()

    def click_clip(self, idx, ctrl=False, shift=False):
        cl = self.clip_list()
        a, b, _ = cl[idx]
        if shift and self._clip_anchor is not None:
            lo, hi = sorted((self._clip_anchor, idx))
            self.clip_sel = [(cl[i][0], cl[i][1]) for i in range(lo, hi + 1)]
        elif ctrl:
            if self.clip_is_selected(a, b):
                self.clip_sel = [r for r in self.clip_sel if not (r[0] - 1e-6 <= (a + b) / 2 <= r[1] + 1e-6)]
            else:
                self.clip_sel = self.clip_sel + [(a, b)]
            self._clip_anchor = idx
        else:
            self.clip_sel = [(a, b)]
            self._clip_anchor = idx
        self.timeline.update()

    def add_marker_here(self):
        self.add_marker_at(self.t)

    def add_marker_at(self, t):
        self.markers, ok = clipmodel.add_marker(self.markers, t, self.info.duration)
        if ok:
            self._clips_changed()
        else:
            self.status.emit("A marker is already here (or too close to the start/end).")

    def move_marker(self, old, new):
        self.speed_segments, self.markers, n = clipmodel.move_boundary(self.speed_segments, self.marks(),
                                                                        self.info.duration, old, new)
        self.map_grades(lambda s: vg.moved(s, old, n))
        self._clips_changed()
        return n

    def remove_marker_near(self):
        p = clipmodel.nearest_boundary(self.speed_segments, self.marks(), self.info.duration, self.t, 1e9)
        if p is not None:
            self.remove_marker_at(p)

    def remove_marker_at(self, t):
        cl = self.clip_list()
        i = next((i for i in range(1, len(cl)) if abs(cl[i][0] - t) < 1e-3), None)
        self.speed_segments, self.markers = clipmodel.remove_boundary(self.speed_segments, self.marks(),
                                                                      self.info.duration, t)
        if i is not None:
            self.map_grades(lambda s: vg.joined(s, cl[i - 1][0], t, cl[i][1]))
        self.clip_sel = []
        self._clips_changed()

    def set_clips_speed(self, clips, speed):
        for a, b, _ in clips:
            self.speed_segments = clipmodel.set_speed(self.speed_segments, a, b, speed)
        self._clips_changed()

    def toggle_cut_selected(self):
        sel = self.selected_clips()
        if not sel:
            self.status.emit("Click a clip on the timeline first.")
            return
        cutting = any(c[2] > 0 for c in sel)
        self.set_clips_speed(sel, 0.0 if cutting else 1.0)

    def timeline_menu(self, t, in_clips, gpos):
        m = QMenu(self)
        cl = self.clip_list()
        idx = next((i for i, (a, b, _) in enumerate(cl) if a <= t <= b), None)
        m.addAction(tr("Add marker here"), lambda: self.add_marker_at(t))
        m.addAction(tr("Add marker at the playhead  (M)"), self.add_marker_here)
        if in_clips and idx is not None:
            a, b, sp = cl[idx]
            if not self.clip_is_selected(a, b):
                self.click_clip(idx)
            sel = self.selected_clips()
            m.addSeparator()
            sm = m.addMenu(tr("Speed of the selected clip(s)"))
            for v in clipmodel.SPEEDS:
                sm.addAction(f"{v:g}x", lambda v=v: self.set_clips_speed(self.selected_clips(), v))
            sm.addSeparator()
            sm.addAction(tr("Other..."), self._ask_speed)
            m.addAction(tr("Light and colour for the selected clip(s)..."), lambda: self.show_adjust(True))
            if any(vg.own(self.grades, a, b) for a, b, _s in sel):
                m.addAction(tr("Same light and colour as the whole film"), self.reset_clip_grades)
            m.addAction(tr("Cut out (remove)  X"), lambda: self.set_clips_speed(self.selected_clips(), 0.0))
            m.addAction(tr("Keep at normal speed"), lambda: self.set_clips_speed(self.selected_clips(), 1.0))
            m.addSeparator()
            m.addAction(tr("Select all clips"), lambda: self._select_all_clips())
            m.addAction(tr("Select none"), lambda: (setattr(self, "clip_sel", []), self.timeline.update()))
            m.addAction(tr("Make a video of the selected clips..."), self.generate_from_clips)
            if idx > 0:
                m.addSeparator()
                m.addAction(tr("Remove the marker before this clip"), lambda: self.remove_marker_at(cl[idx][0]))
        else:
            near = clipmodel.nearest_boundary(self.speed_segments, self.marks(), self.info.duration, t,
                                              8 / max(1, self.timeline.width()) * self.info.duration)
            if near is not None:
                m.addAction(tr("Remove this marker"), lambda: self.remove_marker_at(near))
        m.exec(gpos)

    def _select_all_clips(self):
        self.clip_sel = [(a, b) for a, b, _ in self.clip_list()]
        self.timeline.update()

    def _ask_speed(self):
        v, ok = QInputDialog.getDouble(self, tr("Speed"), tr("Speed (1 = normal, 0.5 = half, 2 = twice as fast):"),
                                       1.0, 0.05, 20.0, 3)
        if ok:
            self.set_clips_speed(self.selected_clips(), v)

    def generate_from_clips(self):
        self.pause()
        sel = self.selected_clips()
        if not sel:
            QMessageBox.information(self, tr("Video from clips"),
                                    tr("Select the clips first: place markers (M), then click a clip on the timeline. Ctrl+click or Shift+click selects several."))
            return
        d = ClipsDialog(sel, self.info.fps, self)
        if d.exec() != QDialog.Accepted:
            return
        chosen, join, jdur = d.values()
        t_in, t_out, segs = clipmodel.selection_segments(chosen, self.info.duration, self.info.fps, join)
        self.export_dialog(segments=segs, t_range=(t_in, t_out), join=(join, jdur),
                           suffix="_clips")

    # ---- trim
    def set_in_here(self):
        self.trim_in = min(self.t, self.trim_out - 0.05)
        self._trim_changed()

    def set_out_here(self):
        self.trim_out = max(self.t, self.trim_in + 0.05)
        self._trim_changed()

    def clear_trim(self):
        self.trim_in, self.trim_out = 0.0, self.info.duration
        self._trim_changed()

    def _trim_changed(self):
        self._update_labels()
        self.timeline.update()

    # ---- annotations & timing
    def _commit_state(self):
        d = self.info.duration
        for it in self.scene.ann_items():
            if "t_start" not in it.props:
                ts = min(self.t, max(0.0, d - 0.5))
                te = min(d, ts + DEFAULT_LEN)
                f = min(DEFAULT_FADE, (te - ts) / 3)
                it.props.update(t_start=round(ts, 3), t_end=round(te, 3), fade_in=round(f, 3), fade_out=round(f, 3))
        super()._commit_state()

    def _refresh_timeline(self):
        self.timeline.refresh()
        self.tl_scroll.setFixedHeight(min(230, self.timeline.minimumHeight() + 4))

    def _after_state(self):
        self.scene.apply_time(self.t, self.info.duration)
        self._refresh_timeline()
        self._selection_changed()

    def _load(self, snap):
        super()._load(snap)
        self._after_state()

    def selected_items(self):
        return [i for i in self.scene.selectedItems() if isinstance(i, (AnnBase, TextItem))]

    def _selection_changed(self):
        try:
            sel = self.selected_items()
        except RuntimeError:      # scene already destroyed (shutdown)
            return
        self.timing_panel.setEnabled(bool(sel))
        following = bool(sel) and any(i.props.get("track") for i in sel)
        self.sel_lbl.setText(f"{len(sel)} selected  " if len(sel) > 1 else (tr("Selected:  ") if sel else tr("Select an item  ")))
        if following:
            self.sel_lbl.setText(self.sel_lbl.text().strip() + " (following)  ")
        self.b_unfollow.setEnabled(following)
        if sel:
            p = sel[0].props
            d = self.info.duration
            vals = ((self.s_from, p.get("t_start", 0.0)), (self.s_to, p.get("t_end", d)),
                    (self.s_fin, p.get("fade_in", 0.0)), (self.s_fout, p.get("fade_out", 0.0)),
                    (self.s_op, p.get("opacity", 100)))
            for s, v in vals:
                s.blockSignals(True); s.setValue(float(v)); s.blockSignals(False)
        self.scene.apply_time(self.t, self.info.duration)
        self.timeline.update()

    def _set_timing(self, **kw):
        sel = self.selected_items()
        if not sel:
            return
        d = self.info.duration
        for it in sel:
            pr = dict(it.props)
            pr.update(kw)
            ts = min(max(0.0, float(pr.get("t_start", 0.0))), d)
            te = min(max(float(pr.get("t_end", d)), ts + 0.05), d)
            if te - ts < 0.05:
                ts = max(0.0, te - 0.05)
            it.props.update(kw)
            it.props["t_start"], it.props["t_end"] = round(ts, 3), round(te, 3)
            span = te - ts
            it.props["fade_in"] = round(min(float(it.props.get("fade_in", 0.0)), span), 3)
            it.props["fade_out"] = round(min(float(it.props.get("fade_out", 0.0)), span), 3)
            if "opacity" in kw:
                it.apply_effects()
        self._selection_changed()
        self._refresh_timeline()
        self._commit_timer.start(500)

    def _spin_changed(self):
        sel = self.selected_items()
        if not sel:
            return
        self._set_timing(t_start=self.s_from.value(), t_end=self.s_to.value(), fade_in=self.s_fin.value(),
                         fade_out=self.s_fout.value(), opacity=int(self.s_op.value()))

    def _timing_live(self):
        self.scene.apply_time(self.t, self.info.duration)
        sel = self.selected_items()
        if sel:
            p = sel[0].props
            for s, v in ((self.s_from, p.get("t_start", 0.0)), (self.s_to, p.get("t_end", self.info.duration))):
                s.blockSignals(True); s.setValue(float(v)); s.blockSignals(False)

    def _timing_committed(self):
        self.scene.commit()

    def apply_props(self, **kw):
        # property bar changes (colour, width, opacity ...) - keep time data intact and refresh the view
        super().apply_props(**kw)
        self._selection_changed()

    def _bar_menu(self, it, pos):
        m = QMenu(self)
        m.addAction("Start here (playhead)", lambda: self._set_timing(t_start=self.t))
        m.addAction("End here (playhead)", lambda: self._set_timing(t_end=self.t))
        m.addAction("Show during the whole video", lambda: self._set_timing(t_start=0.0, t_end=self.info.duration))
        m.addAction("Jump to start", lambda: self.seek_to(float(it.props.get("t_start", 0.0))))
        m.addSeparator()
        m.addAction("Duplicate", self.duplicate_selected)
        m.addAction("Delete", self.scene.delete_selected)
        m.exec(pos)

    # ---- image-like API used by the main window
    def export_image(self) -> QImage:
        """Current frame with the annotations visible at this moment (Copy / OCR / Save frame)."""
        self.finish_grade()
        self.scene.apply_time(self.t, self.info.duration, preview=False)
        try:
            return self.scene.render_image()
        finally:
            self.scene.apply_time(self.t, self.info.duration)

    def save_frame(self):
        start = os.path.splitext(self.path)[0] + f"_{self.t:.2f}s.png"
        path, _ = QFileDialog.getSaveFileName(self, "Save frame", start, imaging.save_filter())
        if not path:
            return
        ext = os.path.splitext(path)[1].lower().lstrip(".") or "png"
        imaging.save_image(self.export_image(), path if os.path.splitext(path)[1] else path + ".png",
                           imaging.EXT_TO_FMT.get(ext, "PNG"), 90)

    # ---- export
    def export_dialog(self, path: str | None = None, segments=None, t_range=None, join=None, suffix="_edited") -> bool:
        self.pause()
        segs = self.speed_segments if segments is None else segments
        t_in, t_out = t_range if t_range else (self.trim_in, self.trim_out)
        d = ExportVideoDialog(self.info, t_in, t_out, segs, self)
        if join:
            d.join.setCurrentIndex(("none", "dissolve", "flash", "black").index(join[0]))
            d.join_dur.setValue(join[1])
        if d.exec() != QDialog.Accepted:
            return False
        opts = d.options(self.info, t_in, t_out)
        base = os.path.splitext(self.path)[0] + suffix + "." + d.extension()
        out, _ = QFileDialog.getSaveFileName(self, "Export video", path or base,
                                             f"{d.extension().upper()} (*.{d.extension()})")
        if not out:
            return False
        if not os.path.splitext(out)[1]:
            out += "." + d.extension()
        if os.path.normcase(os.path.abspath(out)) == os.path.normcase(os.path.abspath(self.path)):
            QMessageBox.warning(self, "Export video", "Choose a different file name than the original.")
            return False
        ok, msg = self.export(out, opts)
        if ok:
            self.mark_saved()
            self.exported_path = out
            self.status.emit(f"Exported {out}")
            self.exported.emit(out)
        elif msg != "Cancelled.":
            QMessageBox.critical(self, "Export failed", msg)
        return ok

    exported = Signal(str)

    def export_parts(self):
        """Every kept stretch (between cuts) - or every marked range - becomes its own file."""
        self.pause()
        smap = [x for x in ve.build_speed_map(self.trim_in, self.trim_out, 1.0, self.speed_segments) if x[2] > 0]
        if not self.speed_segments:
            QMessageBox.information(self, "Export parts",
                                    "Mark the parts first with Speed / cut...: add cuts or ranges, then every part "
                                    "can be saved as its own file.")
            return
        whole = [[a, b] for a, b, _ in smap]
        merged = []
        for a, b in whole:
            if merged and abs(merged[-1][1] - a) < 1e-6:
                merged[-1][1] = b
            else:
                merged.append([a, b])
        n_cut = sum(1 for s in self.speed_segments if s[2] <= 0)
        modes = []
        if n_cut:
            modes.append((f"Parts between the cuts ({len(merged)} files)", merged))
        modes.append((f"Every marked part and the gaps between ({len(whole)} files)", whole))
        if len(modes) > 1:
            name, ok = QInputDialog.getItem(self, "Export parts", "How should the film be divided?",
                                            [m[0] for m in modes], 0, False)
            if not ok:
                return
            parts = dict(modes)[name]
        else:
            parts = modes[0][1]
        d = ExportVideoDialog(self.info, self.trim_in, self.trim_out, self.speed_segments, self)
        d.setWindowTitle("Export parts")
        d.join.setEnabled(False); d.join_dur.setEnabled(False)
        if d.exec() != QDialog.Accepted:
            return
        folder = QFileDialog.getExistingDirectory(self, "Folder for the parts", os.path.dirname(self.path))
        if not folder:
            return
        stem, ext = os.path.splitext(os.path.basename(self.path))[0], d.extension()
        done = []
        for i, (a, b) in enumerate(parts, 1):
            o = d.options(self.info, a, b)
            o.join = "none"
            out = os.path.join(folder, f"{stem}_part{i:02d}.{ext}")
            ok, msg = self.export(out, o)
            if not ok:
                if msg != "Cancelled.":
                    QMessageBox.warning(self, "Export parts", msg or "Export failed.")
                break
            done.append(out)
        if done:
            self.status.emit(f"Exported {len(done)} of {len(parts)} parts to {folder}")

    def export(self, out: str, o: ve.ExportOptions) -> tuple[bool, str]:
        info, sc = self.info, self.scene
        self.flush_grade()
        self.pause()
        self._exporting = True
        sel = self.selected_items()
        sc.clearSelection()
        fi = sc.focusItem()
        if fi:
            fi.clearFocus()
        sc.base_item.hide()
        dur = o.t_out - o.t_in
        n = max(1, int(round(dur * info.fps)))
        prog = QProgressDialog("Exporting video...", "Cancel", 0, n, self)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        prog.setWindowTitle("Export video")
        orig_base = sc.base_image
        rect = QRectF(0, 0, info.w, info.h)
        hints = QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing

        def compose(t, buf):
            visible = sc.apply_time(t, info.duration, preview=False)
            cam = camera_at(self.zooms, t, info.w, info.h)
            if not visible and cam is None:
                return
            img = ve.image_from_buf(buf, info.w, info.h)
            if visible:
                sc.base_image = img.copy() if any(getattr(i, "kind", "") == "blur" and i.isVisible()
                                                  for i in sc.ann_items()) else img
                p = QPainter(img)
                p.setRenderHints(hints)
                sc.render(p, rect, rect)
                p.end()
            if cam is not None:
                apply_camera(img, cam)

        def tick(i, total):
            prog.setValue(i)
            QApplication.processEvents()
            return not prog.wasCanceled()

        try:
            ok, msg = ve.Exporter(info, out, o, compose, tick, self.grade_fn()).run()
        finally:
            prog.close()
            sc.base_image = orig_base
            sc.base_item.show()
            for it in sel:
                it.setSelected(True)
            self._exporting = False
            self.scene.apply_time(self.t, info.duration)
            self.seeker.request(self.t)
        return ok, msg

    # ---- not applicable to video
    def start_crop(self):
        self.status.emit("Cropping is not available for video - use the trim markers for the time range.")
        self.set_tool("select")

    def apply_op(self, *a, **k):
        self.status.emit("Image operations are not available for video tabs.")

    def replace_image(self, img):
        self.status.emit("Image operations are not available for video tabs.")

    # ---- lifecycle
    def shutdown(self):
        self.stop_grades()
        self.pause()
        if self.apreview:
            self.apreview.close()
        self.seeker.stop()

    def closeEvent(self, e):
        self.shutdown()
        super().closeEvent(e)

    def deleteLater(self):
        try:
            self.shutdown()
        except Exception:
            pass
        super().deleteLater()
