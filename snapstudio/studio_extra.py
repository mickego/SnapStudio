"""Image Studio panels without AI: own presets, one colour at a time, adjusting a part of the picture, healing brush."""
import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QGraphicsPixmapItem, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
                               QMessageBox, QPushButton, QSlider, QVBoxLayout)

from . import studio_engine as E
from . import studio_local as SL
from .i18n import tr
from .studio_brush import BrushTool, raster

HUE_NAMES = {"red": ("Red", "#e53935"), "orange": ("Orange", "#fb8c00"), "yellow": ("Yellow", "#fdd835"), "green": ("Green", "#43a047"),
             "aqua": ("Turquoise", "#00acc1"), "blue": ("Blue", "#1e6fe5"), "purple": ("Purple", "#7e3ff2"), "magenta": ("Pink", "#e040c0")}


class StudioExtras:
    """Mixed into StudioTab."""

    def init_extras(self):
        self.brush = BrushTool(self)
        self.brush.stroke.connect(self._on_stroke)
        self.brush.source.connect(self._set_source)
        self.brush.picked.connect(self._pick_hue)
        self.brush.mode_changed.connect(self._brush_mode)
        self.brush.resize.connect(self._grow)
        self.tool_changed.connect(lambda t: self.brush.set_mode(""))
        self._heal_src = None
        self._show_mask = False
        self.mask_item = QGraphicsPixmapItem()
        self.mask_item.setZValue(0.6)
        self.mask_item.setAcceptedMouseButtons(Qt.NoButton)
        self.mask_item.hide()
        self.scene.addItem(self.mask_item)
        self.scene.overlays.append(self.mask_item)
        w, h = self.image_size()
        self.s_size.setValue(int(max(8, min(400, max(w, h) / 30))))
        self.brush.set_radius(self.s_size.value() / 2)

    # ------------------------------------------------------------------ helpers
    def _row(self, layout, label, slider, val, width=130):
        r = QHBoxLayout()
        lb = QLabel(label)
        lb.setMinimumWidth(width)
        val.setMinimumWidth(32)
        val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        r.addWidget(lb); r.addWidget(slider, 1); r.addWidget(val)
        layout.addLayout(r)

    def _toggle(self, text, mode, tip):
        b = QPushButton(text)
        b.setCheckable(True)
        b.setToolTip(tip)
        b.clicked.connect(lambda on, m=mode: self._choose_mode(m if on else ""))
        self.mode_btns[mode] = b
        return b

    # ------------------------------------------------------------------ presets
    def _grp_presets(self, batch=True):
        g = QGroupBox(tr("My presets"))
        v = QVBoxLayout(g)
        r = QHBoxLayout()
        self.c_preset = QComboBox()
        self.c_preset.setProperty("i18n_items", True)
        r.addWidget(self.c_preset, 1)
        r.addWidget(self._btn(tr("Use"), self.use_preset, tr("Sets all adjustments to the values in the preset (Ctrl+Z undoes)")))
        r.addWidget(self._btn(tr("Delete"), self.delete_preset))
        v.addLayout(r)
        r = QHBoxLayout()
        r.addWidget(self._btn(tr("Save adjustments as preset..."), self.save_preset))
        if batch:
            r.addWidget(self._btn(tr("Use on several pictures..."), self.batch, tr("Uses a preset or the current adjustments on many files. The originals are not changed.")))
        v.addLayout(r)
        self.fill_presets()
        return g

    def presets(self) -> dict:
        d = self.main.cfg.get("studio_presets")
        return d if isinstance(d, dict) else {}

    def fill_presets(self, current=""):
        self.c_preset.clear()
        for n in sorted(self.presets(), key=str.lower):
            self.c_preset.addItem(n)
        if current:
            self.c_preset.setCurrentIndex(max(0, self.c_preset.findText(current)))

    def _store_presets(self, d, current=""):
        self.main.cfg.set("studio_presets", d)
        self.main.cfg.save()
        for i in range(self.main.tabs.count()):           # other open tabs show the same list
            t = self.main.tabs.widget(i)
            t = getattr(t, "grade_panel", None) or t      # a video tab with its adjustments open
            if hasattr(t, "fill_presets") and t is not self:
                t.fill_presets(t.c_preset.currentText())
        self.fill_presets(current)

    def save_preset(self):
        if E.is_default(self.params):
            QMessageBox.information(self, "SnapStudio", tr("Change some adjustments first - then they can be saved as a preset."))
            return
        name, ok = QInputDialog.getText(self, tr("Save adjustments as preset..."), tr("Name of the preset:"), text=self.c_preset.currentText())
        name = name.strip()
        if not ok or not name:
            return
        if name in self.presets() and QMessageBox.question(
                self, "SnapStudio", tr("There is already a preset with that name. Replace it?")) != QMessageBox.Yes:
            return
        self._store_presets({**self.presets(), name: E.preset_of(self.params)}, name)
        self.status.emit(tr("Preset saved"))

    def use_preset(self):
        p = self.presets().get(self.c_preset.currentText())
        if p is None:
            return
        self._step("preset", True)
        self._show_mask = False
        self._set_params({**E.clean_params(p), "mask": self.params["mask"]})

    def delete_preset(self):
        n = self.c_preset.currentText()
        if n and QMessageBox.question(self, "SnapStudio", tr("Delete this preset?") + f"\n{n}") == QMessageBox.Yes:
            self._store_presets({k: v for k, v in self.presets().items() if k != n})

    def batch(self):
        from .studio_batch import BatchDialog
        ch = [(n, E.clean_params(p)) for n, p in sorted(self.presets().items(), key=lambda x: x[0].lower())]
        if not E.is_default(self.params):
            ch.insert(0, (tr("The current adjustments"), {**self.params, "mask": None}))
        if not ch:
            QMessageBox.information(self, "SnapStudio", tr("Change some adjustments first - then they can be saved as a preset."))
            return
        BatchDialog(ch, self.main.cfg.get("save_dir") or "", self).exec()

    # ------------------------------------------------------------------ one colour at a time
    def _grp_colors(self):
        g = QGroupBox(tr("One colour at a time"))
        v = QVBoxLayout(g)
        r = QHBoxLayout()
        self.c_hue = QComboBox()
        for k, (name, col) in HUE_NAMES.items():
            pm = QPixmap(16, 16)
            pm.fill(QColor(col))
            self.c_hue.addItem(QIcon(pm), tr(name), k)
        self.c_hue.currentIndexChanged.connect(lambda *_: self._sync_hsl())
        r.addWidget(self.c_hue, 1)
        r.addWidget(self._toggle(tr("Pick in the picture"), "pick", tr("Click a colour in the picture to choose it here")))
        r.addWidget(self._btn(tr("Reset"), self.reset_hsl, tr("Resets all the colours")))
        v.addLayout(r)
        self.hsl_s, self.hsl_v = [], []
        for i, lbl in enumerate((tr("Hue"), tr("Saturation"), tr("Lightness"))):
            s, val = QSlider(Qt.Horizontal), QLabel("0")
            s.setRange(-100, 100)
            s.valueChanged.connect(lambda x, i=i: self._hsl_changed(i, x))
            s.mouseDoubleClickEvent = lambda e, s=s: s.setValue(0)
            self._row(v, lbl, s, val)
            self.hsl_s.append(s); self.hsl_v.append(val)
        return g

    def _hsl_changed(self, i, x):
        k = self.c_hue.currentData()
        self._step(f"hsl:{k}:{i}")
        row = list(self.params["hsl"][k])
        row[i] = x
        self.params["hsl"] = {**self.params["hsl"], k: row}
        self.hsl_v[i].setText(str(x))
        self._show_mask = False
        self._tm.start()

    def _sync_hsl(self):
        row = self.params["hsl"][self.c_hue.currentData()]
        for s, val, x in zip(self.hsl_s, self.hsl_v, row):
            s.blockSignals(True)
            s.setValue(x)
            s.blockSignals(False)
            val.setText(str(x))

    def reset_hsl(self):
        if self.params["hsl"] != E.DEFAULTS["hsl"]:
            self._step("hsl", True)
            self._set_params({**self.params, "hsl": E.DEFAULTS["hsl"]})

    def _pick_hue(self, p: QPointF):
        self._ensure_small()
        x, y = int(p.x() / self._scale), int(p.y() / self._scale)
        h, w = self._small.shape[:2]
        if not (0 <= x < w and 0 <= y < h):
            return
        k = SL.nearest_hue(self._small[max(0, y - 2):y + 3, max(0, x - 2):x + 3].reshape(-1, 3).mean(axis=0))
        if k is None:
            self.status.emit(tr("That spot is almost grey - click a clearer colour."))
            return
        self.brush.set_mode("")
        self.c_hue.setCurrentIndex(self.c_hue.findData(k))

    # ------------------------------------------------------------------ part of the picture + healing brush
    def _grp_brush(self):
        g = QGroupBox(tr("Part of the picture and healing brush"))
        v = QVBoxLayout(g)
        r = QHBoxLayout()
        r.addWidget(self._toggle(tr("Paint area"), "paint", tr("Paint over the part you want to adjust. After that the sliders only change that part.")))
        r.addWidget(self._toggle(tr("Erase area"), "erase", tr("Paint away parts of the area")))
        r.addWidget(self._btn(tr("From selection"), self.mask_from_selection, tr("Uses the area marked with the tool Select area (F)")))
        v.addLayout(r)
        self.local_btns = [self._btn(tr("Invert"), self.invert_mask, tr("Adjust everything except the area")),
                           self._btn(tr("Show area"), self.toggle_mask, tr("Shows or hides the area in red")),
                           self._btn(tr("Done with the area"), self.finish_local, tr("Makes the changes part of the picture, so you can go on with the whole picture or another area")),
                           self._btn(tr("Discard area"), self.discard_local, tr("Removes the area and its adjustments"))]
        for pair in (self.local_btns[:2], self.local_btns[2:]):
            r = QHBoxLayout()
            for b in pair:
                r.addWidget(b)
            v.addLayout(r)
        v.addWidget(self._toggle(tr("Healing brush"), "heal", tr("Paint over dust, spots, scratches and small objects - they are replaced with texture from nearby. "
                                                                    "Alt+click chooses yourself where to copy from.")))
        self.s_size, self.l_size = QSlider(Qt.Horizontal), QLabel("")
        self.s_size.setRange(3, 600)
        self.s_size.valueChanged.connect(self._size)
        self._row(v, tr("Brush size"), self.s_size, self.l_size)
        self.s_soft, self.l_soft = QSlider(Qt.Horizontal), QLabel("60")
        self.s_soft.setRange(0, 100)
        self.s_soft.setValue(60)
        self.s_soft.valueChanged.connect(lambda x: self.l_soft.setText(str(x)))
        self._row(v, tr("Soft edge (area)"), self.s_soft, self.l_soft)
        self.l_local = QLabel("")
        self.l_local.setWordWrap(True)
        v.addWidget(self.l_local)
        return g

    def _size(self, x):
        self.l_size.setText(str(x))
        if hasattr(self, "brush"):
            self.brush.set_radius(x / 2)

    def _grow(self, d):
        v = self.s_size.value()
        self.s_size.setValue(max(v + 1, round(v * 1.15)) if d > 0 else min(v - 1, round(v * .87)))

    def _choose_mode(self, m):
        if m == "heal":
            self.finish_local()
        self.brush.set_mode(m)
        if m:
            self.view.setFocus()

    def _brush_mode(self, m):
        for k, b in self.mode_btns.items():
            b.setChecked(k == m)
        self._heal_src = None
        self._show_mask = m in ("paint", "erase")
        self._sync_local()

    def _sync_local(self):
        """Buttons, text and the red area follow the parameters (also after undo)."""
        if not hasattr(self, "mask_item"):
            return
        m = self.params["mask"]
        for b in self.local_btns:
            b.setEnabled(m is not None)
        mode = self.brush.mode
        hint = {"paint": tr("Paint over the part you want to change. Shift + mouse wheel changes the brush size, Esc puts the brush away."),
                "erase": tr("Paint over what should not be changed. Shift + mouse wheel changes the brush size, Esc puts the brush away."),
                "heal": tr("Paint over the spot. Alt+click first if you want to choose where to copy from. Shift + mouse wheel changes the brush size, Esc puts the brush away.")}.get(mode, "")
        if m is not None:
            hint = "<b>" + tr("The adjustments now only change the area you have marked.") + "</b>" + ("<br>" + hint if hint else "")
        self.l_local.setText(hint)
        self.l_local.setVisible(bool(hint))
        show = m is not None and self._show_mask
        if show:
            h, w = m.a.shape
            q = np.zeros((h, w, 4), np.uint8)              # premultiplied BGRA
            al = (m.a.astype(np.uint16) * 115 // 255).astype(np.uint8)
            q[..., 3] = al
            q[..., 2] = al
            self.mask_item.setPixmap(QPixmap.fromImage(QImage(q.data, w, h, w * 4, QImage.Format_ARGB32_Premultiplied).copy()))
            self.mask_item.setScale(self.image_size()[0] / w)
        self.mask_item.setVisible(show)

    def _set_mask(self, m):
        """Starts or changes the area. Adjustments of the whole picture are first made part of the picture."""
        if self.params["mask"] is None and not E.is_default(self.params):
            self.bake()
        self._step("mask", True)
        self._show_mask = True
        self._set_params({**self.params, "mask": m})

    def _on_stroke(self, mode, pts):
        if mode == "heal":
            self._heal(pts)
            return
        old = self.params["mask"]
        if mode == "erase" and old is None:
            return
        w, h = self.image_size()
        mw, mh = SL.Mask.size_for(w, h)
        if old is not None:
            mh, mw = old.a.shape
        s = raster(pts, self.brush.radius, self.s_soft.value() / 100, mw, mh, mw / w)
        new = (old or SL.Mask(np.zeros((mh, mw), np.uint8))).painted(s, mode == "erase")
        if new.empty() and old is None:
            return
        self._set_mask(new)

    def mask_from_selection(self):
        sel = self.scene.sel
        if not sel.has():
            self.status.emit(tr("Mark an area first with the tool Select area (F)."))
            return
        from PIL import Image, ImageFilter
        w, h = self.image_size()
        a = Image.fromarray(sel.mask).resize(SL.Mask.size_for(w, h), Image.BILINEAR)
        r = self.s_soft.value() / 100 * max(a.size) / 150
        a = np.asarray(a.filter(ImageFilter.GaussianBlur(r)) if r > .3 else a)
        old = self.params["mask"]
        self.scene.clear_area()
        self._set_mask(old.painted(a) if old is not None else SL.Mask(a))

    def invert_mask(self):
        if self.params["mask"] is not None:
            self._set_mask(self.params["mask"].inverted())

    def toggle_mask(self):
        self._show_mask = not self._show_mask
        self._sync_local()

    def finish_local(self):
        """Makes the local adjustments part of the picture and goes back to the whole picture."""
        if self.params["mask"] is None:
            return
        if self.brush.mode in ("paint", "erase"):
            self.brush.set_mode("")
        if E.is_default(self.params):
            self.discard_local()
        else:
            self.bake()

    def discard_local(self):
        if self.params["mask"] is not None:
            self._step("mask", True)
            self._set_params(E.DEFAULTS)
            if self.brush.mode in ("paint", "erase"):
                self.brush.set_mode("")

    def _set_source(self, p):
        self._heal_src = p
        self.status.emit(tr("Copies from here. Turn the brush off and on to let the program choose again."))

    def _heal(self, pts):
        r = self.brush.radius
        xs, ys = [p.x() for p in pts], [p.y() for p in pts]
        x, y = int(min(xs) - r) - 2, int(min(ys) - r) - 2
        iw, ih = self.image_size()
        if max(xs) + r < 0 or max(ys) + r < 0 or x > iw or y > ih:
            return
        s = raster(pts, r, 0, int(max(xs) + r) + 3 - x, int(max(ys) + r) + 3 - y, 1.0, (x, y))
        off = None
        if self._heal_src is not None:
            d = self._heal_src - pts[0]
            off = (int(round(d.x())), int(round(d.y())))
        res = {}

        def fn(im):
            a = np.asarray(im.convert("RGBA"))
            rgb, res["ok"] = SL.heal_picture(np.ascontiguousarray(a[..., :3]), s, (x, y), r, off)
            from PIL import Image
            return Image.fromarray(np.dstack([rgb, a[..., 3]]), "RGBA")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.apply_op(fn, tr("Healed"))
        finally:
            QApplication.restoreOverrideCursor()
        if not res.get("ok"):
            self.status.emit(tr("Found nothing suitable nearby to copy. Use a smaller brush, or Alt+click to choose where to copy from."))
