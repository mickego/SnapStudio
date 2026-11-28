"""UI parts for tracking / auto-hiding text in the video editor (kept out of videoedit.py)."""
from PySide6.QtCore import QRectF, QThread, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel,
                               QPlainTextEdit, QProgressBar, QPushButton, QVBoxLayout)

from . import mask, ocr, videoengine as ve, vidtrack
from .i18n import tr
from .items import RectItem


class _TrackThread(QThread):
    done = Signal(object, object)       # item, (track, quality)
    error = Signal(str)

    def __init__(self, info, it, rect, t_ref, ts, te, parent=None):
        super().__init__(parent)
        self.info, self.it, self.rect, self.t_ref, self.ts, self.te = info, it, rect, t_ref, ts, te

    def run(self):
        try:
            self.done.emit(self.it, vidtrack.track(self.info, self.rect, self.t_ref, self.ts, self.te))
        except Exception as e:  # noqa
            self.error.emit(str(e))


class TrackMixin:
    """Methods mixed into VideoTab."""

    def _tracked(self, it) -> bool:
        return bool(it.props.get("track"))

    def follow_selected(self):
        sel = self.selected_items()
        if not sel:
            self.status.emit(tr("Select an item first."))
            return
        self.follow_items(sel, at_playhead=True)

    def follow_items(self, items, at_playhead=False):
        """Makes the items follow the picture content under them (queue, one at a time)."""
        self._follow_queue = [i for i in items if i.scene() is self.scene]
        self._follow_done_n = 0
        self._follow_q = []
        self._follow_next(at_playhead)

    def _follow_next(self, at_playhead):
        if not self._follow_queue:
            self.scene.commit()
            self.scene.apply_time(self.t, self.info.duration)
            self.timeline.update()
            self._selection_changed()
            if self._follow_q:
                q = sum(self._follow_q) / len(self._follow_q)
                msg = tr("Now following the object ({p}% sure).", p=int(q * 100))
                if q < 0.6:
                    msg += " " + tr("Hard to follow here - check the result and adjust by hand.")
                self.status.emit(msg)
            return
        it = self._follow_queue.pop(0)
        d = self.info.duration
        ts, te = float(it.props.get("t_start", 0.0)), min(d, float(it.props.get("t_end", d)))
        t_ref = min(max(self.t if at_playhead else ts, ts), te)
        old = it.props.get("track")
        if old:
            b = it.props.get("track_base", [0, 0])
            dx, dy = vidtrack.track_offset(old, t_ref)
            ref_pos = (b[0] + dx, b[1] + dy)
            it.setPos(*ref_pos)
        else:
            ref_pos = (it.pos().x(), it.pos().y())
        x, y, w, h = vidtrack.item_rect(it)
        self.status.emit(tr("Following the object... (a moment)"))
        th = _TrackThread(self.info, it, (x, y, w, h), t_ref, ts, te, self)
        th.done.connect(lambda item, res, rp=ref_pos: self._follow_finished(item, res, rp, at_playhead))
        th.error.connect(lambda e: (self.status.emit(e), self._follow_next_after_error(at_playhead)))
        self._follow_thread = th
        th.start()

    def _follow_next_after_error(self, at_playhead):
        self._follow_next(at_playhead)

    def _follow_finished(self, it, res, ref_pos, at_playhead):
        pts, q = res
        if it.scene() is self.scene:
            it.props["track"] = pts
            it.props["track_base"] = [ref_pos[0], ref_pos[1]]
            self._follow_q.append(q)
        self._follow_next(at_playhead)

    def stop_following(self):
        n = 0
        for it in self.selected_items():
            if it.props.get("track"):
                b = it.props.pop("track_base", [it.pos().x(), it.pos().y()])
                it.props.pop("track", None)
                it.setPos(*b)
                n += 1
        if n:
            self.scene.commit()
            self.scene.apply_time(self.t, self.info.duration)
            self._selection_changed()

    def hide_text_dialog(self):
        HideTextDialog(self).exec()


class _ScanThread(QThread):
    progress = Signal(float)
    done = Signal(object)
    error = Signal(str)

    def __init__(self, info, t0, t1, interval, kinds, custom, ocr_cfg, parent=None):
        super().__init__(parent)
        self.a = (info, t0, t1, interval, kinds, custom, ocr_cfg)
        self.cancel = False

    def run(self):
        info, t0, t1, interval, kinds, custom, ocr_cfg = self.a
        try:
            res = vidtrack.scan_text(info, t0, t1, interval, kinds, custom, ocr_cfg, ocr, mask,
                                     progress=lambda f: self.progress.emit(f))
            self.done.emit(res)
        except Exception as e:  # noqa
            self.error.emit(str(e))


class HideTextDialog(QDialog):
    """Finds sensitive text (personnummer, e-mail, IP, phone, card, own words) in the whole film and blurs it."""

    def __init__(self, tab):
        super().__init__(tab)
        self.tab = tab
        self.setWindowTitle(tr("Hide sensitive text in the video"))
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("The video is scanned with text recognition (OCR). Every place where the chosen kinds of text "
                                "appear gets a blur box, shown only while the text is visible.")))
        self.checks = {}
        for k, lbl in mask.KINDS.items():
            c = QCheckBox(tr(lbl))
            c.setChecked(k in ("personnummer", "email", "card", "phone"))
            lay.addWidget(c)
            self.checks[k] = c
        lay.addWidget(QLabel(tr("Own words to hide (one per line, re:pattern for a regular expression):")))
        self.custom = QPlainTextEdit()
        self.custom.setMaximumHeight(70)
        lay.addWidget(self.custom)
        f = QFormLayout()
        self.interval = QDoubleSpinBox()
        self.interval.setRange(0.25, 10)
        self.interval.setSingleStep(0.25)
        self.interval.setValue(1.0)
        self.interval.setSuffix(" s")
        self.interval.setToolTip(tr("Look every N seconds. Smaller = safer but slower."))
        f.addRow(tr("Look every:"), self.interval)
        self.rng = QComboBox()
        self.rng.addItem(tr("The whole video"), "all")
        self.rng.addItem(tr("Only the export range (trim markers)"), "trim")
        f.addRow(tr("Range:"), self.rng)
        lay.addLayout(f)
        self.follow = QCheckBox(tr("Let the boxes follow moving text (slower)"))
        lay.addWidget(self.follow)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)
        self.go = QPushButton(tr("Scan and hide"))
        self.go.setDefault(True)
        self.go.clicked.connect(self.start)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        row = QVBoxLayout()
        row.addWidget(self.go)
        row.addWidget(bb)
        lay.addLayout(row)
        self.th = None

    def reject(self):
        if self.th is not None and self.th.isRunning():
            self.th.cancel = True
            self.th.wait(3000)
        super().reject()

    def start(self):
        kinds = [k for k, c in self.checks.items() if c.isChecked()]
        custom = [l for l in self.custom.toPlainText().splitlines() if l.strip()]
        if not kinds and not custom:
            self.msg.setText(tr("Choose at least one kind of text."))
            return
        t = self.tab
        d = t.info.duration
        t0, t1 = (t.trim_in, t.trim_out) if self.rng.currentData() == "trim" else (0.0, d)
        cfg = self._cfg()
        self.go.setEnabled(False)
        self.bar.show()
        self.bar.setValue(0)
        self.msg.setText(tr("Scanning... this can take a while for long videos."))
        self.th = _ScanThread(t.info, t0, max(t0, t1 - 0.05), float(self.interval.value()), kinds, custom, cfg, self)
        self.th.progress.connect(lambda f: self.bar.setValue(int(f * 100)))
        self.th.done.connect(self._done)
        self.th.error.connect(self._error)
        self.th.start()

    def _cfg(self):
        w = self.tab.window()
        c = getattr(w, "cfg", None)
        return dict(c.get("ocr")) if c is not None else {}

    def _error(self, e):
        self.go.setEnabled(True)
        self.bar.hide()
        self.msg.setText(e)

    def _done(self, boxes):
        t = self.tab
        self.go.setEnabled(True)
        self.bar.hide()
        if not boxes:
            self.msg.setText(tr("Nothing found."))
            return
        w = t.window()
        props = dict(getattr(w, "tool_props", {}) or {})
        props.setdefault("blur_mode", "pixelate")
        props.setdefault("blur_strength", 12)
        sc = t.scene
        sc.clearSelection()
        made = []
        for ts, te, (x, y, bw, bh) in boxes:
            pr = dict(props)
            pr.update(t_start=round(ts, 3), t_end=round(te, 3), fade_in=0.0, fade_out=0.0)
            it = RectItem("blur", pr, QRectF(x - 6, y - 4, bw + 12, bh + 8))
            it.setZValue(sc.next_z())
            sc.addItem(it)
            made.append(it)
        sc.commit()
        self.msg.setText(tr("{n} blur box(es) added.", n=len(made)))
        if self.follow.isChecked():
            t.follow_items(made)
        t.timeline.refresh()
