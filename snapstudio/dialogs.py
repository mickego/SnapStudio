"""Dialogs: settings, resize, canvas size, adjust, border/shadow/round, export options, OCR."""
import io

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QKeySequenceEdit,
                               QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSlider, QSpinBox, QTabWidget,
                               QVBoxLayout, QWidget, QApplication, QRadioButton)

from . import imaging, ocr
from .config import HOTKEY_LABELS
from .theme import current


def buttons(dlg, ok="OK"):
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    bb.button(QDialogButtonBox.Ok).setText(ok)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    return bb


class ColorButton(QPushButton):
    changed = Signal(QColor)

    def __init__(self, color="#000000", alpha=False, parent=None):
        super().__init__(parent)
        self.alpha = alpha
        self.color = QColor(color)
        self.setFixedWidth(60)
        self.clicked.connect(self._pick)
        self._paint()

    def _paint(self):
        self.setStyleSheet(f"QPushButton{{background:{self.color.name()}; border:2px solid {current()['border']}; "
                           f"border-radius:8px; min-height:18px; padding:0;}} "
                           f"QPushButton:hover{{border-color:{current()['accent']};}}")

    def set_color(self, c):
        self.color = QColor(c)
        self._paint()

    def _pick(self):
        opts = QColorDialog.ShowAlphaChannel if self.alpha else QColorDialog.ColorDialogOption(0)
        c = QColorDialog.getColor(self.color, self, "Pick color", opts)
        if c.isValid():
            self.set_color(c)
            self.changed.emit(c)


# =============================================================================== settings
class SettingsDialog(QDialog):
    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("Settings")
        self.setMinimumWidth(560)
        tabs = QTabWidget()
        self.tabs = tabs
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(buttons(self, "Save"))

        # --- general
        g = QWidget(); f = QFormLayout(g)
        self.save_dir = QLineEdit(cfg.get("save_dir"))
        b = QPushButton("Browse..."); b.clicked.connect(self._browse)
        row = QHBoxLayout(); row.addWidget(self.save_dir); row.addWidget(b)
        f.addRow("Save folder:", row)
        self.filename = QLineEdit(cfg.get("filename"))
        self.filename.setToolTip("Tokens: {date} {time} {n} {counter} {title} {app} {YYYY} {MM} {DD} {hh} {mm} {ss}")
        f.addRow("File name:", self.filename)
        f.addRow(QLabel("Tokens: {date} {time} {counter} {title} {app} {YYYY} {MM} {DD} {hh} {mm} {ss}"))
        self.subfolder = QLineEdit(cfg.get("save_subfolder"))
        self.subfolder.setPlaceholderText("{YYYY}-{MM}   or   {app}")
        f.addRow("Subfolder (optional):", self.subfolder)
        self.format = QComboBox()
        for lbl, ext, _ in imaging.FORMATS:
            self.format.addItem(lbl, ext)
        self.format.setCurrentIndex(max(0, self.format.findData(cfg.get("format"))))
        f.addRow("Default format:", self.format)
        self.jq = QSpinBox(); self.jq.setRange(10, 100); self.jq.setValue(cfg.get("jpeg_quality"))
        f.addRow("JPEG / WebP quality:", self.jq)
        self.delay = QSpinBox(); self.delay.setRange(0, 30); self.delay.setSuffix(" s"); self.delay.setValue(cfg.get("delay"))
        f.addRow("Capture delay:", self.delay)
        self.a_editor = QCheckBox("Open in editor"); self.a_editor.setChecked(cfg.get("after_capture.editor"))
        self.a_clip = QCheckBox("Copy to clipboard"); self.a_clip.setChecked(cfg.get("after_capture.clipboard"))
        self.a_save = QCheckBox("Save automatically to the save folder"); self.a_save.setChecked(cfg.get("after_capture.autosave"))
        self.a_note = QCheckBox("Show a notification"); self.a_note.setChecked(cfg.get("after_capture.notify"))
        box = QGroupBox("After capture"); bl = QVBoxLayout(box)
        for w in (self.a_editor, self.a_clip, self.a_save, self.a_note):
            bl.addWidget(w)
        f.addRow(box)
        self.adjust = QCheckBox("Adjust the selection before capturing (Enter to confirm)"); self.adjust.setChecked(cfg.get("adjust_selection"))
        self.cursor_cap = QCheckBox("Include the mouse pointer in screenshots"); self.cursor_cap.setChecked(cfg.get("capture_cursor"))
        self.snap = QCheckBox("Straighten drawn shapes when I hold still (line, rectangle, oval)"); self.snap.setChecked(cfg.get("snap_shapes"))
        self.magn = QCheckBox("Show magnifier while selecting"); self.magn.setChecked(cfg.get("magnifier"))
        self.sticky = QCheckBox("Keep the drawing tool selected after drawing"); self.sticky.setChecked(cfg.get("sticky_tools"))
        self.tray = QCheckBox("Keep running in the tray when the window is closed"); self.tray.setChecked(cfg.get("minimize_to_tray"))
        self.start_min = QCheckBox("Start minimized to the tray"); self.start_min.setChecked(cfg.get("start_minimized"))
        self.autostart = QCheckBox("Start with Windows"); self.autostart.setChecked(cfg.get("autostart"))
        for w in (self.adjust, self.cursor_cap, self.snap, self.magn, self.sticky, self.tray, self.start_min, self.autostart):
            f.addRow(w)
        self.theme = QComboBox(); self.theme.addItems(["dark", "light", "auto"]); self.theme.setCurrentText(cfg.get("theme"))
        f.addRow("Theme:", self.theme)
        from .theme import ACCENTS
        self.accent = QComboBox(); self.accent.addItems(list(ACCENTS)); self.accent.setCurrentText(cfg.get("accent"))
        f.addRow("Accent colour:", self.accent)
        from . import i18n
        self.lang = QComboBox()
        for code, name in i18n.available():
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(i18n.language())))
        f.addRow("Language:", self.lang)
        tabs.addTab(g, "General")

        # --- hotkeys
        h = QWidget(); hf = QFormLayout(h)
        self.keys = {}
        for k, lbl in HOTKEY_LABELS.items():
            ke = QKeySequenceEdit(QKeySequence(cfg.get(f"hotkeys.{k}") or ""))
            ke.setMaximumSequenceLength(1)
            clear = QPushButton("Clear"); clear.clicked.connect(ke.clear)
            r = QHBoxLayout(); r.addWidget(ke); r.addWidget(clear)
            hf.addRow(lbl + ":", r)
            self.keys[k] = ke
        hf.addRow(QLabel("Tip: if Print Screen does not work, turn off\nSettings > Accessibility > Keyboard > 'Use the Print screen button to open screen capture'."))
        tabs.addTab(h, "Hotkeys")

        # --- OCR
        o = QWidget(); of = QFormLayout(o)
        self.o_engine = QComboBox()
        for eid, lbl in ocr.engines():
            self.o_engine.addItem(lbl, eid)
        self.o_engine.setCurrentIndex(max(0, self.o_engine.findData(cfg.get("ocr.engine"))))
        of.addRow("Engine:", self.o_engine)
        self.o_lang = QComboBox(); self.o_lang.setEditable(True)
        self.o_lang.addItem("Automatic", "")
        for code, name in ocr.languages("auto", cfg.get("ocr.tesseract_path")):
            self.o_lang.addItem(f"{name} ({code})", code)
        cur = cfg.get("ocr.lang")
        i = self.o_lang.findData(cur)
        if i >= 0:
            self.o_lang.setCurrentIndex(i)
        elif cur:
            self.o_lang.setEditText(cur)
        of.addRow("Language:", self.o_lang)
        self.o_tess = QLineEdit(cfg.get("ocr.tesseract_path"))
        of.addRow("Tesseract path (optional):", self.o_tess)
        self.o_copy = QCheckBox("Copy recognised text to the clipboard"); self.o_copy.setChecked(cfg.get("ocr.copy_result"))
        self.o_dlg = QCheckBox("Show the result window after 'region -> text'"); self.o_dlg.setChecked(cfg.get("ocr.show_dialog"))
        self.o_up = QCheckBox("Enlarge small images 2x before recognising"); self.o_up.setChecked(cfg.get("ocr.upscale"))
        for w in (self.o_copy, self.o_dlg, self.o_up):
            of.addRow(w)
        tabs.addTab(o, "OCR")
        from .dialogs_extra import build_extra_tabs
        self.binder = build_extra_tabs(tabs, cfg)
        from .ai_settings import AiSettingsTab
        self.ai_tab = AiSettingsTab(cfg)
        tabs.addTab(self.ai_tab, "Gemini AI")

    def show_tab(self, name: str):
        if name == "ai":
            self.tabs.setCurrentWidget(self.ai_tab)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Save folder", self.save_dir.text())
        if d:
            self.save_dir.setText(d)

    def apply(self):
        c = self.cfg
        c.set("save_dir", self.save_dir.text() or c.get("save_dir"))
        c.set("filename", self.filename.text() or "Screenshot_{date}_{time}")
        c.set("save_subfolder", self.subfolder.text().strip())
        c.set("capture_cursor", self.cursor_cap.isChecked())
        c.set("snap_shapes", self.snap.isChecked())
        c.set("format", self.format.currentData())
        c.set("jpeg_quality", self.jq.value()); c.set("webp_quality", self.jq.value())
        c.set("delay", self.delay.value())
        c.set("after_capture.editor", self.a_editor.isChecked())
        c.set("after_capture.clipboard", self.a_clip.isChecked())
        c.set("after_capture.autosave", self.a_save.isChecked())
        c.set("after_capture.notify", self.a_note.isChecked())
        c.set("adjust_selection", self.adjust.isChecked()); c.set("magnifier", self.magn.isChecked())
        c.set("sticky_tools", self.sticky.isChecked()); c.set("minimize_to_tray", self.tray.isChecked())
        c.set("start_minimized", self.start_min.isChecked()); c.set("autostart", self.autostart.isChecked())
        c.set("theme", self.theme.currentText())
        c.set("accent", self.accent.currentText())
        c.set("language", self.lang.currentData())
        self.ai_tab.apply()
        for k, ke in self.keys.items():
            c.set(f"hotkeys.{k}", ke.keySequence().toString())
        c.set("ocr.engine", self.o_engine.currentData())
        txt = self.o_lang.currentText()
        d = self.o_lang.currentData()
        c.set("ocr.lang", d if (d is not None and self.o_lang.findText(txt) >= 0) else ("" if txt == "Automatic" else txt))
        c.set("ocr.tesseract_path", self.o_tess.text())
        c.set("ocr.copy_result", self.o_copy.isChecked()); c.set("ocr.show_dialog", self.o_dlg.isChecked())
        c.set("ocr.upscale", self.o_up.isChecked())
        self.binder.apply()
        c.save()


# =============================================================================== image dialogs
class ResizeDialog(QDialog):
    def __init__(self, w, h, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Resize image")
        self.ow, self.oh = w, h
        f = QFormLayout(self)
        self.pct = QDoubleSpinBox(); self.pct.setRange(1, 1000); self.pct.setValue(100); self.pct.setSuffix(" %")
        self.w = QSpinBox(); self.w.setRange(1, 30000); self.w.setValue(w)
        self.h = QSpinBox(); self.h.setRange(1, 30000); self.h.setValue(h)
        self.keep = QCheckBox("Keep aspect ratio"); self.keep.setChecked(True)
        self.method = QComboBox(); self.method.addItems(["lanczos", "bicubic", "bilinear", "nearest"])
        f.addRow("Scale:", self.pct); f.addRow("Width:", self.w); f.addRow("Height:", self.h)
        f.addRow(self.keep); f.addRow("Resampling:", self.method)
        f.addRow(buttons(self))
        self._lock = False
        self.pct.valueChanged.connect(self._from_pct)
        self.w.valueChanged.connect(lambda v: self._from_dim("w"))
        self.h.valueChanged.connect(lambda v: self._from_dim("h"))

    def _from_pct(self, v):
        if self._lock:
            return
        self._lock = True
        self.w.setValue(max(1, round(self.ow * v / 100))); self.h.setValue(max(1, round(self.oh * v / 100)))
        self._lock = False

    def _from_dim(self, which):
        if self._lock:
            return
        self._lock = True
        if self.keep.isChecked():
            if which == "w":
                self.h.setValue(max(1, round(self.w.value() * self.oh / self.ow)))
            else:
                self.w.setValue(max(1, round(self.h.value() * self.ow / self.oh)))
        self.pct.setValue(self.w.value() * 100 / self.ow)
        self._lock = False


class CanvasDialog(QDialog):
    def __init__(self, w, h, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Canvas size")
        f = QFormLayout(self)
        self.w = QSpinBox(); self.w.setRange(1, 30000); self.w.setValue(w)
        self.h = QSpinBox(); self.h.setRange(1, 30000); self.h.setValue(h)
        self.color = ColorButton("#ffffff", alpha=True); self.color.color.setAlpha(255)
        self.transparent = QCheckBox("Transparent background")
        grid = QGridLayout(); self.anchor = []
        for i in range(9):
            rb = QRadioButton(); rb.setChecked(i == 4); grid.addWidget(rb, i // 3, i % 3); self.anchor.append(rb)
        f.addRow("Width:", self.w); f.addRow("Height:", self.h); f.addRow("Anchor:", grid)
        f.addRow("Fill:", self.color); f.addRow(self.transparent); f.addRow(buttons(self))

    def values(self):
        i = next(k for k, r in enumerate(self.anchor) if r.isChecked())
        col = (0, 0, 0, 0) if self.transparent.isChecked() else self.color.color.getRgb()
        return self.w.value(), self.h.value(), ((i % 3) / 2, (i // 3) / 2), col


class AdjustDialog(QDialog):
    """Live preview of brightness / contrast / saturation / sharpness / gamma."""

    def __init__(self, tab, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Adjust colors")
        self.tab = tab
        self.src = imaging.qimage_to_pil(tab.scene.base_image)
        small = self.src.copy(); small.thumbnail((420, 320))
        self.small = small
        lay = QVBoxLayout(self)
        self.preview = QLabel(); self.preview.setAlignment(Qt.AlignCenter); self.preview.setMinimumSize(430, 330)
        lay.addWidget(self.preview)
        self.sliders = {}
        form = QFormLayout()
        for name in ("Brightness", "Contrast", "Saturation", "Sharpness", "Gamma"):
            s = QSlider(Qt.Horizontal); s.setRange(0, 200); s.setValue(100)
            s.valueChanged.connect(self._update)
            form.addRow(name, s); self.sliders[name] = s
        lay.addLayout(form)
        r = QPushButton("Reset"); r.clicked.connect(lambda: [s.setValue(100) for s in self.sliders.values()])
        lay.addWidget(r)
        lay.addWidget(buttons(self, "Apply"))
        self._update()

    def params(self):
        v = {k: max(0.01, s.value() / 100.0) for k, s in self.sliders.items()}
        return dict(brightness=v["Brightness"], contrast=v["Contrast"], saturation=v["Saturation"],
                    sharpness=v["Sharpness"], gamma=v["Gamma"])

    def _update(self):
        im = imaging.adjust(self.small, **self.params())
        self.preview.setPixmap(QPixmap.fromImage(imaging.pil_to_qimage(im)))


class SimpleDialog(QDialog):
    """Generic small form: pass [(label, widget)]."""

    def __init__(self, title, rows, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        f = QFormLayout(self)
        for lbl, w in rows:
            f.addRow(lbl, w) if lbl else f.addRow(w)
        f.addRow(buttons(self))


class ExportDialog(QDialog):
    """Quality slider with live file-size estimate for JPEG / WebP."""

    def __init__(self, img: QImage, fmt: str, quality: int, parent=None):
        super().__init__(parent)
        self.img, self.fmt = img, fmt
        self.setWindowTitle(f"{fmt} options")
        f = QFormLayout(self)
        self.slider = QSlider(Qt.Horizontal); self.slider.setRange(10, 100); self.slider.setValue(quality)
        self.lbl = QLabel()
        f.addRow("Quality:", self.slider); f.addRow("Estimated size:", self.lbl); f.addRow(buttons(self, "Save"))
        self._t = QTimer(self); self._t.setSingleShot(True); self._t.timeout.connect(self._estimate)
        self.slider.valueChanged.connect(lambda: (self.lbl.setText("..."), self._t.start(250)))
        self._pil = imaging.qimage_to_pil(img)
        self._estimate()

    def _estimate(self):
        n = len(imaging.encode(self._pil, self.fmt, self.slider.value()))
        self.lbl.setText(f"{n / 1024:.0f} KB  (quality {self.slider.value()})")

    def quality(self):
        return self.slider.value()


# =============================================================================== OCR
class OcrDialog(QDialog):
    def __init__(self, img: QImage, cfg, parent=None, auto_copy=False):
        super().__init__(parent)
        self.img, self.cfg, self.auto_copy = img, cfg, auto_copy
        self.worker = None
        self.setWindowTitle("Text recognition (OCR)")
        self.resize(760, 720)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.engine = QComboBox()
        for eid, lbl in ocr.engines():
            self.engine.addItem(lbl, eid)
        self.engine.setCurrentIndex(max(0, self.engine.findData(cfg.get("ocr.engine"))))
        self.lang = QComboBox(); self.lang.setEditable(True)
        self.up = QCheckBox("Enlarge 2x"); self.up.setChecked(cfg.get("ocr.upscale"))
        top.addWidget(QLabel("Engine:")); top.addWidget(self.engine)
        top.addWidget(QLabel("Language:")); top.addWidget(self.lang, 1); top.addWidget(self.up)
        run = QPushButton("Recognise"); run.clicked.connect(self.run_ocr); top.addWidget(run)
        lay.addLayout(top)
        prev = QLabel(); prev.setAlignment(Qt.AlignCenter); prev.setStyleSheet("background:#101216; border-radius:10px;")
        pm = QPixmap.fromImage(img)
        prev.setPixmap(pm.scaled(680, 130, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        lay.addWidget(prev)
        self.text = QPlainTextEdit(); self.text.setStyleSheet("font-family:Consolas; font-size:11pt;")
        lay.addWidget(self.text, 1)
        self.status = QLabel("")
        lay.addWidget(self.status)
        row = QHBoxLayout()
        for lbl, fn in (("Copy", self.copy), ("Join lines", self.join), ("Save as .txt...", self.save),
                        ("Copy as table", self.copy_table), ("Copy as list", self.copy_list), ("Save CSV...", self.save_csv)):
            b = QPushButton(lbl); b.clicked.connect(fn); row.addWidget(b)
        row.addStretch(1)
        self.result = None
        tr = QHBoxLayout()
        from . import translate as _tr
        self.tlang = QComboBox()
        for code, name in _tr.LANGS:
            self.tlang.addItem(name, code)
        self.tlang.setCurrentIndex(max(0, self.tlang.findData(cfg.get("translate.target"))))
        tb = QPushButton("Translate"); tb.clicked.connect(self.do_translate)
        tc = QPushButton("Copy translation"); tc.clicked.connect(lambda: QApplication.clipboard().setText(self.trans.toPlainText()))
        tr.addWidget(QLabel("Translate to:")); tr.addWidget(self.tlang); tr.addWidget(tb); tr.addWidget(tc); tr.addStretch(1)
        lay.addLayout(tr)
        self.trans = QPlainTextEdit(); self.trans.setMaximumHeight(120); self.trans.setPlaceholderText("Translation appears here")
        lay.addWidget(self.trans)
        close = QPushButton("Close"); close.clicked.connect(self.accept); row.addWidget(close)
        lay.addLayout(row)
        self.engine.currentIndexChanged.connect(self._fill_langs)
        self._fill_langs()
        QTimer.singleShot(50, self.run_ocr)

    def _fill_langs(self):
        self.lang.clear()
        self.lang.addItem("Automatic", "")
        for code, name in ocr.languages(self.engine.currentData(), self.cfg.get("ocr.tesseract_path")):
            self.lang.addItem(f"{name} ({code})", code)
        want = self.cfg.get("ocr.lang")
        i = self.lang.findData(want)
        self.lang.setCurrentIndex(max(0, i))

    def _lang_code(self):
        d = self.lang.currentData()
        txt = self.lang.currentText()
        return d if d is not None and self.lang.findText(txt) >= 0 else ("" if txt == "Automatic" else txt)

    def run_ocr(self):
        if self.worker and self.worker.isRunning():
            return
        self.status.setText("Recognising...")
        self.worker = ocr.OcrWorker(self.img, self.engine.currentData(), self._lang_code(),
                                    self.cfg.get("ocr.tesseract_path"), self.up.isChecked(), self)
        self.worker.done.connect(self._done)
        self.worker.error.connect(lambda m: (self.status.setText("Failed"), self.text.setPlainText(m)))
        self.worker.start()

    def copy_table(self):
        if not self.result or not self.result.words:
            self.status.setText("No table data (run recognition first).")
            return
        QApplication.clipboard().setMimeData(ocr.clipboard_mime("table", self.result))
        self.status.setText("Table copied - paste into Excel, Word or PowerPoint as a real table.")

    def copy_list(self):
        if self.result:
            QApplication.clipboard().setMimeData(ocr.clipboard_mime("list", self.result))
            self.status.setText("List copied - paste into Word / PowerPoint as bullets.")

    def save_csv(self):
        if not self.result or not self.result.words:
            return
        p, _ = QFileDialog.getSaveFileName(self, "Save CSV", "table.csv", "CSV (*.csv)")
        if p:
            with open(p, "w", encoding="utf-8-sig", newline="") as f:
                f.write(ocr.table_to_csv(ocr.words_to_table(self.result.words)))

    def do_translate(self):
        from . import translate as _tr
        lines = [l for l in self.text.toPlainText().splitlines()]
        self.status.setText("Translating...")
        self._tw = _tr.TranslateWorker(lines, self.tlang.currentData(), "auto", self.cfg.get("translate.provider"),
                                       self.cfg.get("translate.url"), self.cfg.get("translate.key"), self)
        self._tw.done.connect(lambda out: (self.trans.setPlainText("\n".join(out)), self.status.setText("Translated.")))
        self._tw.error.connect(lambda m: self.status.setText(m))
        self._tw.start()

    def _done(self, res):
        self.result = res
        self.text.setPlainText(res.text)
        n = len(res.text.split())
        self.status.setText(f"{res.engine} ({res.lang}) - {n} words" if n else
                            f"{res.engine} ({res.lang}) - no text found. Try another language or 'Enlarge 2x'.")
        if self.auto_copy and res.text:
            QApplication.clipboard().setText(res.text)
            self.status.setText(self.status.text() + "  - copied to clipboard")

    def copy(self):
        t = self.text.textCursor().selectedText() or self.text.toPlainText()
        QApplication.clipboard().setText(t.replace(" ", "\n"))
        self.status.setText("Copied.")

    def join(self):
        t = " ".join(l.strip() for l in self.text.toPlainText().splitlines() if l.strip())
        self.text.setPlainText(t)

    def save(self):
        p, _ = QFileDialog.getSaveFileName(self, "Save text", "ocr.txt", "Text (*.txt)")
        if p:
            with open(p, "w", encoding="utf-8") as f:
                f.write(self.text.toPlainText())

    def done(self, r):
        if self.worker and self.worker.isRunning():
            self.worker.wait(3000)
        super().done(r)
