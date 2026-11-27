"""Main window: tabs, menus, toolbars, tray icon, hotkeys, file handling."""
import datetime
import os
import sys
import tempfile

from PIL import Image, ImageOps
from PySide6.QtCore import QSize, QTimer, Qt, QUrl, QRectF
from PySide6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QGuiApplication, QImage, QKeySequence, QPainter
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QGridLayout, QLabel,
                               QMainWindow, QMenu, QMessageBox, QPushButton, QSpinBox, QStackedWidget,
                               QSystemTrayIcon, QTabWidget, QToolBar, QToolButton, QVBoxLayout, QWidget)

from . import APP_NAME, VERSION, imaging, ocr, winapi
from .capture import CaptureManager
from .config import HOTKEY_LABELS
from .dialogs import (AdjustDialog, CanvasDialog, ColorButton, ExportDialog, OcrDialog, ResizeDialog,
                      SettingsDialog, SimpleDialog)
from .editor import EditorTab
from .icons import icon
from .items import AnnBase, TextItem
from .theme import apply_theme
from .features import FeaturesMixin

TOOLS = [("select", "Select / move (V)"), ("pen", "Pen (P)"), ("marker", "Marker (M)"), ("line", "Line (L)"),
         ("arrow", "Arrow (A)"), ("rect", "Rectangle (R)"), ("ellipse", "Ellipse (E)"), ("text", "Text (T)"),
         ("step", "Numbered step (N)"), ("highlight", "Highlight (H)"), ("blur", "Blur / pixelate (B)"),
         ("redact", "Redact - black box (X)"), ("crop", "Crop (C)"), ("picker", "Color picker (I)"),
         ("ocr", "Read text from area (O)")]


class MainWindow(FeaturesMixin, QMainWindow):
    def __init__(self, cfg, start_hidden=False):
        super().__init__()
        self.cfg = cfg
        self.quitting = False
        self._was_visible = False
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(icon("app"))
        self.resize(1280, 820)
        self.setAcceptDrops(True)
        self.tool_props = dict(cfg.get("tool"))
        self.cap = CaptureManager(cfg, self)
        self.cap.captured.connect(self._on_captured)
        self.cap.failed.connect(lambda m: self._notify("Capture failed", m))
        self.cap.busy_changed.connect(self._on_busy)
        self.hotkeys = None
        self.counter = 1

        self.stack = QStackedWidget()
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.stack.addWidget(self._welcome())
        self.stack.addWidget(self.tabs)
        self.setCentralWidget(self.stack)

        self._build_actions()
        self._build_menus()
        self._build_toolbars()
        self._build_statusbar()
        self._build_tray()
        self.init_features()
        self.restart_hotkeys()
        self._tab_changed()

    # ------------------------------------------------------------------ welcome
    def _welcome(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addStretch(1)
        t = QLabel(f"<h1>{APP_NAME}</h1><p>Capture, annotate, read text, save anywhere.</p>")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        grid = QGridLayout()
        self._welcome_btns = []
        items = [("region", "Region", "region"), ("window", "Window", "window"), ("fullscreen", "Full screen", "fullscreen"),
                 ("freehand", "Freehand", "freehand"), ("scroll", "Scrolling", "scroll"), ("ocr", "Region to text", "ocr"),
                 ("open", "Open image...", "open")]
        for i, (ic, label, key) in enumerate(items):
            b = QPushButton(icon(ic), "  " + label)
            b.setIconSize(QSize(28, 28)); b.setMinimumHeight(52); b.setMinimumWidth(190)
            b.clicked.connect(lambda _=False, k=key: self._welcome_click(k))
            grid.addWidget(b, i // 3, i % 3)
        holder = QWidget(); holder.setLayout(grid); holder.setMaximumWidth(700)
        lay.addWidget(holder, 0, Qt.AlignCenter)
        self.hint = QLabel()
        self.hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.hint)
        lay.addStretch(2)
        return w

    def _refresh_hint(self):
        hk = self.cfg.get("hotkeys")
        parts = [f"<b>{hk[k]}</b> {HOTKEY_LABELS[k].lower()}" for k in ("region", "quick_region", "repeat", "fullscreen", "window", "ocr", "record") if hk.get(k)]
        self.hint.setText("<p style='color:gray'>" + "&nbsp;&nbsp;|&nbsp;&nbsp;".join(parts) + "<br>You can also drop or paste (Ctrl+V) images here.</p>")

    def _welcome_click(self, key):
        if key == "open":
            self.open_dialog()
        elif key == "ocr":
            self.start_capture("region", "ocr")
        else:
            self.start_capture(key)

    # ------------------------------------------------------------------ actions / menus
    def _act(self, text, fn, shortcut=None, ic=None, tip=None, checkable=False):
        a = QAction(text, self)
        if ic:
            a.setIcon(icon(ic))
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        if tip:
            a.setToolTip(tip)
        a.setCheckable(checkable)
        a.triggered.connect(lambda _=False: fn())
        return a

    def _build_actions(self):
        A = self._act
        self.a_region = A("Region", lambda: self.start_capture("region"), ic="region", tip="Capture a region")
        self.a_window = A("Window", lambda: self.start_capture("window"), ic="window", tip="Pick a window or control")
        self.a_active = A("Active window", lambda: self.start_capture("active_window"), ic="active")
        self.a_full = A("Full screen", lambda: self.start_capture("fullscreen"), ic="fullscreen", tip="All monitors")
        self.a_free = A("Freehand", lambda: self.start_capture("freehand"), ic="freehand", tip="Draw around an area")
        self.a_scroll = A("Scrolling", lambda: self.start_capture("scroll"), ic="scroll",
                          tip="Select the scrollable area; the app scrolls it and stitches the frames")
        self.a_repeat = A("Repeat last region", lambda: self.start_capture("repeat"))
        self.a_ocr_cap = A("Region to text", lambda: self.start_capture("region", "ocr"), ic="ocr",
                           tip="Select an area on screen and copy its text")
        self.a_open = A("Open...", self.open_dialog, "Ctrl+O", "open")
        self.a_paste = A("Paste as new image", self.paste_new, "Ctrl+V")
        self.a_save = A("Save", lambda: self.save_tab(), "Ctrl+S", "save")
        self.a_saveas = A("Save as...", lambda: self.save_tab(True), "Ctrl+Shift+S")
        self.a_copy = A("Copy image", self.copy_image, "Ctrl+C", "copy")
        self.a_print = A("Print...", self.print_image, "Ctrl+P")
        self.a_ext = A("Open in default app", self.open_external)
        self.a_folder = A("Show in folder", self.show_in_folder)
        self.a_close = A("Close tab", lambda: self.close_tab(self.tabs.currentIndex()), "Ctrl+W")
        self.a_quit = A("Quit", self.quit_app, "Ctrl+Q")
        self.a_undo = A("Undo", lambda: self.cur() and self.cur().undo(), "Ctrl+Z", "undo")
        self.a_redo = A("Redo", lambda: self.cur() and self.cur().redo(), "Ctrl+Y", "redo")
        self.a_del = A("Delete selected", lambda: self.cur() and self.cur().scene.delete_selected(), None, "trash")
        self.a_dup = A("Duplicate selected", lambda: self.cur() and self.cur().duplicate_selected(), "Ctrl+D")
        self.a_selall = A("Select all", lambda: self.cur() and self.cur().select_all(), "Ctrl+A")
        self.a_front = A("Bring to front", lambda: self.cur() and self.cur().scene.reorder(True), "Ctrl+]")
        self.a_back = A("Send to back", lambda: self.cur() and self.cur().scene.reorder(False), "Ctrl+[")
        self.a_settings = A("Settings...", self.open_settings, "Ctrl+,", "settings")
        self.a_ocr_img = A("Recognise text in image", self.ocr_image, "Ctrl+Shift+O", "ocr")
        self.a_zin = A("Zoom in", lambda: self.cur() and self.cur().view.zoom_by(1.25), "Ctrl+=")
        self.a_zout = A("Zoom out", lambda: self.cur() and self.cur().view.zoom_by(0.8), "Ctrl+-")
        self.a_fit = A("Fit to window", lambda: self.cur() and self.cur().view.fit(True), "Ctrl+0")
        self.a_100 = A("Actual size (100%)", lambda: self.cur() and self.cur().view.set_zoom(1.0), "Ctrl+1")
        self.a_about = A("About", self.about)
        self.a_data = A("Open settings folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.cfg.path.parent))))
        # tools
        self.tool_group = QActionGroup(self)
        self.tool_actions = {}
        for name, tip in TOOLS:
            a = QAction(icon(name), tip, self)
            a.setToolTip(tip)
            a.setCheckable(name not in ("crop",))
            if a.isCheckable():
                self.tool_group.addAction(a)
            a.triggered.connect(lambda _=False, n=name: self._set_tool(n))
            self.tool_actions[name] = a
        self.tool_actions["select"].setChecked(True)
        self.build_feature_actions()
        # delay
        self.delay_box = QComboBox()
        for s in (0, 1, 2, 3, 5, 10):
            self.delay_box.addItem("No delay" if s == 0 else f"Delay {s} s", s)
        self.delay_box.setCurrentIndex(max(0, self.delay_box.findData(self.cfg.get("delay"))))
        self.delay_box.currentIndexChanged.connect(lambda: self.cfg.set("delay", self.delay_box.currentData()))

    def _build_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&File")
        m.addActions([self.a_open, self.a_paste])
        self.recent_menu = m.addMenu("Open recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        m.addSeparator()
        m.addActions([self.a_save, self.a_saveas, self.a_copy, self.a_print, self.a_ext, self.a_folder])
        m.addSeparator()
        m.addActions([self.a_close, self.a_quit])
        m = mb.addMenu("&Edit")
        m.addActions([self.a_undo, self.a_redo])
        m.addSeparator()
        m.addActions([self.a_dup, self.a_del, self.a_selall, self.a_front, self.a_back])
        m = mb.addMenu("&Capture")
        m.addActions([self.a_region, self.a_window, self.a_active, self.a_full, self.a_free, self.a_scroll, self.a_repeat])
        m.addSeparator()
        m.addAction(self.a_ocr_cap)
        m = mb.addMenu("&Image")
        I = self._act
        m.addAction(self.tool_actions["crop"])
        m.addActions([I("Auto-crop borders", self.op_autocrop), I("Resize...", self.op_resize),
                      I("Canvas size...", self.op_canvas)])
        r = m.addMenu("Rotate / flip")
        r.addActions([I("Rotate 90° clockwise", lambda: self.op(lambda im: im.rotate(-90, expand=True), "Rotated", True), "Ctrl+R"),
                      I("Rotate 90° counter-clockwise", lambda: self.op(lambda im: im.rotate(90, expand=True), "Rotated", True), "Ctrl+L"),
                      I("Rotate 180°", lambda: self.op(lambda im: im.rotate(180), "Rotated", True)),
                      I("Rotate by angle...", self.op_rotate),
                      I("Flip horizontal", lambda: self.op(ImageOps.mirror, "Flipped", True)),
                      I("Flip vertical", lambda: self.op(ImageOps.flip, "Flipped", True))])
        c = m.addMenu("Colors / filters")
        c.addActions([I("Adjust colors...", self.op_adjust), I("Grayscale", lambda: self.op(imaging.grayscale, "Grayscale")),
                      I("Invert", lambda: self.op(imaging.invert, "Inverted")), I("Sepia", lambda: self.op(imaging.sepia, "Sepia")),
                      I("Sharpen", lambda: self.op(imaging.sharpen, "Sharpened")),
                      I("Blur whole image", lambda: self.op(lambda im: imaging.gaussian(im, 4), "Blurred"))])
        d = m.addMenu("Decorate")
        d.addActions([I("Border...", self.op_border), I("Drop shadow...", self.op_shadow), I("Round corners...", self.op_round)])
        m.addAction(I("Flatten annotations", lambda: self.op(lambda im: im, "Flattened", True)))
        m = mb.addMenu("&OCR")
        m.addActions([self.a_ocr_img, self.tool_actions["ocr"], self.a_ocr_cap])
        m = mb.addMenu("&View")
        m.addActions([self.a_zin, self.a_zout, self.a_fit, self.a_100])
        m = mb.addMenu("&Tools")
        m.addActions([self.a_settings, self.a_data])
        m = mb.addMenu("&Help")
        m.addAction(self.a_about)
        self.add_feature_menus()

    def _build_toolbars(self):
        tb = QToolBar("Capture")
        tb.setIconSize(QSize(24, 24)); tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon); tb.setMovable(False)
        tb.addActions([self.a_region, self.a_window, self.a_full, self.a_free, self.a_scroll, self.a_ocr_cap])
        tb.addWidget(self.delay_box)
        tb.addSeparator()
        tb.addActions([self.a_open, self.a_save, self.a_copy, self.a_undo, self.a_redo, self.a_settings])
        self.addToolBar(Qt.TopToolBarArea, tb)
        for a in (self.a_open, self.a_save, self.a_copy, self.a_undo, self.a_redo, self.a_settings):
            tb.widgetForAction(a).setToolButtonStyle(Qt.ToolButtonIconOnly)
        # tool palette
        lt = QToolBar("Tools")
        lt.setIconSize(QSize(26, 26)); lt.setMovable(False); lt.setOrientation(Qt.Vertical)
        for name, _ in TOOLS:
            lt.addAction(self.tool_actions[name])
            if name in ("select", "marker", "ellipse", "step", "redact", "picker"):
                lt.addSeparator()
        self.addToolBar(Qt.LeftToolBarArea, lt)
        self._build_propbar()

    def _build_propbar(self):
        pb = QToolBar("Properties")
        pb.setMovable(False)
        self.addToolBarBreak(Qt.TopToolBarArea)
        self.addToolBar(Qt.TopToolBarArea, pb)
        tp = self.tool_props
        self.p_color = ColorButton(tp["color"]); self.p_color.setToolTip("Line / text color")
        self.p_fill = ColorButton(tp["fill"]); self.p_fill.setToolTip("Fill / highlight color")
        self.p_fill_on = QCheckBox("Fill"); self.p_fill_on.setChecked(tp["fill_on"])
        self.p_width = QSpinBox(); self.p_width.setRange(1, 80); self.p_width.setValue(tp["width"]); self.p_width.setPrefix("Width ")
        self.p_font = QSpinBox(); self.p_font.setRange(6, 300); self.p_font.setValue(tp["font_size"]); self.p_font.setPrefix("Text ")
        self.p_bold = QCheckBox("Bold"); self.p_bold.setChecked(tp["bold"])
        self.p_shadow = QCheckBox("Shadow"); self.p_shadow.setChecked(tp["shadow"])
        self.p_opacity = QSpinBox(); self.p_opacity.setRange(5, 100); self.p_opacity.setValue(tp["opacity"]); self.p_opacity.setSuffix("%")
        self.p_opacity.setPrefix("Opacity ")
        self.p_blur_mode = QComboBox(); self.p_blur_mode.addItems(["pixelate", "blur"]); self.p_blur_mode.setCurrentText(tp["blur_mode"])
        self.p_strength = QSpinBox(); self.p_strength.setRange(2, 60); self.p_strength.setValue(tp["blur_strength"]); self.p_strength.setPrefix("Strength ")
        self.p_ends = QComboBox(); self.p_ends.addItems(["none", "end", "both"]); self.p_ends.setToolTip("Arrow heads (selected line)")
        self.p_ends.setCurrentText("end")
        for lbl, w in (("Color", self.p_color), ("", self.p_fill), ("", self.p_fill_on), ("", self.p_width), ("", self.p_font),
                       ("", self.p_bold), ("", self.p_shadow), ("", self.p_opacity), ("", self.p_blur_mode),
                       ("", self.p_strength), ("", self.p_ends)):
            if lbl:
                pb.addWidget(QLabel(" " + lbl + " "))
            pb.addWidget(w)
        self.p_color.changed.connect(lambda c: self._prop("color", c.name()))
        self.p_fill.changed.connect(lambda c: self._prop("fill", c.name()))
        self.p_fill_on.toggled.connect(lambda v: self._prop("fill_on", v))
        self.p_width.valueChanged.connect(lambda v: self._prop("width", v))
        self.p_font.valueChanged.connect(lambda v: self._prop("font_size", v))
        self.p_bold.toggled.connect(lambda v: self._prop("bold", v))
        self.p_shadow.toggled.connect(lambda v: self._prop("shadow", v))
        self.p_opacity.valueChanged.connect(lambda v: self._prop("opacity", v))
        self.p_blur_mode.currentTextChanged.connect(lambda v: self._prop("blur_mode", v))
        self.p_strength.valueChanged.connect(lambda v: self._prop("blur_strength", v))
        self.p_ends.currentTextChanged.connect(lambda v: self.cur() and self.cur().apply_props(ends=v))
        self.add_styles_button(pb)
        self.propbar = pb

    def _prop(self, key, value):
        self.tool_props[key] = value
        t = self.cur()
        if t:
            t.apply_props(**{key: value})

    def _sync_props_from_selection(self):
        t = self.cur()
        it = t.selected_item() if t else None
        if it is None:
            return
        pr = it.props
        widgets = [(self.p_color, "color", "c"), (self.p_fill, "fill", "c"), (self.p_fill_on, "fill_on", "b"),
                   (self.p_width, "width", "v"), (self.p_font, "font_size", "v"), (self.p_bold, "bold", "b"),
                   (self.p_shadow, "shadow", "b"), (self.p_opacity, "opacity", "v"),
                   (self.p_blur_mode, "blur_mode", "t"), (self.p_strength, "blur_strength", "v")]
        for w, key, kind in widgets:
            if key not in pr:
                continue
            w.blockSignals(True)
            if kind == "c":
                w.set_color(pr[key])
            elif kind == "b":
                w.setChecked(bool(pr[key]))
            elif kind == "v":
                w.setValue(int(pr[key]))
            else:
                w.setCurrentText(pr[key])
            w.blockSignals(False)
        if it.kind in ("line", "arrow"):
            self.p_ends.blockSignals(True)
            self.p_ends.setCurrentText(pr.get("ends", "end" if it.kind == "arrow" else "none"))
            self.p_ends.blockSignals(False)

    def _build_statusbar(self):
        sb = self.statusBar()
        self.st_msg = QLabel("Ready")
        self.st_size = QLabel("")
        self.st_zoom = QLabel("")
        self.st_pos = QLabel("")
        sb.addWidget(self.st_msg, 1)
        for w in (self.st_pos, self.st_size, self.st_zoom):
            w.setMinimumWidth(130)
            sb.addPermanentWidget(w)

    def _build_tray(self):
        self.tray = QSystemTrayIcon(icon("app"), self)
        menu = QMenu()
        menu.addActions([self.a_region, self.a_window, self.a_active, self.a_full, self.a_free, self.a_scroll,
                         self.a_repeat, self.a_quick, self.a_repeat_quick, self.a_fixed, self.a_ocr_cap])
        sm = menu.addMenu("Saved regions")
        sm.aboutToShow.connect(lambda: self._fill_saved(sm))
        menu.addSeparator()
        menu.addActions([self.a_rec_gif, self.a_rec_mp4, self.a_rec_stop, self.a_series])
        menu.addSeparator()
        sh = QAction("Show editor", self); sh.triggered.connect(self.show_front)
        menu.addAction(sh); menu.addAction(self.a_settings)
        menu.addSeparator(); menu.addAction(self.a_quit)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip(APP_NAME)
        self.tray.activated.connect(lambda r: self.show_front() if r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        self.tray.show()

    # ------------------------------------------------------------------ helpers
    def cur(self) -> EditorTab | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, EditorTab) else None

    def show_front(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        winapi.force_foreground(int(self.winId()))

    def _notify(self, title, msg):
        self.statusBar().showMessage(f"{title}: {msg}", 6000)
        if self.tray.isVisible() and self.cfg.get("after_capture.notify"):
            self.tray.showMessage(title, msg, QSystemTrayIcon.Information, 3500)

    def _set_tool(self, name):
        t = self.cur()
        if t:
            t.set_tool(name)
        if name == "crop":
            self.tool_actions["select"].setChecked(True)

    def make_filename(self, ext):
        now = datetime.datetime.now()
        base = self.cfg.get("filename").replace("{date}", now.strftime("%Y-%m-%d")).replace("{time}", now.strftime("%H-%M-%S"))
        folder = self.cfg.get("save_dir")
        os.makedirs(folder, exist_ok=True)
        n = 1
        path = os.path.join(folder, base.replace("{n}", "1") + "." + ext)
        while os.path.exists(path):
            n += 1
            path = os.path.join(folder, base.replace("{n}", str(n)) + f"_{n}." + ext) if "{n}" not in base else \
                os.path.join(folder, base.replace("{n}", str(n)) + "." + ext)
        return path

    # ------------------------------------------------------------------ tabs
    def new_tab(self, img: QImage, title=None, path=None, modified=False):
        title = title or (os.path.basename(path) if path else f"Capture {self.counter}")
        if not path:
            self.counter += 1
        t = EditorTab(img, title, path, self.tool_props)
        t.scene.sticky = self.cfg.get("sticky_tools")
        t.status.connect(lambda m: self.statusBar().showMessage(m, 5000))
        t.state_changed.connect(lambda tab=t: self._tab_state(tab))
        t.tool_changed.connect(lambda n, tab=t: self._tool_changed(tab, n))
        t.selection_changed.connect(lambda tab=t: tab is self.cur() and self._sync_props_from_selection())
        t.color_picked.connect(self._color_picked)
        t.ocr_area.connect(self._ocr_area)
        t.scene.pos_changed.connect(lambda p, tab=t: self._pos(tab, p))
        t.view.zoom_changed.connect(lambda z, tab=t: tab is self.cur() and self.st_zoom.setText(f"{z * 100:.0f}%"))
        if not path or modified:
            t.saved_idx = -1
        i = self.tabs.addTab(t, t.display_title())
        self.tabs.setCurrentIndex(i)
        self.stack.setCurrentIndex(1)
        QTimer.singleShot(0, t.view.fit)
        QTimer.singleShot(50, t.view.fit)
        return t

    def _tab_state(self, tab):
        i = self.tabs.indexOf(tab)
        if i >= 0:
            self.tabs.setTabText(i, tab.display_title())
            self.tabs.setTabToolTip(i, tab.path or "Not saved yet")
        if tab is self.cur():
            self._update_actions()

    def _tool_changed(self, tab, name):
        if tab is self.cur() and name in self.tool_actions and self.tool_actions[name].isCheckable():
            self.tool_actions[name].setChecked(True)

    def _tab_changed(self, *_):
        t = self.cur()
        self.stack.setCurrentIndex(1 if self.tabs.count() else 0)
        if t:
            self.tool_actions.get(t.scene.tool, self.tool_actions["select"]).setChecked(True)
            self.st_zoom.setText(f"{t.view.transform().m11() * 100:.0f}%")
        self._update_actions()
        self._refresh_hint()

    def _update_actions(self):
        t = self.cur()
        has = t is not None
        for a in (self.a_save, self.a_saveas, self.a_copy, self.a_print, self.a_ext, self.a_close, self.a_ocr_img,
                  self.a_dup, self.a_del, self.a_selall, self.a_front, self.a_back, self.a_zin, self.a_zout, self.a_fit, self.a_100):
            a.setEnabled(has)
        for a in self.tool_actions.values():
            a.setEnabled(has)
        self.a_folder.setEnabled(has and bool(t.path))
        self.a_undo.setEnabled(has and t.can_undo())
        self.a_redo.setEnabled(has and t.can_redo())
        if has:
            w, h = t.image_size()
            self.st_size.setText(f"{w} x {h} px")
            self.setWindowTitle(f"{t.display_title()} - {APP_NAME}")
        else:
            self.st_size.setText("")
            self.setWindowTitle(APP_NAME)

    def _pos(self, tab, p):
        if tab is not self.cur():
            return
        img = tab.scene.base_image
        x, y = int(p.x()), int(p.y())
        if 0 <= x < img.width() and 0 <= y < img.height():
            c = img.pixelColor(x, y)
            self.st_pos.setText(f"{x}, {y}  {c.name().upper()}")
        else:
            self.st_pos.setText("")

    def _color_picked(self, c: QColor):
        self.p_color.set_color(c)
        self.tool_props["color"] = c.name()
        QApplication.clipboard().setText(c.name().upper())
        self.statusBar().showMessage(f"Picked {c.name().upper()} (copied to clipboard)", 5000)
        self.tool_actions["select"].setChecked(True)
        if self.cur():
            self.cur().set_tool("select")

    def close_tab(self, i):
        t = self.tabs.widget(i)
        if t is None:
            return False
        if t.modified:
            self.tabs.setCurrentIndex(i)
            r = QMessageBox.question(self, "Unsaved changes", f"Save changes to '{t.title_text}'?",
                                     QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if r == QMessageBox.Cancel:
                return False
            if r == QMessageBox.Save and not self.save_tab():
                return False
        self.tabs.removeTab(i)
        t.deleteLater()
        self._tab_changed()
        return True

    # ------------------------------------------------------------------ capture
    def start_capture(self, mode, purpose="edit"):
        if self.cap.busy:
            return
        self._was_visible = self.isVisible() and not self.isMinimized()
        self.hide()
        delay = self.cfg.get("delay") * 1000 if mode not in ("region", "freehand", "window", "scroll") or purpose == "edit" and False else 0
        # the delay applies before the screen is frozen, so it works for every mode
        delay = self.cfg.get("delay") * 1000
        self.cap.capture(mode, purpose, delay_ms=max(250, delay))

    def _on_busy(self, busy):
        if not busy and self._was_visible:
            self._was_visible = False
            QTimer.singleShot(0, self.show_front)

    def _on_captured(self, img: QImage, purpose: str, desc: str):
        self.handle_capture(img, purpose, desc)

    # ------------------------------------------------------------------ OCR
    def _ocr_flow(self, img: QImage):
        copy = self.cfg.get("ocr.copy_result")
        if self.cfg.get("ocr.show_dialog"):
            self.show_front() if False else None
            dlg = OcrDialog(img, self.cfg, None, auto_copy=copy)
            dlg.setWindowFlag(Qt.WindowStaysOnTopHint, True)
            dlg.exec()
            return
        w = ocr.OcrWorker(img, self.cfg.get("ocr.engine"), self.cfg.get("ocr.lang"), self.cfg.get("ocr.tesseract_path"),
                          self.cfg.get("ocr.upscale"), self)

        def done(res):
            if res.text and copy:
                QApplication.clipboard().setText(res.text)
            self._notify("Text recognised", (res.text[:120] + "...") if len(res.text) > 120 else (res.text or "No text found"))
        w.done.connect(done)
        w.error.connect(lambda m: self._notify("OCR failed", m.splitlines()[0]))
        w.start()
        self._ocr_worker = w

    def ocr_image(self):
        t = self.cur()
        if t:
            OcrDialog(t.export_image(), self.cfg, self, auto_copy=self.cfg.get("ocr.copy_result")).exec()

    def _ocr_area(self, img: QImage):
        OcrDialog(img, self.cfg, self, auto_copy=self.cfg.get("ocr.copy_result")).exec()

    # ------------------------------------------------------------------ files
    def open_dialog(self):
        start = self.cfg.get("last_dir") or self.cfg.get("save_dir")
        files, _ = QFileDialog.getOpenFileNames(self, "Open images", start, imaging.OPEN_FILTER)
        for f in files:
            self.open_path(f)

    def open_path(self, path: str):
        try:
            im = Image.open(path)
            im.load()
            im = ImageOps.exif_transpose(im)
            img = imaging.pil_to_qimage(im)
        except Exception:
            img = QImage(path)
        if img.isNull():
            QMessageBox.warning(self, "Open image", f"Could not open:\n{path}")
            return
        for i in range(self.tabs.count()):
            tb = self.tabs.widget(i)
            if tb.path and os.path.normcase(tb.path) == os.path.normcase(path):
                self.tabs.setCurrentIndex(i)
                return
        self.cfg.set("last_dir", os.path.dirname(path))
        self.cfg.add_recent(path)
        self.new_tab(img, os.path.basename(path), path)
        self.show_front()

    def _fill_recent(self):
        self.recent_menu.clear()
        for p in self.cfg.get("recent_files", []):
            if os.path.exists(p):
                a = self.recent_menu.addAction(os.path.basename(p))
                a.setToolTip(p)
                a.triggered.connect(lambda _=False, pp=p: self.open_path(pp))
        if self.recent_menu.isEmpty():
            self.recent_menu.addAction("(none)").setEnabled(False)

    def paste_new(self):
        md = QApplication.clipboard().mimeData()
        img = QApplication.clipboard().image()
        if not img.isNull():
            self.new_tab(img, "Clipboard")
            self.show_front()
        elif md.hasUrls():
            for u in md.urls():
                if u.isLocalFile():
                    self.open_path(u.toLocalFile())
        else:
            self.statusBar().showMessage("No image on the clipboard.", 4000)

    def save_tab(self, save_as=False) -> bool:
        t = self.cur()
        if not t:
            return False
        path = t.path
        if save_as or not path:
            start = path or self.make_filename(self.cfg.get("format"))
            path, chosen = QFileDialog.getSaveFileName(self, "Save image", start, imaging.save_filter())
            if not path:
                return False
            if not os.path.splitext(path)[1]:
                ext = chosen.split("*.")[1].rstrip(")") if "*." in chosen else "png"
                path += "." + ext
        ext = os.path.splitext(path)[1].lower().lstrip(".")
        fmt = imaging.EXT_TO_FMT.get(ext, "PNG")
        img = t.export_image()
        quality = self.cfg.get("jpeg_quality")
        if fmt in imaging.LOSSY and (save_as or not t.path):
            d = ExportDialog(img, fmt, quality, self)
            if d.exec() != d.Accepted:
                return False
            quality = d.quality()
            self.cfg.set("jpeg_quality", quality)
        try:
            imaging.save_image(img, path, fmt, quality)
        except Exception as e:  # noqa
            QMessageBox.critical(self, "Save failed", str(e))
            return False
        t.mark_saved(path)
        self.cfg.add_recent(path)
        self.cfg.set("last_dir", os.path.dirname(path))
        self.statusBar().showMessage(f"Saved {path}", 6000)
        return True

    def copy_image(self):
        t = self.cur()
        if t:
            QApplication.clipboard().setImage(t.export_image())
            self.statusBar().showMessage("Image copied to the clipboard.", 3000)

    def print_image(self):
        t = self.cur()
        if not t:
            return
        pr = QPrinter(QPrinter.HighResolution)
        if QPrintDialog(pr, self).exec() != QPrintDialog.Accepted:
            return
        img = t.export_image()
        p = QPainter(pr)
        r = p.viewport()
        s = img.size().scaled(r.size(), Qt.KeepAspectRatio)
        p.setViewport(r.x(), r.y(), s.width(), s.height())
        p.setWindow(img.rect())
        p.drawImage(0, 0, img)
        p.end()

    def open_external(self):
        t = self.cur()
        if not t:
            return
        p = os.path.join(tempfile.gettempdir(), f"{APP_NAME}_{os.getpid()}.png")
        t.export_image().save(p, "PNG")
        QDesktopServices.openUrl(QUrl.fromLocalFile(p))

    def show_in_folder(self):
        t = self.cur()
        if t and t.path and sys.platform == "win32":
            os.system(f'explorer /select,"{os.path.normpath(t.path)}"')
        elif t and t.path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(t.path)))

    # ------------------------------------------------------------------ image operations
    def op(self, fn, label, flatten=False):
        t = self.cur()
        if t:
            t.apply_op(fn, label, flatten)
            t.view.fit()

    def op_autocrop(self):
        self.op(imaging.autocrop, "Borders trimmed", True)

    def op_resize(self):
        t = self.cur()
        if not t:
            return
        w, h = t.image_size()
        d = ResizeDialog(w, h, self)
        if d.exec():
            nw, nh, m = d.w.value(), d.h.value(), d.method.currentText()
            self.op(lambda im: imaging.resize(im, nw, nh, m), f"Resized to {nw} x {nh}", True)

    def op_canvas(self):
        t = self.cur()
        if not t:
            return
        w, h = t.image_size()
        d = CanvasDialog(w, h, self)
        if d.exec():
            nw, nh, anchor, col = d.values()
            self.op(lambda im: imaging.canvas_resize(im, nw, nh, anchor, col), "Canvas resized", True)

    def op_rotate(self):
        sp = QDoubleSpinBox(); sp.setRange(-360, 360); sp.setValue(15); sp.setSuffix("°")
        d = SimpleDialog("Rotate", [("Angle (clockwise):", sp)], self)
        if d.exec():
            a = sp.value()
            self.op(lambda im: imaging.rotate_any(im, a), "Rotated", True)

    def op_adjust(self):
        t = self.cur()
        if t:
            d = AdjustDialog(t, self)
            if d.exec():
                p = d.params()
                self.op(lambda im: imaging.adjust(im, **p), "Colors adjusted")

    def op_border(self):
        sp = QSpinBox(); sp.setRange(1, 500); sp.setValue(8)
        cb = ColorButton("#000000")
        d = SimpleDialog("Border", [("Width (px):", sp), ("Color:", cb)], self)
        if d.exec():
            w, c = sp.value(), cb.color.getRgb()
            self.op(lambda im: imaging.add_border(im, w, c), "Border added", True)

    def op_shadow(self):
        off = QSpinBox(); off.setRange(0, 100); off.setValue(8)
        bl = QSpinBox(); bl.setRange(1, 100); bl.setValue(12)
        bg = QCheckBox("Transparent background"); bg.setChecked(False)
        d = SimpleDialog("Drop shadow", [("Offset:", off), ("Blur:", bl), (None, bg)], self)
        if d.exec():
            o, b = off.value(), bl.value()
            bgc = (255, 255, 255, 0) if bg.isChecked() else (255, 255, 255, 255)
            self.op(lambda im: imaging.drop_shadow(im, (o, o), b, bg=bgc), "Shadow added", True)

    def op_round(self):
        sp = QSpinBox(); sp.setRange(1, 500); sp.setValue(16)
        d = SimpleDialog("Round corners", [("Radius (px):", sp)], self)
        if d.exec():
            r = sp.value()
            self.op(lambda im: imaging.round_corners(im, r), "Corners rounded", True)

    # ------------------------------------------------------------------ settings / hotkeys
    def restart_hotkeys(self):
        if self.hotkeys:
            self.hotkeys.stop()
        self.hotkeys = winapi.HotkeyThread(self.hotkey_map(), self)
        self.hotkeys.triggered.connect(self._hotkey)
        self.hotkeys.failed.connect(lambda n: self._notify("Hotkey unavailable",
                                                           f"'{self.hotkey_map().get(n)}' for {HOTKEY_LABELS.get(n, n)} is in use by another program."))
        self.hotkeys.start()
        self._refresh_hint()

    def _hotkey(self, name):
        self.dispatch_hotkey(name)

    def open_settings(self):
        d = SettingsDialog(self.cfg, self)
        if d.exec():
            d.apply()
            apply_theme(QApplication.instance(), self.cfg.get("theme"))
            self.restart_hotkeys()
            self.delay_box.setCurrentIndex(max(0, self.delay_box.findData(self.cfg.get("delay"))))
            for i in range(self.tabs.count()):
                self.tabs.widget(i).scene.sticky = self.cfg.get("sticky_tools")
            exe = f'"{sys.executable}" --tray' if getattr(sys, "frozen", False) else \
                f'"{sys.executable}" "{os.path.abspath(sys.argv[0])}" --tray'
            winapi.set_autostart(self.cfg.get("autostart"), APP_NAME, exe)

    def about(self):
        QMessageBox.about(self, f"About {APP_NAME}",
                          f"<b>{APP_NAME}</b> {VERSION}<br>Screenshot capture, annotation editor and OCR.<br><br>"
                          "Capture: region, window/control, active window, full screen, freehand, scrolling.<br>"
                          "Tools keys: V P M L A R E T N H B X C I O")

    # ------------------------------------------------------------------ drag & drop / close
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasImage():
            e.acceptProposedAction()

    def dropEvent(self, e):
        md = e.mimeData()
        if md.hasUrls():
            for u in md.urls():
                if u.isLocalFile():
                    self.open_path(u.toLocalFile())
        elif md.hasImage():
            self.new_tab(QImage(md.imageData()), "Dropped image")

    def quit_app(self):
        for i in reversed(range(self.tabs.count())):
            if not self.close_tab(i):
                return
        self.quitting = True
        if self.recorder is not None and self.recorder.active:
            self.recorder.stop()
        if self.series is not None:
            self.series.stop()
        self.cfg.set("tool", dict(self.tool_props))
        self.cfg.save()
        if self.hotkeys:
            self.hotkeys.stop()
        self.tray.hide()
        QApplication.instance().quit()

    def closeEvent(self, e):
        if self.quitting or not self.cfg.get("minimize_to_tray") or not self.tray.isVisible():
            e.ignore()
            self.quit_app()
            return
        e.ignore()
        self.hide()
        self.cfg.set("tool", dict(self.tool_props))
        self.cfg.save()
        self.tray.showMessage(APP_NAME, "Still running in the tray. Use your hotkeys or right-click the tray icon.",
                              QSystemTrayIcon.Information, 2500)
