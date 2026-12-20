"""Dialogs for the extra features: settings tabs, saved regions, series, mask, merge, text-to-image."""
from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QKeySequence, QPainter, QPainterPath
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFontComboBox,
                               QFormLayout, QGroupBox, QHBoxLayout, QKeySequenceEdit, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QSpinBox, QTabWidget,
                               QVBoxLayout, QWidget, QApplication)

from . import effects, mask, translate
from .dialogs import ColorButton, buttons


class Binder:
    """Creates form widgets bound to config keys; apply() writes them back."""

    def __init__(self, cfg):
        self.cfg, self.items = cfg, []

    def _add(self, key, w, get, setv):
        setv(self.cfg.get(key))
        self.items.append((key, get))
        return w

    def check(self, key, text):
        w = QCheckBox(text)
        return self._add(key, w, w.isChecked, lambda v: w.setChecked(bool(v)))

    def spin(self, key, lo, hi, suffix="", prefix=""):
        w = QSpinBox(); w.setRange(lo, hi); w.setSuffix(suffix); w.setPrefix(prefix)
        return self._add(key, w, w.value, lambda v: w.setValue(int(v or 0)))

    def dspin(self, key, lo, hi, step=0.5):
        w = QDoubleSpinBox(); w.setRange(lo, hi); w.setSingleStep(step)
        return self._add(key, w, w.value, lambda v: w.setValue(float(v or 0)))

    def line(self, key, placeholder="", password=False):
        w = QLineEdit(); w.setPlaceholderText(placeholder)
        if password:
            w.setEchoMode(QLineEdit.Password)
        return self._add(key, w, w.text, lambda v: w.setText(v or ""))

    def combo(self, key, options):
        w = QComboBox()
        for val, lbl in options:
            w.addItem(lbl, val)

        def setv(v):
            i = w.findData(v)
            w.setCurrentIndex(max(0, i))
        return self._add(key, w, w.currentData, setv)

    def color(self, key):
        w = ColorButton("#000000")
        return self._add(key, w, lambda: w.color.name(), lambda v: w.set_color(v or "#000000"))

    def apply(self):
        for key, get in self.items:
            self.cfg.set(key, get())


def build_extra_tabs(tabs: QTabWidget, cfg) -> Binder:
    b = Binder(cfg)
    # ---- history & quick mode
    w = QWidget(); f = QFormLayout(w)
    f.addRow(b.check("history.keep", "Keep a history of captures in the sidebar"))
    f.addRow("Max items:", b.spin("history.max", 10, 5000))
    f.addRow(b.check("history.index_text", "Read text in new captures (OCR) so they can be searched"))
    box = QGroupBox("Quick mode (no editor)"); bl = QVBoxLayout(box)
    for key, t in (("quick.clipboard", "Copy to clipboard"), ("quick.save", "Save to the save folder"),
                   ("quick.toast", "Show a popup with a thumbnail")):
        bl.addWidget(b.check(key, t))
    f.addRow(box)
    sz = QHBoxLayout()
    sz.addWidget(b.spin("fixed_size.0", 16, 20000, " px", "W "))
    sz.addWidget(b.spin("fixed_size.1", 16, 20000, " px", "H "))
    f.addRow("Fixed-size area:", sz)
    tabs.addTab(w, "History")

    # ---- recording & series
    w = QWidget(); f = QFormLayout(w)
    f.addRow("Recording format:", b.combo("record.format", [("gif", "Animated GIF"), ("mp4", "MP4 video")]))
    f.addRow("Frames per second:", b.spin("record.fps", 1, 30))
    f.addRow("Max length (GIF):", b.spin("record.max_seconds", 3, 3600, " s"))
    f.addRow("Quick clip length (hotkey):", b.spin("record.clip_seconds", 1, 600, " s"))
    f.addRow(b.check("record.show_frame", "Show a frame around the chosen area while recording and during an automatic series"))
    f.addRow(b.check("record.frame_adjust", "Let me move and resize the frame while recording (edges = move, corners = larger / smaller)"))
    f.addRow("Max length (MP4, 0 = no limit):", b.spin("record.max_seconds_mp4", 0, 86400, " s"))
    f.addRow("GIF max width:", b.spin("record.gif_width", 200, 3000, " px"))
    from . import recaudio
    dev = recaudio.list_devices()
    f.addRow(QLabel("<b>Sound (MP4 only)</b>"))
    f.addRow(b.check("record.audio_sys", "Record system sound (what you hear)"))
    f.addRow("  Speaker / output:", b.combo("record.sys_device", [("", "Default"), ("*all*", "All outputs (use this if you get no sound)")]
                                     + [(n, n) for n in dev["speakers"]]))
    f.addRow(b.check("record.audio_mic", "Record microphone"))
    f.addRow("  Microphone:", b.combo("record.mic_device", [("", "Default")] + [(n, n) for n in dev["mics"]]))
    if not recaudio.available():
        f.addRow(QLabel("Sound needs the optional package 'soundcard':  pip install soundcard"))
    else:
        bt = QPushButton("Test sound (3 s) - play something now")
        bt.setToolTip("Listens to every output and microphone for 3 seconds and shows which one picked up sound")

        def run_test():
            from PySide6.QtCore import QEventLoop, QTimer
            from PySide6.QtWidgets import QApplication, QMessageBox
            bt.setEnabled(False); bt.setText("Listening...")
            QApplication.processEvents()

            def wait(s):
                lp = QEventLoop(); QTimer.singleShot(int(s * 1000), lp.quit); lp.exec()
            try:
                res = recaudio.test_devices(3.0, wait)
            finally:
                bt.setEnabled(True); bt.setText("Test sound (3 s) - play something now")
            lines = []
            for lab, pk, err in res:
                state = "ERROR: " + err if err else ("SOUND  (level %.0f%%)" % (pk * 100) if pk > 1e-3 else "silent")
                lines.append(f"{lab}\n      {state}")
            QMessageBox.information(w, "Test sound", "\n".join(lines) or "No sound devices found.")
        bt.clicked.connect(run_test)
        f.addRow(bt)
    f.addRow(QLabel("<b>Show in the recording</b>"))
    f.addRow(b.check("record.cursor", "Mouse pointer"))
    f.addRow(b.check("record.clicks", "Mouse clicks (yellow = left, blue = right)"))
    f.addRow(b.check("record.autozoom_log", "Save pointer movements and clicks for Auto-zoom in the video editor"))
    f.addRow(b.check("record.keys", "Keyboard shortcuts and special keys (Ctrl+C, Enter, F5 ...)"))
    f.addRow(b.check("record.keys_all", "Everything I type (careful - passwords would be visible!)"))
    tabs.addTab(w, "Recording")

    # ---- effects
    w = QWidget(); f = QFormLayout(w)
    f.addRow(b.check("effects.enabled", "Apply these effects automatically to every capture"))
    f.addRow(b.check("effects.wm_on", "Watermark"))
    f.addRow("  Text:", b.line("effects.wm_text", "e.g. (c) Micke"))
    img = QHBoxLayout(); le = b.line("effects.wm_image", "optional logo (png)")
    br = QPushButton("..."); br.clicked.connect(lambda: le.setText(QFileDialog.getOpenFileName(w, "Logo", "", "Images (*.png *.jpg *.webp)")[0] or le.text()))
    img.addWidget(le); img.addWidget(br)
    f.addRow("  Logo image:", img)
    f.addRow("  Position:", b.combo("effects.wm_pos", effects.POSITIONS))
    f.addRow("  Opacity:", b.spin("effects.wm_opacity", 5, 100, " %"))
    f.addRow("  Size:", b.spin("effects.wm_size", 1, 30, " % of width"))
    f.addRow("  Text color:", b.color("effects.wm_color"))
    f.addRow(b.check("effects.border_on", "Border"))
    row = QHBoxLayout(); row.addWidget(b.spin("effects.border_width", 1, 100, " px")); row.addWidget(b.color("effects.border_color"))
    f.addRow("  Width / color:", row)
    f.addRow(b.check("effects.round_on", "Rounded corners"))
    f.addRow("  Radius:", b.spin("effects.round_radius", 1, 300, " px"))
    f.addRow(b.check("effects.shadow_on", "Drop shadow"))
    row = QHBoxLayout(); row.addWidget(b.spin("effects.shadow_offset", 0, 60, " px", "Offset ")); row.addWidget(b.spin("effects.shadow_blur", 1, 60, " px", "Blur "))
    f.addRow("  Shadow:", row)
    tabs.addTab(w, "Effects")

    # ---- mask
    w = QWidget(); f = QFormLayout(w)
    f.addRow(b.check("mask.auto", "Automatically mask sensitive text in every new capture"))
    f.addRow("Mask style:", b.combo("mask.mode", [("pixelate", "Pixelate"), ("blur", "Blur"), ("redact", "Black box")]))
    f.addRow(QLabel("Kinds to find are chosen in Image > Auto-mask... (and used here for auto-mask):"))
    kinds_box = QGroupBox(); kl = QVBoxLayout(kinds_box)
    cfg_kinds = cfg.get("mask.kinds") or []
    checks = {}
    for k, lbl in mask.KINDS.items():
        cb = QCheckBox(lbl); cb.setChecked(k in cfg_kinds); kl.addWidget(cb); checks[k] = cb
    f.addRow(kinds_box)
    custom = QPlainTextEdit(); custom.setPlaceholderText("Own words to hide, one per line. Prefix with re: for a regular expression.")
    custom.setPlainText(cfg.get("mask.custom") or ""); custom.setMaximumHeight(90)
    f.addRow("Own words:", custom)
    b.items.append(("mask.kinds", lambda: [k for k, cb in checks.items() if cb.isChecked()]))
    b.items.append(("mask.custom", custom.toPlainText))
    tabs.addTab(w, "Mask")

    # ---- translate & share
    w = QWidget(); f = QFormLayout(w)
    f.addRow("Translation service:", b.combo("translate.provider", [("mymemory", "MyMemory (free, online)"),
                                                                     ("libre", "LibreTranslate server")]))
    f.addRow("Translate to:", b.combo("translate.target", translate.LANGS))
    f.addRow("LibreTranslate URL:", b.line("translate.url", "https://your-server:5000"))
    f.addRow("LibreTranslate key:", b.line("translate.key", "", True))
    f.addRow(QLabel("Note: translation sends the recognised text to the chosen service."))
    tabs.addTab(w, "Translate")

    w = QWidget(); f = QFormLayout(w)
    f.addRow(QLabel("<b>HTTP upload</b> (your own server / image host)"))
    f.addRow("Upload URL:", b.line("share.upload_url", "https://example.com/upload"))
    f.addRow("File field name:", b.line("share.upload_field"))
    f.addRow("Extra headers (JSON):", b.line("share.upload_headers", '{"Authorization": "Bearer ..."}'))
    f.addRow("Link in response (JSON path):", b.line("share.response_key", "e.g. data.url  (empty = whole response)"))
    tabs.addTab(w, "Share")
    return b


# =============================================================================== saved regions
class RegionsDialog(QDialog):
    pick_requested = Signal(object)      # callback(rect)

    def __init__(self, cfg, pick_fn, parent=None):
        super().__init__(parent)
        self.cfg, self.pick_fn = cfg, pick_fn
        self.regions = [dict(r) for r in cfg.get("regions", [])]
        self.setWindowTitle("Saved regions")
        self.setMinimumSize(620, 380)
        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        self.list = QListWidget(); left.addWidget(self.list)
        row = QHBoxLayout()
        for t, fn in (("Add from screen...", self.add_from_screen), ("Add numbers", self.add_blank), ("Remove", self.remove)):
            b = QPushButton(t); b.clicked.connect(fn); row.addWidget(b)
        left.addLayout(row)
        lay.addLayout(left, 1)
        form = QFormLayout()
        self.name = QLineEdit()
        self.x, self.y, self.w, self.h = (QSpinBox() for _ in range(4))
        for sp in (self.x, self.y):
            sp.setRange(-30000, 30000)
        for sp in (self.w, self.h):
            sp.setRange(1, 30000)
        self.key = QKeySequenceEdit(); self.key.setMaximumSequenceLength(1)
        self.quick = QCheckBox("Quick mode (clipboard + file, no editor)")
        form.addRow("Name:", self.name)
        form.addRow("X / Y:", self._row(self.x, self.y))
        form.addRow("Width / Height:", self._row(self.w, self.h))
        form.addRow("Hotkey:", self.key)
        form.addRow(self.quick)
        form.addRow(QLabel("Coordinates are screen pixels. The same area and size is\ncaptured every time you press the hotkey."))
        lay.addLayout(form, 1)
        bb = buttons(self, "Save")
        form.addRow(bb)
        self.list.currentRowChanged.connect(self._select)
        for wdg in (self.name,):
            wdg.textChanged.connect(self._store)
        for sp in (self.x, self.y, self.w, self.h):
            sp.valueChanged.connect(self._store)
        self.key.keySequenceChanged.connect(self._store)
        self.quick.toggled.connect(self._store)
        self._fill()

    @staticmethod
    def _row(a, b):
        w = QWidget(); l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.addWidget(a); l.addWidget(b)
        return w

    def _fill(self, sel=0):
        self.list.blockSignals(True)
        self.list.clear()
        for r in self.regions:
            self.list.addItem(f'{r["name"]}  ({r["w"]}x{r["h"]})')
        self.list.blockSignals(False)
        if self.regions:
            self.list.setCurrentRow(min(sel, len(self.regions) - 1))
            self._select(self.list.currentRow())

    def _select(self, i):
        if not 0 <= i < len(self.regions):
            return
        r = self.regions[i]
        for wdg, v in ((self.name, r["name"]),):
            wdg.blockSignals(True); wdg.setText(v); wdg.blockSignals(False)
        for sp, k in ((self.x, "x"), (self.y, "y"), (self.w, "w"), (self.h, "h")):
            sp.blockSignals(True); sp.setValue(r[k]); sp.blockSignals(False)
        self.key.blockSignals(True); self.key.setKeySequence(QKeySequence(r.get("hotkey", ""))); self.key.blockSignals(False)
        self.quick.blockSignals(True); self.quick.setChecked(r.get("quick", True)); self.quick.blockSignals(False)

    def _store(self, *_):
        i = self.list.currentRow()
        if not 0 <= i < len(self.regions):
            return
        r = self.regions[i]
        r.update(name=self.name.text() or "Region", x=self.x.value(), y=self.y.value(), w=self.w.value(),
                 h=self.h.value(), hotkey=self.key.keySequence().toString(), quick=self.quick.isChecked())
        self.list.item(i).setText(f'{r["name"]}  ({r["w"]}x{r["h"]})')

    def add_blank(self):
        self.regions.append({"name": f"Region {len(self.regions) + 1}", "x": 0, "y": 0, "w": 800, "h": 600,
                             "hotkey": "", "quick": True})
        self._fill(len(self.regions) - 1)

    def add_from_screen(self):
        def got(rect: QRect):
            self.regions.append({"name": f"Region {len(self.regions) + 1}", "x": rect.x(), "y": rect.y(),
                                 "w": rect.width(), "h": rect.height(), "hotkey": "", "quick": True})
            self._fill(len(self.regions) - 1)
            self.show()
        self.hide()
        self.pick_fn(got)

    def remove(self):
        i = self.list.currentRow()
        if 0 <= i < len(self.regions):
            del self.regions[i]
            self._fill(max(0, i - 1))

    def apply(self):
        self.cfg.set("regions", self.regions)
        self.cfg.save()


# =============================================================================== series
class SeriesDialog(QDialog):
    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("Automatic capture series")
        f = QFormLayout(self)
        self.b = Binder(cfg)
        opts = [("last", "Last captured region"), ("pick", "Pick a region on screen"), ("full", "Full screen (all monitors)")]
        for r in cfg.get("regions", []):
            opts.append(("saved:" + r["name"], "Saved: " + r["name"]))
        f.addRow("Area:", self.b.combo("series.source", opts))
        f.addRow("Capture:", self.b.combo("series.mode", [("images", "Pictures"), ("clips", "Video clips (MP4)")]))
        f.addRow("Clip length (video clips):", self.b.dspin("series.clip_seconds", 1, 600, 1))
        f.addRow("Interval (video clips: time between the clip starts):", self.b.dspin("series.interval", 0.2, 86400, 0.5))
        f.addRow(self.b.check("series.on_change", "Only save when the picture changes"))
        f.addRow("Sensitivity (lower = more sensitive):", self.b.dspin("series.threshold", 0.1, 50, 0.5))
        f.addRow("Stop after (0 = never):", self.b.spin("series.max", 0, 100000, " images"))
        row = QHBoxLayout(); self.folder = self.b.line("series.folder", "default: Save folder\\Series")
        br = QPushButton("..."); br.clicked.connect(lambda: self.folder.setText(QFileDialog.getExistingDirectory(self, "Folder") or self.folder.text()))
        row.addWidget(self.folder); row.addWidget(br)
        f.addRow("Folder:", row)
        f.addRow(buttons(self, "Start"))

    def apply(self):
        self.b.apply()
        self.cfg.save()


# =============================================================================== mask / merge / text-to-image
class MaskDialog(QDialog):
    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Auto-mask sensitive text")
        f = QVBoxLayout(self)
        f.addWidget(QLabel("Find and cover:"))
        self.checks = {}
        sel = cfg.get("mask.kinds") or list(mask.KINDS)
        for k, lbl in mask.KINDS.items():
            cb = QCheckBox(lbl); cb.setChecked(k in sel); f.addWidget(cb); self.checks[k] = cb
        self.custom = QPlainTextEdit(); self.custom.setPlaceholderText("Own words (one per line, re:pattern for regex)")
        self.custom.setPlainText(cfg.get("mask.custom") or ""); self.custom.setMaximumHeight(80)
        f.addWidget(self.custom)
        row = QHBoxLayout(); row.addWidget(QLabel("Style:"))
        self.style = QComboBox()
        for v, t in (("pixelate", "Pixelate"), ("blur", "Blur"), ("redact", "Black box")):
            self.style.addItem(t, v)
        self.style.setCurrentIndex(max(0, self.style.findData(cfg.get("mask.mode"))))
        row.addWidget(self.style); f.addLayout(row)
        f.addWidget(buttons(self, "Find and mask"))

    def values(self):
        return ([k for k, c in self.checks.items() if c.isChecked()],
                [l for l in self.custom.toPlainText().splitlines() if l.strip()], self.style.currentData())


class MergeDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Merge images")
        f = QFormLayout(self)
        self.dir = QComboBox(); self.dir.addItem("Stack vertically", "v"); self.dir.addItem("Side by side", "h")
        self.gap = QSpinBox(); self.gap.setRange(0, 200); self.gap.setValue(8); self.gap.setSuffix(" px")
        self.bg = ColorButton("#ffffff")
        self.fit = QCheckBox("Scale to the same width / height"); self.fit.setChecked(True)
        f.addRow("Layout:", self.dir); f.addRow("Gap:", self.gap); f.addRow("Background:", self.bg); f.addRow(self.fit)
        f.addRow(buttons(self, "Merge"))


def merge_images(imgs, direction, gap, bg, fit) -> QImage:
    imgs = list(imgs)
    if fit:
        if direction == "v":
            w = max(i.width() for i in imgs)
            imgs = [i.scaledToWidth(w, Qt.SmoothTransformation) if i.width() != w else i for i in imgs]
        else:
            h = max(i.height() for i in imgs)
            imgs = [i.scaledToHeight(h, Qt.SmoothTransformation) if i.height() != h else i for i in imgs]
    if direction == "v":
        W, H = max(i.width() for i in imgs), sum(i.height() for i in imgs) + gap * (len(imgs) - 1)
    else:
        W, H = sum(i.width() for i in imgs) + gap * (len(imgs) - 1), max(i.height() for i in imgs)
    out = QImage(W, H, QImage.Format_ARGB32)
    out.fill(bg)
    p = QPainter(out)
    pos = 0
    for i in imgs:
        p.drawImage(0 if direction == "v" else pos, pos if direction == "v" else 0, i)
        pos += (i.height() if direction == "v" else i.width()) + gap
    p.end()
    return out


class TextToImageDialog(QDialog):
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Text to image")
        self.resize(560, 460)
        lay = QVBoxLayout(self)
        self.text = QPlainTextEdit(text)
        lay.addWidget(self.text, 1)
        f = QFormLayout()
        self.font = QFontComboBox(); self.font.setCurrentFont(QFont("Consolas"))
        self.size = QSpinBox(); self.size.setRange(8, 120); self.size.setValue(22)
        self.fg = ColorButton("#e6e6e6"); self.bg = ColorButton("#1e1e1e")
        self.pad = QSpinBox(); self.pad.setRange(0, 200); self.pad.setValue(28)
        self.round = QSpinBox(); self.round.setRange(0, 100); self.round.setValue(12)
        self.width = QSpinBox(); self.width.setRange(0, 5000); self.width.setValue(0); self.width.setSpecialValueText("auto")
        self.nums = QCheckBox("Line numbers")
        f.addRow("Font:", self.font); f.addRow("Size:", self.size); f.addRow("Text / background:", self._row(self.fg, self.bg))
        f.addRow("Padding:", self.pad); f.addRow("Rounded corners:", self.round); f.addRow("Fixed width:", self.width)
        f.addRow(self.nums)
        lay.addLayout(f)
        lay.addWidget(buttons(self, "Create image"))
        clip = QApplication.clipboard().text()
        if not text and clip:
            self.text.setPlainText(clip)

    @staticmethod
    def _row(a, b):
        w = QWidget(); l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.addWidget(a); l.addWidget(b)
        return w

    def render(self) -> QImage:
        lines = self.text.toPlainText().splitlines() or [""]
        f = QFont(self.font.currentFont()); f.setPixelSize(self.size.value())
        fm = QFontMetricsF(f)
        pad = self.pad.value()
        num_w = fm.horizontalAdvance(str(len(lines)) + "  ") if self.nums.isChecked() else 0
        tw = max(fm.horizontalAdvance(l.replace("\t", "    ")) for l in lines) + num_w
        W = self.width.value() or int(tw + pad * 2)
        lh = fm.lineSpacing()
        H = int(lh * len(lines) + pad * 2)
        img = QImage(W, H, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        path = QPainterPath()
        path.addRoundedRect(0, 0, W, H, self.round.value(), self.round.value())
        p.fillPath(path, self.bg.color)
        p.setFont(f)
        y = pad + fm.ascent()
        for i, l in enumerate(lines, 1):
            if self.nums.isChecked():
                p.setPen(QColor(self.fg.color.red(), self.fg.color.green(), self.fg.color.blue(), 110))
                p.drawText(int(pad), int(y), str(i))
            p.setPen(self.fg.color)
            p.drawText(int(pad + num_w), int(y), l.replace("\t", "    "))
            y += lh
        p.end()
        return img
