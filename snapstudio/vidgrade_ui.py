"""Image Studio's adjustments in the video editor: the panel to the right of the film and what the video tab needs for it.
The sliders, curves, colours and presets are those of Image Studio (studio.py, studio_extra.py); only the target differs."""
import threading

import numpy as np
from PySide6.QtCore import QEvent, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSplitter,
                               QVBoxLayout, QWidget)

from . import studio_engine as E
from . import studio_local as SL
from . import vidgrade as vg
from . import videoengine as ve
from .i18n import tr
from .studio import StudioTab
from .studio_extra import StudioExtras


def _bytes(img: QImage) -> bytes:
    return bytes(img.constBits())


def _rgb(img: QImage) -> np.ndarray:
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.width(), 4)[..., 2::-1]


class GradeWorker(QThread):
    """Adjusts the frame that is shown while the film stands still. Only the latest request counts."""
    ready = Signal(int, QImage, bool)          # number of the request, picture, everything included?

    def __init__(self, parent=None):
        super().__init__(parent)
        self._job, self._lock, self._ev, self._quit = None, threading.Lock(), threading.Event(), False

    def request(self, *job):
        with self._lock:
            self._job = job
        self._ev.set()

    def stop(self):
        self._quit = True
        self._ev.set()
        self.wait(5000)

    def run(self):
        while not self._quit:
            self._ev.wait()
            self._ev.clear()
            with self._lock:
                job, self._job = self._job, None
            if job is None or self._quit:
                continue
            n, raw, p, seed = job
            w, h = raw.width(), raw.height()
            for fast in ((True, False) if vg.is_slow(p) else (False,)):      # colours at once, the slow effects after that
                if not fast and self._job is not None:
                    break
                try:
                    out = vg.apply(_bytes(raw), w, h, p, seed, fast)
                except Exception:  # noqa - keep the last picture
                    break
                self.ready.emit(n, ve.image_from_buf(out, w, h).copy(), not fast)


class GradePanel(QWidget):
    """params are the values shown; every change goes to the whole film or to the selected clips."""
    # shared with Image Studio
    _btn = staticmethod(StudioTab._btn)
    _grp_adjust, _grp_tones, _slider = StudioTab._grp_adjust, StudioTab._grp_tones, StudioTab._slider
    _sync_curve, _tone_changed, reset_tones = StudioTab._sync_curve, StudioTab._tone_changed, StudioTab.reset_tones
    _paint_tint, _pick_tint, _set_params = StudioTab._paint_tint, StudioTab._pick_tint, StudioTab._set_params
    _row, _toggle, _grp_colors = StudioExtras._row, StudioExtras._toggle, StudioExtras._grp_colors
    _hsl_changed, _sync_hsl, reset_hsl = StudioExtras._hsl_changed, StudioExtras._sync_hsl, StudioExtras.reset_hsl
    _grp_presets, presets, fill_presets = StudioExtras._grp_presets, StudioExtras.presets, StudioExtras.fill_presets
    _store_presets, save_preset, delete_preset = StudioExtras._store_presets, StudioExtras.save_preset, StudioExtras.delete_preset

    def __init__(self, tab):
        super().__init__()
        self.tab, self.main, self.status = tab, tab.main, tab.status
        self.params = dict(E.DEFAULTS)
        self._sent = dict(self.params)
        self._all = False                        # the next change replaces every value, not only the changed ones
        self._last = ""
        self._show_mask = False                  # only used by Image Studio
        self.mode_btns = {}
        self._tm = QTimer(self)
        self._tm.setSingleShot(True)
        self._tm.setInterval(40)
        self._tm.timeout.connect(self._refresh_preview)
        self._pause = QTimer(self)               # a slider being dragged is one undo step
        self._pause.setSingleShot(True)
        self._pause.setInterval(800)
        self._pause.timeout.connect(lambda: setattr(self, "_last", ""))

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        r = QHBoxLayout()
        r.setContentsMargins(8, 8, 8, 0)
        r.addWidget(QLabel(tr("Applies to:")))
        self.c_target = QComboBox()
        self.c_target.addItems([tr("The whole film"), tr("Selected clips")])
        self.c_target.setToolTip(tr("Place markers (M) to divide the film into clips, then click a clip on the timeline to adjust only that one"))
        self.c_target.activated.connect(self._choose_target)
        r.addWidget(self.c_target, 1)
        self.b_same = self._btn(tr("Same as the film"), tab.reset_clip_grades, tr("Removes the clip's own adjustments"))
        r.addWidget(self.b_same)
        v.addLayout(r)
        self.l_hint = QLabel("")
        self.l_hint.setWordWrap(True)
        self.l_hint.setContentsMargins(8, 0, 8, 0)
        v.addWidget(self.l_hint)
        r = QHBoxLayout()
        r.setContentsMargins(8, 0, 8, 0)
        self.b_before = QPushButton(tr("Before / after"))
        self.b_before.setToolTip(tr("Hold the button down to see the picture before your changes"))
        self.b_before.pressed.connect(lambda: tab.show_before(True))
        self.b_before.released.connect(lambda: tab.show_before(False))
        r.addWidget(self.b_before)
        r.addWidget(self._btn(tr("Auto-correct"), self.auto_correct,
                              tr("Corrects light, contrast and white balance from several frames of the film - no AI. Fine-tune afterwards under Levels and curves.")))
        v.addLayout(r)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w = QWidget()
        b = QVBoxLayout(w)
        b.setContentsMargins(8, 8, 8, 8)
        b.setSpacing(8)
        b.addWidget(self._grp_presets(batch=False))
        b.addWidget(self._grp_adjust(bake=False))
        lb = QLabel(tr("Noise reduction, clarity, sharpness and grain are shown when the film is paused. They make the export slower."))
        lb.setWordWrap(True)
        b.addWidget(lb)
        b.addWidget(self._grp_tones())
        b.addWidget(self._grp_colors())
        b.addStretch(1)
        sc.setWidget(w)
        v.addWidget(sc, 1)
        self._scroll = sc

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._fit)

    def _fit(self):
        need = self._scroll.widget().minimumSizeHint().width() + self._scroll.verticalScrollBar().sizeHint().width() + 4
        self.setMinimumWidth(max(330, min(620, need)))

    # ------------------------------------------------------------------ target
    def ranges(self):
        """None = the whole film. A film that is not divided has no single clips."""
        sel = self.tab.selected_clips()
        return [(a, b) for a, b, _s in sel] if sel and len(self.tab.clip_list()) > 1 else None

    def _choose_target(self, i):
        self.flush()
        if i and self.ranges() is None:
            cl = self.tab.clip_list()
            if len(cl) < 2:
                self.status.emit(tr("Place a marker first (M) - it divides the film into clips."))
            else:
                n = next((n for n, (a, b, _s) in enumerate(cl) if self.tab.t < b - vg.TOL), len(cl) - 1)
                self.tab.click_clip(n)
        elif not i:
            self.tab.clip_sel = []
            self.tab.timeline.update()
        self.sync()

    def sync(self):
        """Shows the values of the target (after a click on the timeline, undo ...)."""
        self._tm.stop()
        self._all = False
        rg, t, g = self.ranges(), self.tab.t, self.tab.grades
        if rg is None:
            p = g[0]
        else:
            a, b = next(((a, b) for a, b in rg if a - vg.TOL <= t < b - vg.TOL), rg[0])
            p = vg.at(g, (a + b) / 2)
        self._sent = dict(p)
        self._set_params(p)
        self.sync_hint()

    def sync_hint(self):
        rg, g = self.ranges(), self.tab.grades
        self.c_target.setCurrentIndex(0 if rg is None else 1)
        self.b_same.setEnabled(rg is not None and any(vg.own(g, a, b) for a, b in rg))
        txt = ""
        if rg is None and vg.at(g, self.tab.t) is not g[0]:
            txt = tr("This clip has adjustments of its own. Click it on the timeline to change them.")
        self.l_hint.setText(txt)
        self.l_hint.setVisible(bool(txt))

    # ------------------------------------------------------------------ changes
    def _step(self, key, force=False):
        self.flush()
        self._pause.start()
        if not force and key == self._last:
            return
        self._last = key
        self.tab.grade_step()

    def _refresh_preview(self):
        """Called by the shared functions when params have changed."""
        new = dict(self.params) if self._all else {k: v for k, v in self.params.items() if v != self._sent[k]}
        self._all = False
        self._sent = dict(self.params)
        if new:
            self.tab.change_grades(self.ranges(), new)

    def flush(self):
        if self._tm.isActive():
            self._tm.stop()
            self._refresh_preview()

    def reset_all(self):
        self._step("reset", True)
        self._all = True
        self._set_params(E.DEFAULTS)

    def use_preset(self):
        p = self.presets().get(self.c_preset.currentText())
        if p is not None:
            self._step("preset", True)
            self._all = True
            self._set_params(E.clean_params(p))

    def auto_correct(self):
        tab = self.tab
        tab.pause()
        rg = self.ranges() or [(tab.trim_in, tab.trim_out)]
        total = sum(b - a for a, b in rg)
        parts = []
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for i in range(6):                   # evenly spread over the selected parts
                x = (i + .5) / 6 * total
                for a, b in rg:
                    if x < b - a:
                        break
                    x -= b - a
                img = ve.read_frame(tab.info, min(a + x, b))
                if img is not None:
                    k = max(1, int((img.width() * img.height() / 60_000) ** .5))
                    parts.append(_rgb(img)[::k, ::k].reshape(-1, 3).copy())
        finally:
            QApplication.restoreOverrideCursor()
        if not parts:
            return
        lv = E.auto_levels(np.concatenate(parts))
        if lv == self.params["levels"]:
            self.status.emit(tr("Auto-correct: nothing to improve."))
            return
        self._step("auto", True)
        self._set_params({**self.params, "levels": lv})
        self.status.emit(tr("Auto-correct done - Ctrl+Z undoes it."))

    # ------------------------------------------------------------------ the frame that is shown
    def frame_shown(self, raw, img):
        a = _rgb(raw)
        self.curve.set_hist(E.histogram(a))
        self.hist.set_hist(E.histogram(_rgb(img)))
        self.sync_hint()

    # ------------------------------------------------------------------ pick a colour in the picture
    def _choose_mode(self, m):
        vp = self.tab.view.viewport()
        vp.removeEventFilter(self)
        if m:
            self.tab.pause()
            vp.installEventFilter(self)
            vp.setCursor(Qt.CrossCursor)
        else:
            vp.unsetCursor()
        self.mode_btns["pick"].setChecked(bool(m))

    def eventFilter(self, o, e):
        if e.type() == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            p = self.tab.view.mapToScene(e.position().toPoint())
            raw = self.tab.raw_frame()
            x, y = int(p.x()), int(p.y())
            if raw is not None and 0 <= x < raw.width() and 0 <= y < raw.height():
                k = SL.nearest_hue(_rgb(raw)[max(0, y - 2):y + 3, max(0, x - 2):x + 3].reshape(-1, 3).mean(axis=0))
                if k is None:
                    self.status.emit(tr("That spot is almost grey - click a clearer colour."))
                else:
                    self._choose_mode("")
                    self.c_hue.setCurrentIndex(self.c_hue.findData(k))
            return True
        return False


class GradeMixin:
    """Mixed into VideoTab."""
    main = None
    grade_panel = None

    def init_grades(self, first: QImage):
        self.grades = self._saved_grades = vg.EMPTY
        self._gundo, self._gredo = [], []           # (annotation snapshot they belong to, state)
        self._raw, self._raw_t = first, 0.0         # the frame without adjustments; None after playing
        self._gn, self._gshown, self._gfinal = 0, 0, True
        self._before_on = False
        self._clip_sel = []
        self._gworker = GradeWorker(self)
        self._gworker.ready.connect(self._graded)
        self._gworker.start()

    def stop_grades(self):
        self._gworker.stop()

    # ---- panel
    def adjust_visible(self) -> bool:
        return self.grade_panel is not None and not self.grade_panel.isHidden()

    def show_adjust(self, on: bool):
        if on and self.grade_panel is None:
            lay = self.layout()
            i = lay.indexOf(self.view)
            lay.removeWidget(self.view)
            sp = QSplitter(Qt.Horizontal)
            sp.setChildrenCollapsible(False)
            sp.addWidget(self.view)
            self.grade_panel = GradePanel(self)
            sp.addWidget(self.grade_panel)
            sp.setStretchFactor(0, 1)
            sp.setStretchFactor(1, 0)
            lay.insertWidget(i, sp, 1)
        if self.grade_panel is not None:
            self.flush_grade()
            self.grade_panel._choose_mode("")
            self.grade_panel.setVisible(on)
        self.b_adjust.setChecked(bool(on))
        if on:
            self.grade_panel.sync()
            self.refresh_grade()
        QTimer.singleShot(0, self._refit)

    def _refit(self):
        if self._cam_on:
            self._apply_camera(self.t)
        else:
            self.view.fit()

    # ---- clips
    def marks(self) -> list:
        """Every limit between clips, apart from those that come from speed and cuts."""
        return sorted(set(self.markers) | {round(x, 3) for x in vg.edges(self.grades)})

    @property
    def clip_sel(self):
        return self._clip_sel

    @clip_sel.setter
    def clip_sel(self, v):
        if self.grade_panel is not None:
            self.grade_panel.flush()                # what was just changed belongs to the clips selected before
        self._clip_sel = v
        if self.grade_panel is not None:
            self.grade_panel.sync()

    # ---- changes
    def grade_step(self):
        """Remembers the adjustments before a change."""
        self._gundo.append((self.history[self.hidx], self.grades))
        del self._gundo[:-200]
        self._gredo.clear()
        self.state_changed.emit()

    def set_grades(self, state):
        self.grades = state
        if self.grade_panel is not None:
            self.grade_panel.sync()
        self._grades_changed()

    def change_grades(self, ranges, values):
        self.grades = vg.change(self.grades, ranges, values)
        self._grades_changed()

    def _grades_changed(self):
        self.timeline.update()
        self.refresh_grade()
        if self.grade_panel is not None:
            self.grade_panel.sync_hint()
        self.state_changed.emit()

    def reset_clip_grades(self):
        self.flush_grade()
        sel = [(a, b) for a, b, _s in self.selected_clips()]
        if any(vg.own(self.grades, a, b) for a, b in sel):
            self.grade_step()
            self.markers = self.marks()             # the clips stay divided
            self.set_grades(vg.clear(self.grades, sel))

    def map_grades(self, fn):
        """A limit between clips has moved or gone: the undo steps follow."""
        self._gundo = [(h, fn(s)) for h, s in self._gundo]
        self._gredo = [(h, fn(s)) for h, s in self._gredo]
        if self.grades[1]:
            self.grades = fn(self.grades)
            self._grades_changed()

    # ---- undo
    def _commit_state(self):
        self._gredo.clear()
        super()._commit_state()

    def _own_step(self, steps) -> bool:
        return bool(steps and steps[-1][0] is self.history[self.hidx])

    def can_undo(self):
        return super().can_undo() or self._own_step(self._gundo)

    def can_redo(self):
        return super().can_redo() or self._own_step(self._gredo)

    def _swap_grades(self, src, dst):
        h, s = src.pop()
        dst.append((h, self.grades))
        if self.grade_panel is not None:
            self.grade_panel._last = ""
        self.set_grades(s)

    def undo(self):
        self.flush_grade()
        if self._own_step(self._gundo):
            self._swap_grades(self._gundo, self._gredo)
        else:
            super().undo()

    def redo(self):
        self.flush_grade()
        if self._own_step(self._gredo):
            self._swap_grades(self._gredo, self._gundo)
        else:
            super().redo()

    @property
    def modified(self) -> bool:
        return self.hidx != self.saved_idx or self.grades != self._saved_grades

    def mark_saved(self, path=None):
        self._saved_grades = self.grades
        super().mark_saved(path)

    # ---- pictures
    def grade_fn(self, fast=False):
        """For the exporter: the adjustments as they are now. For the player (fast): follows changes while it plays."""
        info = self.info
        if not fast:
            return vg.grader(self.grades, info.w, info.h, info.fps)
        if not vg.active(self.grades) and not self.adjust_visible():
            return None
        return lambda t, buf: vg.apply(buf, info.w, info.h, vg.at(self.grades, t), 0, True)

    def begin_play(self):
        self._raw = None
        self._gn += 1
        self._gshown = self._gn                     # results that are still on their way are too late
        self._gfinal = False

    def show_raw(self, img: QImage, t: float):
        """A new frame from the film while it stands still."""
        if self._exporting:
            return
        self._raw, self._raw_t = img, t
        self.refresh_grade()

    def raw_frame(self):
        return self._raw

    def refresh_grade(self):
        if self.playing or self._exporting:
            return
        if self._raw is None:
            self.seeker.request(self.t)
            return
        self._gn += 1
        p = vg.at(self.grades, self._raw_t)
        if self._before_on or E.is_default(p):
            self._show_graded(self._gn, self._raw, True)
        else:
            self._gfinal = False
            self._gworker.request(self._gn, self._raw, p, int(round(self._raw_t * self.info.fps)))

    def _graded(self, n, img, final):
        if n >= self._gshown and not self.playing and not self._exporting and not self._before_on and self._raw is not None:
            self._show_graded(n, img, final and n == self._gn)

    def _show_graded(self, n, img, final):
        self._gshown, self._gfinal = n, final
        self.scene.set_frame(img)
        if self.adjust_visible():
            self.grade_panel.frame_shown(self._raw, img)

    def show_before(self, on: bool):
        self.pause()
        self._before_on = on
        self.refresh_grade()

    def flush_grade(self):
        if self.grade_panel is not None:
            self.grade_panel.flush()

    def finish_grade(self):
        """The shown frame with every adjustment, at once (for copying and saving it)."""
        self.flush_grade()
        if self.playing or self._gfinal or not vg.active(self.grades):
            return
        if self._raw is None:
            self._raw, self._raw_t = ve.read_frame(self.info, self.t), self.t
        if self._raw is None:
            return
        w, h = self.info.w, self.info.h
        out = vg.apply(_bytes(self._raw), w, h, vg.at(self.grades, self._raw_t), int(round(self._raw_t * self.info.fps)))
        self._gn += 1
        self._show_graded(self._gn, ve.image_from_buf(out, w, h).copy() if isinstance(out, bytearray) else self._raw, True)
