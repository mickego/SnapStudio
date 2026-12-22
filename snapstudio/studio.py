"""Image Studio: a tab where any picture can be loaded and edited - sliders (brightness ... grain), crop with
ratios, rotate / flip / resize, export with format / quality / DPI / bit depth, and the AI functions
(optimise, analyse, creative edit, film look, fix problems). Ported from the 'Bildstudio' of FotoAssistent."""
import io
import os
import time
import urllib.request

import numpy as np
from PIL import Image
from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGraphicsPixmapItem,
                               QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
                               QSizePolicy, QSlider, QSpinBox, QSplitter, QTextBrowser, QTextEdit, QVBoxLayout, QWidget)

from . import gemini as gm
from . import imaging
from . import studio_engine as E
from .editor import EditorTab
from .i18n import language, tr
from .jobs import Job
from .studio_extra import StudioExtras
from .studio_tools import CurveView, HistogramView, run_straighten

PREVIEW_W = 1600
RATIOS = ("1:1", "3:4", "4:3", "16:9", "9:16", "3:2", "2:3")
FILMS = ("Kodak Portra 400, Kodak Ektar 100, Fuji Velvia 50, Fuji Pro 400H, Fuji Superia, Ilford HP5 (black and white), "
         "Kodak Tri-X (black and white), Kodak Gold 200, CineStill 800T, Lomography, Polaroid, Cinema / Teal-Orange, Moody Dark, "
         "Clean Modern, Vintage Faded, High-Key, Low-Key")


def _pil_from_qimage(img: QImage) -> Image.Image:
    return imaging.qimage_to_pil(img)


class StudioTab(StudioExtras, EditorTab):
    is_studio = True
    MAX_HISTORY_BYTES = 1_200_000_000

    def __init__(self, image: QImage, title: str, source_path, props, main):
        super().__init__(image, title, None, props)
        self.main = main
        self.source_path = source_path
        self.params = dict(E.DEFAULTS)
        self._key = None
        self._small = None
        self._small_a = None
        self._src_hist = None
        self._scale = 1.0
        self.ref = None
        self._job = None
        self.saved_idx = 0
        self._pundo, self._predo = [], []        # adjustment steps: (snapshot they belong to, params, tied to the next commit)
        self._last_step = ("", 0.0)
        self._first = self.history[0]            # the picture as it was loaded
        self._pcache = {}
        self.mode_btns = {}
        self._before = None
        self.pv = QGraphicsPixmapItem()
        self.pv.setZValue(0.5)
        self.pv.setAcceptedMouseButtons(Qt.NoButton)
        self.pv.hide()
        self.scene.addItem(self.pv)
        self.scene.overlays.append(self.pv)       # the live preview must never be drawn into the picture itself
        self._tm = QTimer(self)
        self._tm.setSingleShot(True)
        self._tm.setInterval(80)
        self._tm.timeout.connect(self._refresh_preview)
        lay = self.layout()
        lay.removeWidget(self.view)
        sp = QSplitter(Qt.Horizontal)
        sp.addWidget(self.view)
        sp.addWidget(self._build_panel())
        sp.setStretchFactor(0, 1)
        sp.setStretchFactor(1, 0)
        sp.setChildrenCollapsible(False)
        sp.setSizes([760, 460])
        lay.addWidget(sp, 1)
        self.init_extras()
        self.state_changed.connect(self._on_state)
        self._on_state()

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._fit_panel)

    def _fit_panel(self):
        """The panel is as wide as its widest row needs, whatever the font and language."""
        need = self._panel.widget().minimumSizeHint().width() + self._panel.verticalScrollBar().sizeHint().width() + 4
        self._panel.setMinimumWidth(max(430, min(620, need)))

    # ------------------------------------------------------------------ panel
    def _build_panel(self):
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setMinimumWidth(430)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(8)
        v.addWidget(self._grp_image())
        v.addWidget(self._grp_transform())
        v.addWidget(self._grp_adjust())
        v.addWidget(self._grp_tones())
        v.addWidget(self._grp_colors())
        v.addWidget(self._grp_brush())
        v.addWidget(self._grp_presets())
        v.addWidget(self._grp_ai())
        v.addWidget(self._grp_export())
        v.addStretch(1)
        sc.setWidget(w)
        self._panel = sc
        # always visible above the scrolling panel
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(4)
        r = QHBoxLayout()
        r.setContentsMargins(8, 8, 8, 0)
        self.b_before = QPushButton(tr("Before / after"))
        self.b_before.setToolTip(tr("Hold the button down to see the picture before your changes"))
        self.b_before.pressed.connect(lambda: self.show_before(True))
        self.b_before.released.connect(lambda: self.show_before(False))
        r.addWidget(self.b_before)
        r.addWidget(self._btn(tr("Auto-correct"), self.auto_correct,
                              tr("Corrects light, contrast and white balance from the picture's own values - no AI. Fine-tune afterwards under Levels and curves.")))
        bl.addLayout(r)
        bl.addWidget(sc, 1)
        return box

    @staticmethod
    def _btn(text, fn, tip=""):
        b = QPushButton(text)
        b.clicked.connect(lambda *_: fn())
        if tip:
            b.setToolTip(tip)
        return b

    def _grp_image(self):
        g = QGroupBox(tr("Picture"))
        v = QVBoxLayout(g)
        self.lbl_file = QLabel("")
        self.lbl_file.setWordWrap(True)
        v.addWidget(self.lbl_file)
        r = QHBoxLayout()
        r.addWidget(self._btn(tr("Load picture..."), self.load_dialog, tr("Load any picture into this tab (replaces the current one)")))
        r.addWidget(self._btn(tr("From clipboard"), self.load_clipboard))
        v.addLayout(r)
        v.addWidget(self._btn(tr("Add to the side panel"), self.to_history,
                              tr("Puts the edited picture (with the adjustments) in the Captures panel on the right")))
        r = QHBoxLayout()
        r.addWidget(self._btn(tr("Fit"), lambda: self.view.fit(True)))
        r.addWidget(self._btn("100%", lambda: self.view.set_zoom(1.0)))
        r.addWidget(self._btn("+", lambda: self.view.zoom_by(1.25)))
        r.addWidget(self._btn("-", lambda: self.view.zoom_by(0.8)))
        v.addLayout(r)
        return g

    def _grp_transform(self):
        g = QGroupBox(tr("Crop, rotate, size"))
        v = QVBoxLayout(g)
        r = QHBoxLayout()
        r.addWidget(self._btn("⟲ 90°", lambda: self.apply_op(lambda im: im.rotate(90, expand=True), tr("Rotated"), True)))
        r.addWidget(self._btn("⟳ 90°", lambda: self.apply_op(lambda im: im.rotate(-90, expand=True), tr("Rotated"), True)))
        r.addWidget(self._btn(tr("Flip ↔"), lambda: self.apply_op(lambda im: im.transpose(Image.FLIP_LEFT_RIGHT), tr("Flipped"), True)))
        r.addWidget(self._btn(tr("Flip ↕"), lambda: self.apply_op(lambda im: im.transpose(Image.FLIP_TOP_BOTTOM), tr("Flipped"), True)))
        v.addLayout(r)
        lb = QLabel(tr("Crop - choose a ratio, adjust the frame in the picture, then Apply:"))
        lb.setWordWrap(True)
        v.addWidget(lb)
        grid = QGridLayout()
        for i, rt in enumerate(RATIOS + ("free",)):
            b = self._btn(rt if rt != "free" else tr("Free"), lambda rt=rt: self.crop_ratio(rt))
            grid.addWidget(b, i // 4, i % 4)
        v.addLayout(grid)
        r = QHBoxLayout()
        r.addWidget(self._btn(tr("Apply crop"), self.apply_crop))
        r.addWidget(self._btn(tr("Cancel crop"), self.cancel_crop))
        v.addLayout(r)
        v.addWidget(self._btn(tr("Straighten / perspective..."), lambda: run_straighten(self, self.main),
                              tr("Turn a crooked picture straight, or flatten a photographed document or sign")))
        v.addWidget(QLabel(tr("Size (pixels):")))
        r = QHBoxLayout()
        self.sp_w, self.sp_h = QSpinBox(), QSpinBox()
        for s in (self.sp_w, self.sp_h):
            s.setRange(1, 20000)
        self.sp_w.setPrefix("B ")
        self.sp_h.setPrefix("H ")
        self.keep = QCheckBox(tr("Lock"))
        self.keep.setChecked(True)
        self.sp_w.valueChanged.connect(lambda x: self._link_size("w"))
        self.sp_h.valueChanged.connect(lambda x: self._link_size("h"))
        r.addWidget(self.sp_w)
        r.addWidget(self.sp_h)
        r.addWidget(self.keep)
        r.addWidget(self._btn(tr("Change"), self.apply_resize))
        v.addLayout(r)
        v.addWidget(self._btn(tr("Sharpen and enlarge (AI)..."), self.enhance,
                              tr("Rebuilds edges and details with an AI model on this computer - no internet and no API key needed")))
        return g

    def _grp_adjust(self, bake=True):
        g = QGroupBox(tr("Adjustments"))
        v = QVBoxLayout(g)
        self.sliders, self.vals = {}, {}
        for key, (label, mn, mx) in E.SLIDERS.items():
            row = QHBoxLayout()
            lb = QLabel(tr(label))
            lb.setMinimumWidth(130)
            s = QSlider(Qt.Horizontal)
            s.setRange(mn, mx)
            s.setValue(E.DEFAULTS[key])
            val = QLabel(str(E.DEFAULTS[key]))
            val.setMinimumWidth(32)
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            s.valueChanged.connect(lambda x, k=key: self._slider(k, x))
            s.mouseDoubleClickEvent = lambda e, k=key: self.sliders[k].setValue(E.DEFAULTS[k])
            row.addWidget(lb)
            row.addWidget(s, 1)
            row.addWidget(val)
            v.addLayout(row)
            self.sliders[key], self.vals[key] = s, val
        r = QHBoxLayout()
        r.addWidget(QLabel(tr("Colour tone:")))
        self.b_tint = QPushButton("")
        self.b_tint.setFixedWidth(60)
        self.b_tint.clicked.connect(self._pick_tint)
        self._paint_tint()
        r.addWidget(self.b_tint)
        r.addStretch(1)
        r.addWidget(self._btn(tr("Reset all"), self.reset_all))
        v.addLayout(r)
        if bake:
            v.addWidget(self._btn(tr("Apply the adjustments to the picture"), lambda: self.bake(),
                                  tr("Makes the adjustments part of the picture (can be undone with Ctrl+Z). Saving, copying and exporting always include them.")))
        return g

    def _grp_tones(self):
        g = QGroupBox(tr("Levels and curves"))
        v = QVBoxLayout(g)
        self.hist = HistogramView()
        self.hist.setToolTip(tr("The tones of the result: dark to the left, light to the right"))
        v.addWidget(self.hist)
        r = QHBoxLayout()
        r.addWidget(QLabel(tr("Colour channel:")))
        self.c_chan = QComboBox()
        for lbl, k in ((tr("All colours"), "rgb"), (tr("Red"), "r"), (tr("Green"), "g"), (tr("Blue"), "b")):
            self.c_chan.addItem(lbl, k)
        self.c_chan.currentIndexChanged.connect(lambda *_: self._sync_curve())
        r.addWidget(self.c_chan, 1)
        r.addWidget(self._btn(tr("Reset"), self.reset_tones, tr("Resets levels and curves for all channels")))
        v.addLayout(r)
        self.curve = CurveView()
        self.curve.step.connect(lambda k: self._step(k, True))
        self.curve.changed.connect(self._tone_changed)
        v.addWidget(self.curve)
        lb = QLabel(tr("Click the line to add a point and drag it. The handles below set black, middle tone and white."))
        lb.setWordWrap(True)
        v.addWidget(lb)
        return g

    # ------------------------------------------------------------------ levels, curves, auto-correct
    def _sync_curve(self):
        k = self.c_chan.currentData()
        self.curve.set_state(k, self.params["curves"][k], self.params["levels"][k])

    def _tone_changed(self, what, value):
        self.params[what] = {**self.params[what], self.curve.channel: value}
        self._show_mask = False
        self._tm.start()

    def reset_tones(self):
        if all(self.params[k] == E.DEFAULTS[k] for k in ("levels", "curves")):
            return
        self._step("tones", True)
        self._set_params({**self.params, "levels": E.DEFAULTS["levels"], "curves": E.DEFAULTS["curves"]})

    def auto_correct(self):
        self._ensure_small()
        a = self._small_a
        if self.params["mask"] is not None:           # judge only the marked area
            a = np.where(self.params["mask"].at(a.shape[1], a.shape[0]) > 127, a, 0)
        lv = E.auto_levels(self._small, a)
        if lv == self.params["levels"]:
            self.status.emit(tr("Auto-correct: nothing to improve."))
            return
        self._step("auto", True)
        self._show_mask = False
        self._set_params({**self.params, "levels": lv})
        self.status.emit(tr("Auto-correct done - Ctrl+Z undoes it."))

    # ------------------------------------------------------------------ before / after
    def _before_image(self) -> QImage:
        """The oldest picture since loading that has the same size as now (after a crop: the picture right after the crop)."""
        size = self.scene.base_image.size()
        out = self.scene.base_image
        for snap in reversed(self.history[:self.hidx + 1]):
            if snap["img"].size() != size:
                break
            out = snap["img"]
            if snap is self._first:
                break
        return out

    def show_before(self, on: bool):
        if self._before is not None:
            self.scene.removeItem(self._before)
            self._before = None
            self._before_lbl.deleteLater()
        if on:
            self._before = QGraphicsPixmapItem(QPixmap.fromImage(self._before_image()))
            self._before.setZValue(1e9)
            self._before.setAcceptedMouseButtons(Qt.NoButton)
            self.scene.addItem(self._before)
            self._before_lbl = QLabel(tr("Before"), self.view)
            self._before_lbl.setStyleSheet("background:#d0202020;color:white;padding:4px 10px;border-radius:6px;font-weight:bold;")
            self._before_lbl.move(12, 12)
            self._before_lbl.show()

    # ------------------------------------------------------------------ undo for the adjustments
    def _step(self, key, force=False):
        """Remembers the adjustments before a change. A slider being dragged is one step, not one per pixel."""
        now = time.monotonic()
        k, t = self._last_step
        self._last_step = (key, now)
        if not force and k == key and now - t < 0.8:
            return
        self._pundo.append((self.history[self.hidx], dict(self.params), False))
        del self._pundo[:-200]
        self._predo.clear()
        self.state_changed.emit()

    def _set_params(self, p: dict):
        self.params = dict(p)
        for k, s in self.sliders.items():
            s.blockSignals(True)
            s.setValue(p[k])
            s.blockSignals(False)
            self.vals[k].setText(str(p[k]))
        self._paint_tint()
        self._sync_curve()
        self._sync_hsl()
        self._refresh_preview()

    def _absorb(self):
        """The next commit makes the adjustments part of the picture; undoing that commit brings the sliders back."""
        if not E.is_default(self.params) or self.params["mask"] is not None:
            self._pundo.append((self.history[self.hidx], dict(self.params), True))
            self._set_params(E.DEFAULTS)

    def _commit_state(self):
        self._predo.clear()
        self._last_step = ("", 0.0)
        super()._commit_state()
        # every healed spot keeps a copy of the picture: with large pictures, forget the oldest steps in time
        size = {id(s["img"]): s["img"].sizeInBytes() for s in self.history}
        while len(self.history) > 6 and sum(size.values()) > self.MAX_HISTORY_BYTES:
            self.history.pop(0)
            self.hidx -= 1
            self.saved_idx -= 1
            size = {id(s["img"]): s["img"].sizeInBytes() for s in self.history}

    def can_undo(self):
        return super().can_undo() or bool(self._pundo and self._pundo[-1][0] is self.history[self.hidx])

    def can_redo(self):
        return super().can_redo() or bool(self._predo and self._predo[-1][0] is self.history[self.hidx])

    def _swap(self, src, dst):
        snap, p, tied = src.pop()
        dst.append((snap, dict(self.params), tied))
        self._last_step = ("", 0.0)
        self._set_params(p)
        return tied

    def undo(self):
        if self._pundo and self._pundo[-1][0] is self.history[self.hidx]:
            self._swap(self._pundo, self._predo)
            self.state_changed.emit()
            return
        super().undo()
        if self._pundo and self._pundo[-1][2] and self._pundo[-1][0] is self.history[self.hidx]:
            self._swap(self._pundo, self._predo)
            self.state_changed.emit()

    def redo(self):
        if self._predo and self._predo[-1][0] is self.history[self.hidx]:
            if not self._swap(self._predo, self._pundo):
                self.state_changed.emit()
                return
        super().redo()

    def _grp_ai(self):
        g = QGroupBox(tr("AI analysis and optimising (Gemini)"))
        v = QVBoxLayout(g)
        grid = QGridLayout()
        items = [(tr("AI sharpness"), lambda: self.ai_sharpen()), (tr("AI auto-optimise"), lambda: self.ai_all()),
                 (tr("AI exposure"), lambda: self.ai_exposure()), (tr("AI colour"), lambda: self.ai_color()),
                 (tr("Subject analysis"), lambda: self.ai_analyze("motif")), (tr("Technical analysis"), lambda: self.ai_analyze("tech")),
                 (tr("Complete analysis"), lambda: self.ai_analyze("full")), (tr("Improvement tips"), lambda: self.ai_analyze("improve"))]
        self.ai_btns = []
        for i, (t, fn) in enumerate(items):
            b = self._btn(t, fn)
            self.ai_btns.append(b)
            grid.addWidget(b, i // 2, i % 2)
        v.addLayout(grid)
        self.ai_status = QLabel("")
        self.ai_status.setWordWrap(True)
        v.addWidget(self.ai_status)
        v.addWidget(QLabel(tr("Own AI instruction (sent with all analyses and optimisations):")))
        self.custom = QTextEdit()
        self.custom.setFixedHeight(70)
        self.custom.setPlaceholderText(tr("E.g.: make it warmer and more dramatic / add rounded corners / crop to 1:1 / write 'Summer 2026' in the corner"))
        v.addWidget(self.custom)
        v.addWidget(QLabel(tr("Reference (optional) - a picture or a text file the AI may use:")))
        r = QHBoxLayout()
        r.addWidget(self._btn(tr("Attach file..."), self.ref_file))
        self.url = QLineEdit()
        self.url.setPlaceholderText(tr("or paste a picture URL"))
        r.addWidget(self.url, 1)
        r.addWidget(self._btn(tr("Fetch"), self.ref_url))
        v.addLayout(r)
        r = QHBoxLayout()
        self.ref_lbl = QLabel(tr("No reference attached"))
        self.ref_lbl.setWordWrap(True)
        r.addWidget(self.ref_lbl, 1)
        r.addWidget(self._btn(tr("Remove"), self.ref_clear))
        v.addLayout(r)
        grid = QGridLayout()
        for i, (t, fn, tip) in enumerate([
                (tr("AI creative edit"), lambda: self.ai_creative(), tr("Does what you write in the instruction field: crop, rounded corners, border, text, logo overlay ...")),
                (tr("AI style / film look"), lambda: self.ai_style(), tr("Suggests a film look that fits the picture")),
                (tr("AI fix problems"), lambda: self.ai_fix(), tr("Finds problems (exposure, white balance, noise ...) and corrects them"))]):
            b = self._btn(t, fn, tip)
            self.ai_btns.append(b)
            grid.addWidget(b, 0, i)
        v.addLayout(grid)
        self.result = QTextBrowser()
        self.result.setMinimumHeight(130)
        self.result.setPlaceholderText(tr("Load a picture and click an analysis..."))
        v.addWidget(self.result)
        return g

    def _grp_export(self):
        g = QGroupBox(tr("Export"))
        f = QGridLayout(g)
        self.c_fmt = QComboBox()
        for lbl, k in E.EXPORT_FORMATS:
            self.c_fmt.addItem(tr(lbl), k)
        self.c_q = QComboBox()
        for q, lbl in E.QUALITIES:
            self.c_q.addItem(tr(lbl), q)
        self.c_q.setCurrentIndex(2)
        self.c_res = QComboBox()
        for lbl, s in ((tr("Original"), 1.0), ("25%", .25), ("50%", .5), ("75%", .75), ("150%", 1.5), ("200%", 2.0), ("300%", 3.0), (tr("Own width (px)..."), 0)):
            self.c_res.addItem(lbl, s)
        self.sp_cw = QSpinBox()
        self.sp_cw.setRange(16, 30000)
        self.sp_cw.setValue(3840)
        self.sp_cw.setSuffix(" px")
        self.sp_cw.hide()
        self.c_dpi = QComboBox()
        for d in E.DPIS:
            self.c_dpi.addItem(f"{d} DPI", d)
        self.c_dpi.setCurrentIndex(3)
        self.c_bit = QComboBox()
        self.c_bit.addItem(tr("8-bit (standard)"), 8)
        self.c_bit.addItem(tr("16-bit (PNG / TIFF)"), 16)
        for i, (lbl, wd) in enumerate(((tr("Format:"), self.c_fmt), (tr("Quality:"), self.c_q), (tr("Resolution:"), self.c_res),
                                       ("", self.sp_cw), ("DPI:", self.c_dpi), (tr("Bit depth:"), self.c_bit))):
            f.addWidget(QLabel(lbl), i, 0)
            f.addWidget(wd, i, 1)
        self.c_res.currentIndexChanged.connect(lambda *_: (self.sp_cw.setVisible(self.c_res.currentData() == 0), self._export_info()))
        for c in (self.c_fmt, self.c_q, self.c_dpi, self.c_bit):
            c.currentIndexChanged.connect(lambda *_: self._export_info())
        self.sp_cw.valueChanged.connect(lambda *_: self._export_info())
        self.exp_info = QLabel("")
        self.exp_info.setWordWrap(True)
        f.addWidget(self.exp_info, 6, 0, 1, 2)
        f.addWidget(self._btn(tr("Export..."), lambda: self.export(False)), 7, 0)
        f.addWidget(self._btn(tr("Export the crop frame..."), lambda: self.export(True)), 7, 1)
        return g

    # ------------------------------------------------------------------ picture handling
    def _on_state(self):
        key = self.scene.base_image.cacheKey()
        if key != self._key:
            self._key = key
            self._small = None
            self._pcache = {}
            self._src_hist = None
            w, h = self.image_size()
            self.sp_w.blockSignals(True); self.sp_h.blockSignals(True)
            self.sp_w.setValue(w); self.sp_h.setValue(h)
            self.sp_w.blockSignals(False); self.sp_h.blockSignals(False)
            self.lbl_file.setText(f"{self.source_path or self.title_text}\n{w} x {h} px")
            self._export_info()
            self._refresh_preview()

    def _ensure_small(self):
        if self._small is not None:
            return
        img = self.scene.base_image
        if img.width() > PREVIEW_W:
            img = img.scaledToWidth(PREVIEW_W, Qt.SmoothTransformation)
        pil = _pil_from_qimage(img)
        a = np.asarray(pil)
        self._small = np.ascontiguousarray(a[..., :3])
        self._small_a = np.ascontiguousarray(a[..., 3])
        self._scale = self.scene.base_image.width() / max(1, img.width())

    def _refresh_preview(self):
        self._sync_local()
        self._ensure_small()
        if self._src_hist is None:
            self._src_hist = E.histogram(self._small, self._small_a)
            self.curve.set_hist(self._src_hist)
        if E.is_default(self.params):
            self.pv.hide()
            self.hist.set_hist(self._src_hist)
            return
        rgb = E.process(self._small, self.params, seed=1, cache=self._pcache)
        self.hist.set_hist(E.histogram(rgb, self._small_a))
        out = np.dstack([rgb, self._small_a])
        h, w, _ = out.shape
        q = QImage(out.tobytes(), w, h, w * 4, QImage.Format_RGBA8888).copy()
        self.pv.setPixmap(QPixmap.fromImage(q))
        self.pv.setScale(self._scale)
        self.pv.setPos(0, 0)
        self.pv.show()

    def _slider(self, key, v):
        self._step(key)
        self._show_mask = False
        self.params[key] = v
        self.vals[key].setText(str(v))
        self._tm.start()

    def _paint_tint(self):
        c = self.params["colortint"]
        self.b_tint.setStyleSheet(f"background:{c};border:1px solid #888;min-height:18px;")

    def _pick_tint(self):
        c = QColorDialog.getColor(QColor(self.params["colortint"]), self, tr("Colour tone:"))
        if c.isValid():
            self._step("colortint", True)
            self.params["colortint"] = c.name()
            self._paint_tint()
            self._tm.start()

    def reset_all(self):
        if not E.is_default(self.params):
            self._step("reset", True)
            self._set_params({**E.DEFAULTS, "mask": self.params["mask"]})

    def set_values(self, d: dict) -> list:
        """Sets sliders from an AI answer ({'whiteBalance': 10, ...}); returns the names that were used."""
        used, p = [], dict(self.params)
        for name, val in (d or {}).items():
            k = str(name).lower().replace("_", "")
            if k in E.AI_KEYS and val is not None:
                try:
                    v = int(round(float(val)))
                except Exception:
                    continue
                key = E.AI_KEYS[k]
                _l, mn, mx = E.SLIDERS[key]
                p[key] = max(mn, min(mx, v))
                used.append(key)
        if p != self.params:                      # all values together are one step to undo
            self._step("ai", True)
            self._set_params(p)
        return used

    def bake(self, quiet=False):
        if E.is_default(self.params):
            return
        p = dict(self.params)
        self._absorb()
        self.apply_op(lambda im: E.process_pil(im, p), tr("Adjustments applied"))

    # a marked area belongs to the picture as it looks now, so it is finished before anything changes the picture
    def apply_op(self, fn, label="", flatten=False, base_only=True):
        self.finish_local()
        super().apply_op(fn, label, flatten, base_only)

    def crop_to(self, r):
        self.finish_local()
        super().crop_to(r)

    def crop_to_area(self):
        self.finish_local()
        super().crop_to_area()

    def export_image(self) -> QImage:
        """What you see: the adjusted picture in full size with the annotations, unadjusted, on top."""
        self.show_before(False)
        if E.is_default(self.params):
            return super().export_image()
        sc, pm = self.scene, self.scene.base_item.pixmap()
        out = E.process_pil(_pil_from_qimage(sc.base_image), self.params)
        sc.base_item.setPixmap(QPixmap.fromImage(imaging.pil_to_qimage(out)))
        try:
            return super().export_image()
        finally:
            sc.base_item.setPixmap(pm)

    def load_image(self, img: QImage, title: str, path=None):
        if img.isNull():
            return False
        self._absorb()
        self.replace_image(img)
        self._first = self.history[self.hidx]
        self.title_text = title
        self.source_path = path
        self.saved_idx = self.hidx
        self._key = None
        self._on_state()
        self.state_changed.emit()
        return True

    def to_history(self):
        img = self.export_image()
        e = self.main._history_add(img, self.title_text.replace("Studio: ", "") or "Studio")
        if e is None:
            QMessageBox.information(self, "SnapStudio", tr("The side panel history is turned off in the settings."))
            return
        self.main.statusBar().showMessage(tr("Added to the side panel"), 4000)

    def load_dialog(self):
        f, _ = QFileDialog.getOpenFileName(self, tr("Load picture..."), self.main.cfg.get("last_dir") or "", imaging.OPEN_FILTER)
        if f:
            img = QImage(f)
            if not self.load_image(img, os.path.basename(f), f):
                QMessageBox.warning(self, "SnapStudio", tr("Could not open the picture."))
            else:
                self.main.cfg.set("last_dir", os.path.dirname(f))

    def load_clipboard(self):
        from PySide6.QtWidgets import QApplication
        img = QApplication.clipboard().image()
        if img.isNull():
            QMessageBox.information(self, "SnapStudio", tr("There is no picture on the clipboard."))
            return
        self.load_image(img, tr("Clipboard"), None)

    # ------------------------------------------------------------------ crop / size
    def crop_ratio(self, rt):
        if not self.scene.crop_item:
            self.start_crop()
        ci = self.scene.crop_item
        if ci is None:
            return
        iw, ih = self.image_size()
        if rt == "free":
            r = QRectF(iw * .1, ih * .1, iw * .8, ih * .8)
        else:
            a, b = (float(x) for x in rt.split(":"))
            ar = a / b
            w = min(iw, ih * ar) * .9
            h = w / ar
            r = QRectF((iw - w) / 2, (ih - h) / 2, w, h)
        ci.prepareGeometryChange()
        ci.rect = r
        ci.update()
        self._crop_rect_changed(r)
        self._crop_ratio = None if rt == "free" else ar

    def _link_size(self, who):
        if not self.keep.isChecked():
            return
        w, h = self.image_size()
        self.sp_w.blockSignals(True); self.sp_h.blockSignals(True)
        if who == "w":
            self.sp_h.setValue(max(1, round(self.sp_w.value() * h / w)))
        else:
            self.sp_w.setValue(max(1, round(self.sp_h.value() * w / h)))
        self.sp_w.blockSignals(False); self.sp_h.blockSignals(False)
        self._export_info()

    def apply_resize(self):
        w, h = self.sp_w.value(), self.sp_h.value()
        if (w, h) == self.image_size():
            return
        self.apply_op(lambda im: imaging.resize(im, w, h), tr("Resized to {w} x {h}").replace("{w}", str(w)).replace("{h}", str(h)), True)

    def enhance(self):
        from .enhance_ui import run
        run(self, self.main.cfg, self.main)

    # ------------------------------------------------------------------ export
    def _export_dims(self):
        w, h = self.image_size()
        s = self.c_res.currentData()
        return E.export_dims(w, h, s or 1.0, self.sp_cw.value() if s == 0 else 0)

    def _export_info(self):
        if not hasattr(self, "exp_info"):
            return
        w, h = self._export_dims()
        dpi = self.c_dpi.currentData()
        self.exp_info.setText(f"{w} x {h} px | {dpi} DPI | {self.c_bit.currentData()}-bit | " +
                              tr("print size: {a} x {b} cm").replace("{a}", f"{w / dpi * 2.54:.1f}").replace("{b}", f"{h / dpi * 2.54:.1f}"))

    def export(self, crop_only=False):
        img = self.export_image()
        crop = None
        if crop_only:
            ci = self.scene.crop_item
            if not ci:
                QMessageBox.information(self, "SnapStudio", tr("Start a crop first (choose a ratio) and place the frame."))
                return
            r = ci.rect.toAlignedRect().intersected(img.rect())
            img = img.copy(r)
        fmt = self.c_fmt.currentData()
        base = os.path.splitext(os.path.basename(self.source_path or "picture"))[0]
        start = os.path.join(self.main.cfg.get("save_dir") or "", f"{base}_studio.{'jpg' if fmt == 'jpg' else fmt}")
        path, _ = QFileDialog.getSaveFileName(self, tr("Export..."), start, f"{fmt.upper()} (*.{fmt})")
        if not path:
            return
        im = _pil_from_qimage(img)
        w, h = E.export_dims(im.width, im.height, self.c_res.currentData() or 1.0, self.sp_cw.value() if self.c_res.currentData() == 0 else 0)
        try:
            out = E.save_export(im, path, fmt, self.c_q.currentData(), self.c_dpi.currentData(), self.c_bit.currentData(), (w, h))
        except Exception as e:  # noqa
            QMessageBox.warning(self, "SnapStudio", f"{tr('Could not save')}: {e}")
            return
        self.main.cfg.set("save_dir", os.path.dirname(out))
        self.status.emit(f"{tr('Exported')}: {out}")
        self.ai_status.setText(f"✅ {tr('Exported')}: {out}")

    # ------------------------------------------------------------------ AI
    def _lang(self):
        return "Swedish" if language() == "sv" else "English"

    def _client(self):
        key = gm.get_key(self.main.cfg)
        if not key:
            r = QMessageBox.question(self, tr("Gemini API key"), tr("No Gemini API key is set yet. Open the settings to add one?"))
            if r == QMessageBox.Yes:
                self.main.open_settings("ai")
            return None
        return gm.GeminiClient(key, self.main.cfg.get("gemini.base_url", ""))

    def _preview_jpeg(self) -> bytes:
        self._ensure_small()
        rgb = E.process(self._small, self.params, seed=1) if not E.is_default(self.params) else self._small
        buf = io.BytesIO()
        Image.fromarray(rgb).save(buf, "JPEG", quality=90)
        return buf.getvalue()

    def _ref_ctx(self) -> str:
        r = self.ref
        if not r:
            return ""
        if r["type"] == "image":
            return (f'\n\nA reference picture "{r["name"]}" ({r["pil"].width}x{r["pil"].height}px) is attached as the second image. '
                    "The user may want it used as a logo / overlay / style example.")
        return f'\n\nReference document "{r["name"]}":\n{r["text"][:6000]}'

    def _custom(self) -> str:
        return self.custom.toPlainText().strip()

    def _busy(self, on, msg=""):
        for b in self.ai_btns:
            b.setEnabled(not on)
        if msg:
            self.ai_status.setText(msg)

    def _ask(self, prompt, on_done, json_mode=True, msg="", system=""):
        if self._job is not None and self._job.isRunning():
            return
        c = self._client()
        if c is None:
            return
        parts = [gm.text_part(prompt), gm.image_part(self._preview_jpeg(), "image/jpeg")]
        if self.ref and self.ref["type"] == "image":
            buf = io.BytesIO()
            self.ref["pil"].convert("RGB").save(buf, "JPEG", quality=88)
            parts.append(gm.image_part(buf.getvalue(), "image/jpeg"))
        model = self.main.cfg.get("gemini.model") or gm.DEFAULT_TEXT_MODEL
        self._busy(True, "⏳ " + (msg or tr("The AI is working...")))
        self._job = Job(lambda: c.generate(model, parts, system=system, json_mode=json_mode, temperature=0.3).text, parent=self)

        def ok(text):
            self._busy(False)
            try:
                on_done(gm.parse_json_loose(text) if json_mode else text)
            except Exception as e:  # noqa
                self.ai_status.setText("⚠️ " + tr("Could not read the AI answer - try again."))
                self.result.setPlainText(str(text)[:4000])

        def bad(e):
            from .ai_ui import friendly_error
            self._busy(False)
            self.ai_status.setText("⚠️ " + friendly_error(str(e)))
        self._job.done.connect(ok)
        self._job.error.connect(bad)
        self._job.start()

    def _user_extra(self, label):
        c = self._custom()
        return f'\nThe user also wants: "{c}"' if c else ""

    def ai_analyze(self, kind):
        L = self._lang()
        extra = f'\n\nThe user\'s extra instruction / question: "{self._custom()}"\nAnswer that too.' if self._custom() else ""
        p = {"motif": "You are a professional photo critic. Analyse the SUBJECT of this picture in detail: composition, story, mood, strengths, areas to improve. Rate: composition (1-10), story (1-10), technical quality (1-10), overall (1-10).",
             "tech": "You are a photo technician. Make a TECHNICAL analysis: estimated camera / lens, aperture, shutter speed, ISO, depth of field, noise, dynamic range, white balance, sharpness (overall and edge), chromatic aberration, distortion. Rate each aspect 1-10.",
             "full": "You are an expert photo critic. Make a COMPLETE analysis. Part 1: SUBJECT - composition, story, mood, visual impact. Part 2: TECHNIQUE - estimated settings, sharpness, noise, dynamic range, white balance, lens quality. Part 3: IMPROVEMENTS - concrete steps (camera settings, composition, lighting, post-processing). Rate 1-10: composition, technique, light, story, total.",
             "improve": "You are a photo coach. Give CONCRETE improvement suggestions: 1) camera settings 2) composition 3) lighting 4) post-processing steps (Lightroom / Photoshop) 5) an alternative approach if the picture were retaken. Be constructive but honest."}[kind]

        def done(text):
            self.result.setMarkdown(text)
            self.ai_status.setText("✅ " + tr("Done"))
        self._ask(f"{p}\nAnswer in {L}.{extra}{self._ref_ctx()}", done, json_mode=False, msg=tr("Analysing..."))

    def _done_values(self, text_ok):
        def done(d):
            used = self.set_values(d)
            expl = d.get("reason") or d.get("explanation") or ""
            self.ai_status.setText("✅ " + text_ok + (f" - {expl}" if expl else ""))
            if expl:
                self.result.setPlainText(str(expl))
        return done

    def ai_sharpen(self):
        self._ask(f'Analyse this picture carefully. Decide the best sharpening (0-100) from: 1) noise level (high noise = less sharpening), '
                  f'2) subject type (landscape / portrait / macro), 3) existing sharpness, 4) texture and edge detail. Return EXACTLY this JSON and nothing else: '
                  f'{{"sharpness":XX,"clarity":XX,"reason":"short reason in {self._lang()}"}}{self._user_extra("")}',
                  self._done_values(tr("AI sharpness set")), msg=tr("Analysing noise and structure..."))

    def ai_all(self):
        self._ask('You are an expert photo editor. Analyse this picture and decide the best editing values.' + self._user_extra("") +
                  ' Consider exposure, contrast, colour balance, sharpness, highlights, shadows, saturation. Return EXACTLY this JSON and nothing else: '
                  '{"brightness":X,"contrast":X,"saturation":X,"highlights":X,"shadows":X,"whiteBalance":X,"tint":X,"sharpness":X,"clarity":X,"dehaze":X,"vignette":X,"reason":"short"}. '
                  'Ranges: brightness -100..100, contrast 50..150, saturation 50..150, highlights -100..100, shadows -100..100, whiteBalance -100..100, tint -50..50, sharpness 0..80, clarity 0..60, dehaze 0..50, vignette 0..30. '
                  f'Write the reason in {self._lang()}.', self._done_values(tr("All settings optimised")), msg=tr("Optimising all settings..."))

    def ai_exposure(self):
        self._ask('Analyse the exposure of this picture. Return EXACTLY this JSON: {"brightness":X,"contrast":X,"highlights":X,"shadows":X} where brightness -100..100, '
                  'contrast 50..150, highlights -100..100, shadows -100..100. Goal: optimal exposure without clipping.' + self._user_extra(""),
                  self._done_values(tr("Exposure optimised")), msg=tr("Optimising exposure..."))

    def ai_color(self):
        self._ask('Analyse the colours of this picture. Return EXACTLY this JSON: {"saturation":X,"whiteBalance":X,"tint":X} where saturation 50..170, '
                  'whiteBalance -80..80, tint -50..50. Goal: natural, lively colours with correct white balance.' + self._user_extra(""),
                  self._done_values(tr("Colour optimised")), msg=tr("Optimising colour..."))

    def ai_style(self):
        def done(d):
            self.set_values(d)
            self.result.setHtml(f"<b>🎬 {d.get('style', 'Film look')}</b><br>{d.get('explanation', '')}")
            self.ai_status.setText("✅ " + tr("Style") + f": {d.get('style', '')}")
        self._ask(f'Analyse this picture and suggest a film emulation / style that suits the subject.{self._user_extra("")}{self._ref_ctx()}\n'
                  f'Choose among: {FILMS}.\nReturn EXACTLY this JSON: {{"style":"name","brightness":X,"contrast":X,"saturation":X,"highlights":X,"shadows":X,'
                  f'"whiteBalance":X,"tint":X,"sharpness":X,"clarity":X,"dehaze":X,"vignette":X,"sepia":X,"grain":X,"explanation":"why this style fits, in {self._lang()}"}}\n'
                  'All values required. brightness -100..100, contrast 0..200, saturation 0..200, highlights/shadows -100..100, whiteBalance/tint -100..100, the rest 0..100.',
                  done, msg=tr("Choosing a film look..."))

    def ai_fix(self):
        def done(d):
            self.set_values(d)
            probs = "".join(f"<li>{p}</li>" for p in d.get("problems", []))
            self.result.setHtml(f"<b>🔧 {tr('Problems found')}:</b><ul>{probs}</ul><b>✅ {tr('Fix')}:</b> {d.get('explanation', '')}")
            self.ai_status.setText("✅ " + tr("{n} problem(s) fixed").replace("{n}", str(len(d.get("problems", [])))))
        self._ask(f'You are an expert in image diagnostics. Analyse this picture carefully.{self._user_extra("")}{self._ref_ctx()}\n'
                  'Identify ALL problems: exposure (over / under, clipped highlights, blocked shadows), white balance (warm / cold, green / magenta cast), contrast, '
                  'saturation, sharpness / motion blur, noise, haze, composition (needs crop?).\nReturn EXACTLY this JSON: {"problems":["problem 1","problem 2"],'
                  '"brightness":X,"contrast":X,"saturation":X,"highlights":X,"shadows":X,"whiteBalance":X,"tint":X,"sharpness":X,"clarity":X,"dehaze":X,"vignette":X,'
                  f'"sepia":0,"grain":0,"explanation":"summary of the fixes, in {self._lang()}"}}\nAll slider values required (contrast 0..200, saturation 0..200, others as usual). '
                  'Write the problems in ' + self._lang() + '.', done, msg=tr("Finding and fixing problems..."))

    def ai_creative(self):
        instr = self._custom()
        if not instr:
            QMessageBox.information(self, "SnapStudio", tr("Write an instruction in the text field first."))
            return
        w, h = self.image_size()
        has_ref = bool(self.ref and self.ref["type"] == "image")
        spec = ('Operations you may use (a JSON list, executed in order):\n'
                '{"op":"crop","aspect":"1:1"}  centred crop to a ratio (optional "x","y" 0..1 to shift)\n'
                '{"op":"crop","x":0.1,"y":0.1,"w":0.8,"h":0.8}  crop with fractions of the picture\n'
                '{"op":"resize","width":1200}  (height optional, keeps the ratio)\n{"op":"rotate","angle":90}\n{"op":"flip","dir":"h"}  (h or v)\n'
                '{"op":"rounded","radius_pct":10}  rounded corners (percent of the short side, max 50)\n'
                '{"op":"border","width_pct":3,"color":"#ffffff"}\n{"op":"pad","aspect":"16:9","color":"#000000"}  add bars to reach a ratio\n'
                '{"op":"text","text":"Hello","x":0.5,"y":0.9,"size_pct":6,"color":"#ffffff","opacity":0.8,"anchor":"center","bold":true,"shadow":true}  '
                'x,y are fractions, size_pct is percent of the width, anchor one of center, tl, tr, bl, br\n'
                + ('{"op":"overlay","x":0.95,"y":0.95,"width_pct":15,"opacity":1,"anchor":"br"}  places the REFERENCE picture (the second image)\n' if has_ref else '')
                + '{"op":"blur","radius":4}\n{"op":"grayscale"}\n{"op":"invert"}\n')
        prompt = (f'You edit pictures. The user wants this done to the picture (the first image, {w}x{h}px):\n"{instr}"\n{self._ref_ctx()}\n\n{spec}\n'
                  'Return EXACTLY one JSON object and nothing else:\n{"operations":[...],"sliderChanges":{"brightness":null,"contrast":null,"saturation":null,'
                  '"highlights":null,"shadows":null,"whiteBalance":null,"tint":null,"sharpness":null,"clarity":null,"dehaze":null,"vignette":null,"sepia":null,"grain":null},'
                  f'"explanation":"short explanation in {self._lang()}"}}\nOnly set sliderChanges that are needed (null = no change). Only use the operations above.')

        def done(d):
            sc = d.get("sliderChanges") or {}
            self.set_values({k: v for k, v in sc.items() if v is not None})
            ops = d.get("operations") or []
            notes = []
            if ops:
                p = dict(self.params)
                ref = self.ref["pil"] if has_ref else None
                res = {}

                def fn(im):
                    im = E.process_pil(im, p)
                    out, n = E.run_ops(im, ops, ref)
                    res["n"] = n
                    return out
                self._absorb()
                self.apply_op(fn, tr("AI creative edit"), True)
                notes = res.get("n", [])
            msg = d.get("explanation") or tr("Done")
            if notes:
                msg += "\n⚠️ " + "; ".join(notes)
            self.result.setPlainText(msg)
            self.ai_status.setText("✅ " + tr("Creative edit applied"))
        self._ask(prompt, done, msg=tr("The AI is interpreting your instruction..."))

    # ---- reference
    def ref_file(self):
        f, _ = QFileDialog.getOpenFileName(self, tr("Attach file..."), "", "Pictures and text (*.png *.jpg *.jpeg *.bmp *.webp *.gif *.txt *.md *.csv *.json *.pdf);;All files (*)")
        if not f:
            return
        name = os.path.basename(f)
        ext = os.path.splitext(f)[1].lower()
        try:
            if ext in (".txt", ".md", ".csv", ".json"):
                with open(f, "r", encoding="utf-8", errors="replace") as fh:
                    self.ref = {"type": "text", "name": name, "text": fh.read(20000)}
            elif ext == ".pdf":
                from pypdf import PdfReader
                t = "\n".join((p.extract_text() or "") for p in PdfReader(f).pages[:15])
                self.ref = {"type": "text", "name": name, "text": t[:20000]}
            else:
                self.ref = {"type": "image", "name": name, "pil": Image.open(f).convert("RGBA")}
        except ImportError:
            QMessageBox.information(self, "SnapStudio", tr("Reading PDF files needs the package 'pypdf' (pip install pypdf)."))
            return
        except Exception as e:  # noqa
            QMessageBox.warning(self, "SnapStudio", str(e))
            return
        self._ref_show()

    def ref_url(self):
        u = self.url.text().strip()
        if not u:
            return
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "SnapStudio"})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read(15_000_000)
            self.ref = {"type": "image", "name": u.split("/")[-1].split("?")[0] or "url", "pil": Image.open(io.BytesIO(data)).convert("RGBA")}
        except Exception as e:  # noqa
            QMessageBox.warning(self, "SnapStudio", f"{tr('Could not fetch the picture')}: {e}")
            return
        self._ref_show()

    def _ref_show(self):
        r = self.ref
        self.ref_lbl.setText(f"📎 {r['name']}" + (f" ({r['pil'].width}x{r['pil'].height})" if r["type"] == "image" else f" ({len(r['text'])} " + tr("characters") + ")"))

    def ref_clear(self):
        self.ref = None
        self.ref_lbl.setText(tr("No reference attached"))
