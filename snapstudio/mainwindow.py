"""Main window: tabs, menus, toolbars, tray icon, hotkeys, file handling."""
import datetime
import os
import sys
import tempfile

from PIL import Image, ImageOps
from PySide6.QtCore import QRect, QSize, QTimer, Qt, QUrl, QRectF
from PySide6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QGuiApplication, QImage, QKeySequence, QPainter
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QGridLayout, QLabel,
                               QMainWindow, QMenu, QMessageBox, QPushButton, QSpinBox, QStackedWidget,
                               QSystemTrayIcon, QTabWidget, QToolBar, QToolButton, QVBoxLayout, QWidget)

from . import APP_NAME, VERSION, imaging, ocr, winapi
from .capture import CaptureManager
from .config import HOTKEY_LABELS
from .dialogs import (AdjustDialog, CanvasDialog, ColorButton, ExportDialog, OcrDialog, ResizeDialog,
                      SettingsDialog, SimpleDialog)
from .editor import EditorTab
from . import editor
from . import videoengine as ve
from .icons import icon
from .items import AnnBase, PathItem, TextItem, picture_part
from .theme import apply_theme
from .features import FeaturesMixin
from .ai_ui import AiMixin
from . import brushes
from .i18n import tr
from .objclip import ObjClipMixin
from .objxform import ObjXformMixin
from .project import ProjectMixin, EXT as PROJ_EXT
from .guide import GuideMixin
from . import i18n

TOOLS = [("select", "Select / move (V)"),
         ("marquee", "Select area - rectangle, square, ellipse, circle, freehand, lasso, magic wand or smart grab (F)"), ("pen", "Pen (P)"), ("marker", "Marker (M)"), ("line", "Line (L)"),
         ("arrow", "Arrow (A)"), ("rect", "Rectangle (R)"), ("ellipse", "Ellipse (E)"), ("text", "Text (T)"), ("bubble", "Speech bubble (U)"),
         ("step", "Numbered step (N)"), ("highlight", "Highlight (H)"), ("blur", "Blur / pixelate (B)"),
         ("redact", "Redact - black box (X)"), ("crop", "Crop (C)"), ("picker", "Color picker (I)"),
         ("ocr", "Read text from area (O)"),
         ("curve", "Curve - click points, double-click to finish (J)"), ("polygon", "Polygon - click points, double-click to finish (G)"),
         ("magnify", "Magnifier callout - enlarge a detail (W)"), ("stamp", "Stamps and symbols (K)"), ("spotlight", "Spotlight - darken everything else (S)"), ("spotlight_oval", "Oval spotlight (Z)"), ("eraser", "Smart eraser - removes objects, cuts pen strokes (Q)")]


class MainWindow(FeaturesMixin, AiMixin, ObjClipMixin, ObjXformMixin, ProjectMixin, GuideMixin, QMainWindow):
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
        editor.SNAP["on"] = bool(cfg.get("snap_shapes"))
        self.cap.captured.connect(self._on_captured)
        self.cap.failed.connect(lambda m: self._notify("Capture failed", m))
        self.cap.info.connect(lambda t, m: self._notify(t, m))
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
        self.tabs.tabBar().setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabs.tabBar().customContextMenuRequested.connect(self._tab_menu)
        self.stack.addWidget(self._welcome())
        self.stack.addWidget(self.tabs)
        self.setCentralWidget(self.stack)

        self.init_ai()
        self.init_objclip()
        self.init_guide()
        self._build_actions()
        self._build_menus()
        self.add_ai_menu()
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
        t = QLabel(APP_NAME); t.setObjectName("welcomeTitle"); t.setAlignment(Qt.AlignCenter)
        sub = QLabel("Capture, annotate, read text, save anywhere."); sub.setObjectName("welcomeSub")
        sub.setAlignment(Qt.AlignCenter)
        lay.addWidget(t); lay.addWidget(sub); lay.addSpacing(22)
        grid = QGridLayout()
        grid.setSpacing(12)
        self._welcome_btns = []
        items = [("region", "Region", "region"), ("window", "Window", "window"), ("fullscreen", "Full screen", "fullscreen"),
                 ("freehand", "Freehand", "freehand"), ("scroll", "Scrolling", "scroll"), ("ocr", "Region to text", "ocr"),
                 ("element", "Element", "element"), ("open", "Open image...", "open"), ("video", "Edit a video...", "video")]
        for i, (ic, label, key) in enumerate(items):
            b = QPushButton(icon(ic), "  " + label)
            b.setObjectName("card"); b.setProperty("ik", ic); b.setCursor(Qt.PointingHandCursor)
            b.setIconSize(QSize(28, 28)); b.setMinimumHeight(64); b.setMinimumWidth(200)
            b.clicked.connect(lambda _=False, k=key: self._welcome_click(k))
            grid.addWidget(b, i // 3, i % 3)
        b = QPushButton(icon("studio"), "  Image Studio - edit any picture")
        b.setObjectName("card"); b.setProperty("ik", "studio"); b.setCursor(Qt.PointingHandCursor)
        b.setIconSize(QSize(28, 28)); b.setMinimumHeight(64)
        b.clicked.connect(lambda: self._welcome_click("studio"))
        grid.addWidget(b, len(items) // 3, 0, 1, 3)
        holder = QWidget(); holder.setLayout(grid); holder.setMaximumWidth(720)
        lay.addWidget(holder, 0, Qt.AlignCenter)
        lay.addSpacing(18)
        self.hint = QLabel(); self.hint.setObjectName("welcomeHint")
        self.hint.setAlignment(Qt.AlignCenter); self.hint.setWordWrap(True); self.hint.setMaximumWidth(900)
        lay.addWidget(self.hint, 0, Qt.AlignCenter)
        lay.addStretch(2)
        return w

    def _refresh_hint(self):
        from .theme import current
        c = current()
        hk = self.cfg.get("hotkeys")
        chip = lambda k: (f"<span style='background:{c['surface3']}; color:{c['text']};'>&nbsp;{k}&nbsp;</span>")
        parts = [f"{chip(hk[k])}&nbsp;{HOTKEY_LABELS[k].lower()}" for k in
                 ("region", "quick_region", "repeat", "fullscreen", "window", "ocr", "record", "clip", "record_pause") if hk.get(k)]
        self.hint.setText("&nbsp;&nbsp;&nbsp;&nbsp;".join(parts) +
                          "<br><br>You can also drop or paste (Ctrl+V) images here.")
        self.hint.setTextFormat(Qt.RichText)

    def retheme(self):
        """Re-colour icons after a theme change."""
        from PySide6.QtGui import QAction
        for a in self.findChildren(QAction):
            k = a.property("ik")
            if k:
                a.setIcon(icon(k))
        for b in self.findChildren(QPushButton):
            k = b.property("ik")
            if k:
                b.setIcon(icon(k))
        self._refresh_hint()

    def _welcome_click(self, key):
        if key == "open":
            self.open_dialog()
        elif key == "video":
            self.open_video_dialog()
        elif key == "studio":
            self.open_studio()
        elif key == "ocr":
            self.start_capture("region", "ocr")
        else:
            self.start_capture(key)

    # ------------------------------------------------------------------ actions / menus
    def _act(self, text, fn, shortcut=None, ic=None, tip=None, checkable=False):
        a = QAction(text, self)
        if ic:
            a.setIcon(icon(ic)); a.setProperty("ik", ic)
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
        self.a_element = A("Element (button, menu, panel)", lambda: self.start_capture("element"), ic="element",
                           tip="Point at a button, menu or panel - it is outlined automatically; scroll to make it larger or smaller")
        self.a_colorpick = A("Pick a colour from the screen", lambda: self.start_capture("colorpick"), ic="colorpick",
                             tip="Magnifier with pixel grid; click copies the HEX code, Ctrl+click copies RGB")
        self.a_ruler = A("Screen ruler (measure pixels)", lambda: self.start_capture("ruler"), ic="ruler",
                         tip="Drag to measure distance and size in pixels; the size is copied")
        self.a_pin_cap = A("Capture and pin to screen", lambda: self.start_capture("region", "pin"), ic="pin",
                           tip="Select an area; it floats on top of all windows like a sticky note")
        self.a_pin_cur = A("Pin this image to the screen", lambda: self.pin_current(), ic="pin")
        self.a_unpin = A("Close all pinned images", lambda: __import__("snapstudio.pin", fromlist=["x"]).close_all())
        self.a_active = A("Active window", lambda: self.start_capture("active_window"), ic="active")
        self.a_full = A("Full screen", lambda: self.start_capture("fullscreen"), ic="fullscreen", tip="All monitors")
        self.a_free = A("Freehand", lambda: self.start_capture("freehand"), ic="freehand", tip="Draw around an area")
        self.a_scroll = A("Scrolling", lambda: self.start_capture("scroll"), ic="scroll",
                          tip="Select the scrollable area; the app scrolls it and stitches the frames")
        self.a_repeat = A("Repeat last region", lambda: self.start_capture("repeat"))
        self.a_ocr_cap = A("Region to text", lambda: self.start_capture("region", "ocr"), ic="ocr",
                           tip="Select an area on screen and copy its text")
        self.a_open = A("Open...", self.open_dialog, "Ctrl+O", "open")
        self.a_open_video = A("Open video to edit...", self.open_video_dialog, "Ctrl+Shift+O", "video")
        self._project_actions()
        self.a_paste = A("Paste as new image", self.paste_new, "Ctrl+V")
        self.a_save = A("Save", lambda: self.save_tab(), "Ctrl+S", "save")
        self.a_saveas = A("Save as...", lambda: self.save_tab(True), "Ctrl+Shift+S")
        self.a_copy = A("Copy image", self.copy_image, "Ctrl+C", "copy")
        self.a_send = {k: A(lbl, lambda k=k: self.send_to(k), None, "copy", tip="Puts the picture into " + lbl.split(" ")[-1] + " (Windows; the program must be installed)")
                       for k, lbl in (("word", "Send to Word"), ("powerpoint", "Send to PowerPoint"),
                                      ("excel", "Send to Excel"), ("outlook", "Send to Outlook (new e-mail)"))}
        self.a_studio_quick = A("Image Studio", self.studio_quick, "Ctrl+I", "studio",
                                tip="Opens the picture you are looking at in Image Studio, or asks for a picture if none is open (Ctrl+I)")
        self.a_studio_clip = A("Picture from the clipboard in Image Studio", self.studio_from_clipboard, None, "studio")
        self.a_studio = A("Image Studio (edit any picture)...", self.open_studio, None, "studio",
                          tip="A tab where you load any picture and edit it: sliders, crop, size, export, and the AI functions")
        self.a_studio_cur = A("Open this picture in Image Studio", self.studio_from_current, None, "studio",
                              tip="Copies the picture of the current tab into a new Image Studio tab")
        self.a_slide = A("Slideshow / film from pictures...", lambda: self.slideshow(), None, "copy",
                         tip="Make a video from a number of pictures (files, open tabs, history): time per picture, transition, zoom, music")
        self.a_combine = A("Combine images / PDF...", self.combine_images, None, "copy",
                           tip="Put several pictures together into one picture, or save them as a PDF with one picture per page")
        self.a_print = A("Print...", self.print_image, "Ctrl+P")
        self.a_ext = A("Open in default app", self.open_external)
        self.a_folder = A("Show in folder", self.show_in_folder)
        self.a_close = A("Close tab", lambda: self.close_tab(self.tabs.currentIndex()), "Ctrl+W")
        self.a_quit = A("Quit", self.quit_app, "Ctrl+Q")
        self.a_undo = A("Undo", lambda: self.cur() and self.cur().undo(), "Ctrl+Z", "undo")
        self.a_redo = A("Redo", lambda: self.cur() and self.cur().redo(), "Ctrl+Y", "redo")
        self.a_del = A("Delete selected", lambda: self.cur() and self.cur().scene.delete_selected(), None, "trash")
        self.a_dup = A("Duplicate selected", lambda: self.cur() and self.cur().duplicate_selected(), "Ctrl+D")
        self._objclip_actions()
        self._xform_actions()
        self.a_guide = A("Step-by-step guide...", self.start_guide, "Ctrl+Shift+T", None,
                         "Click through a program - every click becomes a numbered step you can write up and export")
        self.a_selall = A("Select all", lambda: self.cur() and self.cur().select_all(), "Ctrl+A")
        self.a_front = A("Bring to front", lambda: self.cur() and self.cur().scene.reorder(True), "Ctrl+]")
        self.a_back = A("Send to back", lambda: self.cur() and self.cur().scene.reorder(False), "Ctrl+[")
        self.a_settings = A("Settings...", self.open_settings, "Ctrl+,", "settings")
        self.a_ocr_img = A("Recognise text in image", self.ocr_image, "Ctrl+T", "ocr")
        self.a_zin = A("Zoom in", lambda: self.cur() and self.cur().view.zoom_by(1.25), "Ctrl+=")
        self.a_zout = A("Zoom out", lambda: self.cur() and self.cur().view.zoom_by(0.8), "Ctrl+-")
        self.a_fit = A("Fit to window", lambda: self.cur() and self.cur().view.fit(True), "Ctrl+0")
        self.a_100 = A("Actual size (100%)", lambda: self.cur() and self.cur().view.set_zoom(1.0), "Ctrl+1")
        self.a_about = A("About", self.about)
        self.a_help = A("Help", lambda: self.show_help("start"), "F1")
        self.a_help_gemini = A("Help: Gemini AI and API key", lambda: self.show_help("gemini"))
        self.a_data = A("Open settings folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.cfg.path.parent))))
        # tools
        self.tool_group = QActionGroup(self)
        self.tool_actions = {}
        for name, tip in TOOLS:
            a = QAction(icon(name), tip, self)
            a.setProperty("ik", name)
            a.setToolTip(tip)
            a.setCheckable(name not in ("crop", "stamp"))
            if a.isCheckable():
                self.tool_group.addAction(a)
            a.triggered.connect(lambda _=False, n=name: self._set_tool(n))
            self.tool_actions[name] = a
        self.tool_actions["select"].setChecked(True)
        self.build_feature_actions()
        # delay
        self.delay_box = QComboBox()
        for s in (0, 1, 2, 3, 4, 5, 7, 10):
            self.delay_box.addItem("No delay" if s == 0 else f"Delay {s} s", s)
        self.delay_box.setCurrentIndex(max(0, self.delay_box.findData(self.cfg.get("delay"))))
        self.delay_box.currentIndexChanged.connect(lambda: self.cfg.set("delay", self.delay_box.currentData()))

    def _build_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&File")
        m.addActions([self.a_open, self.a_open_video, self.a_openproj, self.a_paste])
        self.recent_menu = m.addMenu("Open recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        m.addSeparator()
        m.addActions([self.a_save, self.a_saveas, self.a_saveproj, self.a_saveproj_as, self.a_copy, self.a_print, self.a_ext, self.a_folder])
        sm = m.addMenu("Send to")
        sm.addActions(list(self.a_send.values()))
        m.addAction(self.a_combine)
        m.addAction(self.a_slide)
        m.addActions([self.a_studio_quick, self.a_studio, self.a_studio_cur, self.a_studio_clip])
        m.addSeparator()
        m.addActions([self.a_close, self.a_quit])
        m = mb.addMenu("&Edit")
        m.addActions([self.a_undo, self.a_redo])
        m.addSeparator()
        m.addActions([self.a_dup, self.a_copyobj, self.a_pasteobj, self.a_insert_pic, self.a_del, self.a_selall, self.a_front, self.a_back])
        om = m.addMenu("Object: rotate / mirror")
        om.addActions(self.xform_actions[:3])
        om.addSeparator()
        om.addActions(self.xform_actions[3:5])
        om.addSeparator()
        om.addAction(self.a_xreset)
        m = mb.addMenu("&Capture")
        m.addActions([self.a_region, self.a_window, self.a_element, self.a_active, self.a_full, self.a_free, self.a_scroll,
                       self.a_repeat])
        m.addSeparator()
        m.addActions([self.a_colorpick, self.a_ruler])
        m.addSeparator()
        m.addActions([self.a_pin_cap, self.a_pin_cur, self.a_unpin])
        m.addSeparator()
        m.addAction(self.a_ocr_cap)
        m.addAction(self.a_guide)
        m = mb.addMenu("&Image")
        I = self._act
        m.addAction(self.tool_actions["crop"])
        m.addActions([I("Auto-crop borders", self.op_autocrop), I("Resize...", self.op_resize),
                      I("Sharpen and enlarge (AI)...", self.op_enhance),
                      I("Canvas size...", self.op_canvas)])
        r = m.addMenu("Rotate / flip")
        r.addActions([I("Rotate 90° clockwise", lambda: self.op(lambda im: im.rotate(-90, expand=True), "Rotated", True), "Ctrl+R"),
                      I("Rotate 90° counter-clockwise", lambda: self.op(lambda im: im.rotate(90, expand=True), "Rotated", True), "Ctrl+L"),
                      I("Rotate 180°", lambda: self.op(lambda im: im.rotate(180), "Rotated", True)),
                      I("Rotate by angle...", self.op_rotate), I("Straighten / perspective...", self.op_straighten),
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
        m.addAction(self.a_help)
        m.addAction(self.a_help_gemini)
        m.addSeparator()
        m.addAction(self.a_about)
        self.add_feature_menus()

    def _build_toolbars(self):
        tb = QToolBar("Capture")
        tb.setIconSize(QSize(24, 24)); tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon); tb.setMovable(False)
        tb.addActions([self.a_region, self.a_window, self.a_element, self.a_full, self.a_free, self.a_scroll, self.a_ocr_cap])
        tb.addWidget(self.delay_box)
        tb.addSeparator()
        self.studio_btn = QToolButton()
        self.studio_btn.setDefaultAction(self.a_studio_quick)
        self.studio_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.studio_btn.setPopupMode(QToolButton.MenuButtonPopup)
        self.studio_menu = QMenu(self.studio_btn)
        self.studio_menu.addActions([self.a_studio_cur, self.a_studio, self.a_studio_clip])
        self.studio_btn.setMenu(self.studio_menu)
        self.menuBar().setCornerWidget(self.studio_btn, Qt.TopRightCorner)   # always visible, takes no room from the toolbar
        tb.addActions([self.a_open, self.a_save, self.a_copy, self.a_undo, self.a_redo, self.a_settings])
        self.add_ai_toolbutton(tb)
        self.addToolBar(Qt.TopToolBarArea, tb)
        for a in (self.a_open, self.a_save, self.a_copy, self.a_undo, self.a_redo, self.a_settings):
            tb.widgetForAction(a).setToolButtonStyle(Qt.ToolButtonIconOnly)
        # tool palette
        cols = (("select", "marquee", "pen", "marker", "line", "arrow", "rect", "ellipse", "text", "bubble", "step"),
                ("highlight", "blur", "redact", "crop", "picker", "ocr", "curve", "polygon", "magnify", "spotlight",
                 "spotlight_oval", "eraser", "stamp"))
        seps = ("marquee", "marker", "ellipse", "bubble", "redact", "picker", "ocr", "polygon", "spotlight_oval")
        for ci, names in enumerate(cols):
            lt = QToolBar("Tools" if ci == 0 else "Tools 2")
            lt.setIconSize(QSize(26, 26)); lt.setMovable(False); lt.setOrientation(Qt.Vertical)
            for name in names:
                lt.addAction(self.tool_actions[name])
                if name in seps and name != names[-1]:
                    lt.addSeparator()
            if ci:
                self.addToolBarBreak(Qt.LeftToolBarArea)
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
        self.p_width = QSpinBox(); self.p_width.setRange(1, 200); self.p_width.setValue(tp["width"]); self.p_width.setPrefix("Width ")
        self.p_font = QSpinBox(); self.p_font.setRange(6, 300); self.p_font.setValue(tp["font_size"]); self.p_font.setPrefix("Text ")
        self.p_bold = QCheckBox("Bold"); self.p_bold.setChecked(tp["bold"])
        self.p_shadow = QCheckBox("Shadow"); self.p_shadow.setChecked(tp["shadow"])
        self.p_opacity = QSpinBox(); self.p_opacity.setRange(5, 100); self.p_opacity.setValue(tp["opacity"]); self.p_opacity.setSuffix("%")
        self.p_opacity.setPrefix("Opacity ")
        self.p_blur_mode = QComboBox(); self.p_blur_mode.addItems(["pixelate", "blur"]); self.p_blur_mode.setCurrentText(tp["blur_mode"])
        self.p_strength = QSpinBox(); self.p_strength.setRange(2, 60); self.p_strength.setValue(tp["blur_strength"]); self.p_strength.setPrefix("Strength ")
        self.p_brush = QComboBox(); self.p_brush.setMinimumWidth(230); self.p_brush.setIconSize(QSize(84, 20))
        self.p_brush.setToolTip("Brush for the pen and marker tools: pencil, chalk, crayon, airbrush ...")
        self._brush_kind = None
        self.p_ends = QComboBox(); self.p_ends.addItems(["none", "end", "both"]); self.p_ends.setToolTip("Arrow heads (selected line)")
        self.p_ends.setCurrentText("end")
        for lbl, w in (("Color", self.p_color), ("", self.p_brush), ("", self.p_fill), ("", self.p_fill_on), ("", self.p_width), ("", self.p_font),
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
        self.p_brush.activated.connect(self._brush_picked)
        self._refresh_brushes("pen")
        self.add_styles_button(pb)
        self.propbar = pb
        # marquee (area selection) options - only shown while that tool is active
        from .selection import SHAPES
        self.p_sel_shape = QComboBox()
        for key, label in SHAPES:
            self.p_sel_shape.addItem(icon("sel_" + key), tr(label), key)
        self.p_sel_shape.setProperty("i18n_items", True)
        self.p_sel_shape.setToolTip(tr("Shape of the area selection"))
        self.p_sel_shape.setCurrentIndex(max(0, self.p_sel_shape.findData(tp.get("sel_shape", "rect"))))
        self.p_sel_tol = QSpinBox(); self.p_sel_tol.setRange(0, 255); self.p_sel_tol.setValue(int(tp.get("sel_tol", 32)))
        self.p_sel_tol.setPrefix(tr("Tolerance ")); self.p_sel_tol.setToolTip(tr("Magic wand: how much a colour may differ and still be selected"))
        # put the selection options first in the bar so they are never hidden in the overflow menu
        first = pb.actions()[0]
        self.sel_acts = [pb.insertWidget(first, QLabel(" " + tr("Selection") + " ")), pb.insertWidget(first, self.p_sel_shape)]
        self.sel_tol_act = pb.insertWidget(first, self.p_sel_tol)
        self.sel_acts.append(pb.insertSeparator(first))
        # the tool button gets a drop-down arrow with all the shapes too
        self.sel_menu = QMenu(self)
        self.sel_menu_group = QActionGroup(self)
        for key, label in SHAPES:
            a = self.sel_menu.addAction(icon("sel_" + key), tr(label))
            a.setCheckable(True)
            a.setData(key)
            a.setChecked(key == self.p_sel_shape.currentData())
            self.sel_menu_group.addAction(a)
            a.triggered.connect(lambda _=False, k=key: self.p_sel_shape.setCurrentIndex(self.p_sel_shape.findData(k)) if
                                self.p_sel_shape.currentData() != k else self._sel_shape_changed())
        for tb in self.findChildren(QToolBar):
            btn = tb.widgetForAction(self.tool_actions["marquee"])
            if btn is not None:
                btn.setMenu(self.sel_menu)
                btn.setPopupMode(QToolButton.MenuButtonPopup)
        self.p_sel_shape.currentIndexChanged.connect(self._sel_shape_changed)
        self.p_sel_tol.valueChanged.connect(self._sel_tol_changed)
        self._sync_sel_bar(None)

    def _sel_shape_changed(self, _i=0):
        key = self.p_sel_shape.currentData()
        self.tool_props["sel_shape"] = key
        for a in self.sel_menu_group.actions():
            a.setChecked(a.data() == key)
        t = self.cur()
        if t:
            t.scene.finish_lasso(cancel=True)
            t.scene.sel.set_preview(None)
            t.scene.smart_level = 1
            if t.scene.tool != "marquee":
                t.set_tool("marquee")
        self._sync_sel_bar("marquee")

    def _sel_tol_changed(self, v):
        self.tool_props["sel_tol"] = v
        t = self.cur()
        if t and t.scene.tool == "marquee":
            t.scene.rerun_wand(v)

    def _sync_sel_bar(self, tool):
        on = tool == "marquee"
        for a in self.sel_acts:
            a.setVisible(on)
        self.sel_tol_act.setVisible(on and self.p_sel_shape.currentData() == "wand")
        if on:
            from .selection import SHAPE_HINTS
            self.statusBar().showMessage(SHAPE_HINTS.get(self.p_sel_shape.currentData(), ""), 15000)

    def area_action(self, what: str):
        """Copy the selected area / save it as a clip in the Captures panel / open it in a new tab."""
        t = self.cur()
        if not t or not t.has_area():
            return
        img = t.area_image()
        if img.isNull():
            return
        if what == "tab":
            self.new_tab(img, tr("{x} - selection", x=t.title_text))
            return
        QApplication.clipboard().setImage(img)
        if what == "copy":
            self.statusBar().showMessage("Selection copied to the clipboard.", 4000)
            return
        if not self.cfg.get("history.keep"):
            self.statusBar().showMessage("Selection copied. Clips are not saved because the capture history is turned off in Settings.", 6000)
            return
        self._history_add(img, tr("Selection - {x}", x=t.title_text))
        if not self.dock.isVisible():
            self.dock.show()
        self.statusBar().showMessage(f"Selection copied and saved as a clip ({img.width()} x {img.height()} px).", 5000)

    def _refresh_brushes(self, kind, current=None):
        """Fill the brush list for pens or for markers and select the brush in use."""
        if self._brush_kind != kind:
            self._brush_kind = kind
            self.p_brush.blockSignals(True)
            self.p_brush.clear()
            for k in (brushes.MARKER_BRUSHES if kind == "marker" else brushes.PEN_BRUSHES):
                self.p_brush.addItem(brushes.preview_icon(k, kind, max(3, min(12, self.tool_props.get("width", 4))), (84, 20)),
                                     tr(brushes.BRUSHES[k]["label"]), k)
            self.p_brush.blockSignals(False)
        key = current or self.tool_props.get("brush_" + kind) or ("chisel" if kind == "marker" else "pen")
        i = self.p_brush.findData(key)
        self.p_brush.blockSignals(True)
        self.p_brush.setCurrentIndex(max(0, i))
        self.p_brush.blockSignals(False)

    def _brush_picked(self, _i):
        key = self.p_brush.currentData()
        t = self.cur()
        it = t.selected_item() if t else None
        if isinstance(it, PathItem):
            t.apply_props(brush=key)
        else:
            kind = "marker" if self._brush_kind == "marker" else "pen"
            self.tool_props["brush_" + kind] = key

    def _sync_brush(self):
        t = self.cur()
        it = t.selected_item() if t else None
        if isinstance(it, PathItem):
            self._refresh_brushes(it.kind, it.brush())
        elif t is not None and t.scene.tool in ("pen", "marker"):
            self._refresh_brushes(t.scene.tool)

    def _prop(self, key, value):
        self.tool_props[key] = value
        t = self.cur()
        if t:
            t.apply_props(**{key: value})

    def _sync_props_from_selection(self):
        t = self.cur()
        it = t.selected_item() if t else None
        self._sync_brush()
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
        menu.addActions([self.a_region, self.a_window, self.a_element, self.a_active, self.a_full, self.a_free, self.a_scroll,
                         self.a_pin_cap, self.a_colorpick, self.a_ruler, self.a_repeat, self.a_quick, self.a_repeat_quick, self.a_fixed, self.a_ocr_cap])
        sm = menu.addMenu("Saved regions")
        sm.aboutToShow.connect(lambda: self._fill_saved(sm))
        menu.addSeparator()
        menu.addActions([self.a_rec_gif, self.a_rec_mp4, self.a_clip, self.a_clip_new, self.a_rec_pause, self.a_rec_stop, self.a_series])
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
        if name == "stamp":
            self.add_stamp()
            return
        t = self.cur()
        if t:
            t.set_tool(name)
        if name == "crop":
            self.tool_actions["select"].setChecked(True)

    def add_stamp(self):
        t = self.cur()
        if not t:
            return
        from .stamps import StampDialog
        from .items import TextItem
        d = StampDialog(self)
        if d.exec() != QDialog.DialogCode.Accepted or not d.chosen:
            return
        sc = t.scene
        props = sc.props_for("text")
        props["font_size"] = 64
        props["bold"] = False
        props["shadow"] = False
        it = TextItem(props, d.chosen)
        c = t.view.mapToScene(t.view.viewport().rect().center())
        it.setPos(c.x() - 30, c.y() - 40)
        it.setZValue(sc.next_z())
        sc.addItem(it)
        sc.clearSelection()
        it.setSelected(True)
        sc.commit()
        t.set_tool("select")                     # so the next click moves the stamp instead of drawing
        self.tool_actions["select"].setChecked(True)

    def _fill_tokens(self, text: str, counter: int | None = None) -> str:
        import re
        now = datetime.datetime.now()
        title, app = getattr(self.cap, "last_title", ""), getattr(self.cap, "last_app", "")
        clean = lambda s: re.sub(r'[\\/:*?"<>|]+', "_", s).strip(" ._")[:60] or "screenshot"
        vals = {"{date}": now.strftime("%Y-%m-%d"), "{time}": now.strftime("%H-%M-%S"), "{YYYY}": now.strftime("%Y"),
                "{MM}": now.strftime("%m"), "{DD}": now.strftime("%d"), "{hh}": now.strftime("%H"),
                "{mm}": now.strftime("%M"), "{ss}": now.strftime("%S"), "{title}": clean(title), "{app}": clean(re.sub(r"\.exe$", "", app, flags=re.I))}
        for k, v in vals.items():
            text = text.replace(k, v)
        if "{counter}" in text:
            c = counter if counter is not None else int(self.cfg.get("counter") or 0) + 1
            text = text.replace("{counter}", f"{c:03d}")
        return text

    def make_filename(self, ext):
        pattern = self.cfg.get("filename")
        base = self._fill_tokens(pattern)
        if "{counter}" in pattern:
            self.cfg.set("counter", int(self.cfg.get("counter") or 0) + 1)
        folder = self.cfg.get("save_dir")
        sub = self._fill_tokens(self.cfg.get("save_subfolder") or "")
        if sub:
            folder = os.path.join(folder, *[p for p in sub.replace("\\", "/").split("/") if p])
        os.makedirs(folder, exist_ok=True)
        n = 1
        path = os.path.join(folder, base.replace("{n}", "1") + "." + ext)
        while os.path.exists(path):
            n += 1
            path = os.path.join(folder, base.replace("{n}", str(n)) + f"_{n}." + ext) if "{n}" not in base else \
                os.path.join(folder, base.replace("{n}", str(n)) + "." + ext)
        return path

    # ------------------------------------------------------------------ tabs
    def new_tab(self, img: QImage, title=None, path=None, modified=False, tab=None):
        title = title or (os.path.basename(path) if path else f"Capture {self.counter}")
        if not path:
            self.counter += 1
        t = tab if tab is not None else EditorTab(img, title, path, self.tool_props)
        t.scene.sticky = self.cfg.get("sticky_tools")
        t.status.connect(lambda m: self.statusBar().showMessage(m, 5000))
        t.state_changed.connect(lambda tab=t: self._tab_state(tab))
        t.tool_changed.connect(lambda n, tab=t: self._tool_changed(tab, n))
        t.stamp_request.connect(self.add_stamp)
        t.selection_changed.connect(lambda tab=t: tab is self.cur() and self._sync_props_from_selection())
        t.color_picked.connect(self._color_picked)
        t.ocr_area.connect(self._ocr_area)
        t.area_action.connect(self.area_action)
        t.view.menu_request.connect(self.show_canvas_menu)
        t.scene.pos_changed.connect(lambda p, tab=t: self._pos(tab, p))
        t.view.zoom_changed.connect(lambda z, tab=t: tab is self.cur() and self.st_zoom.setText(f"{z * 100:.0f}%"))
        if tab is None and (not path or modified):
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
        if name == "marquee:next":
            if tab is self.cur():
                self.p_sel_shape.setCurrentIndex((self.p_sel_shape.currentIndex() + 1) % self.p_sel_shape.count())
            return
        if tab is self.cur():
            self._sync_brush()
            self._sync_sel_bar(name)
        if tab is self.cur() and name in self.tool_actions and self.tool_actions[name].isCheckable():
            self.tool_actions[name].setChecked(True)

    def _tab_changed(self, *_):
        t = self.cur()
        self.stack.setCurrentIndex(1 if self.tabs.count() else 0)
        if t:
            self.tool_actions.get(t.scene.tool, self.tool_actions["select"]).setChecked(True)
            self._sync_sel_bar(t.scene.tool)
            self.st_zoom.setText(f"{t.view.transform().m11() * 100:.0f}%")
        self._update_actions()
        self._refresh_hint()

    def _update_actions(self):
        t = self.cur()
        has = t is not None
        for a in self.xform_actions:
            a.setEnabled(has)
        for a in (self.a_saveproj, self.a_saveproj_as, self.a_save, self.a_saveas, self.a_copy, self.a_print, self.a_ext, self.a_close, self.a_ocr_img, *self.a_send.values(),
                  self.a_dup, self.a_copyobj, self.a_pasteobj, self.a_insert_pic, self.a_del, self.a_selall, self.a_front, self.a_back, self.a_zin, self.a_zout, self.a_fit, self.a_100):
            a.setEnabled(has)
        for a in self.tool_actions.values():
            a.setEnabled(has)
        self.a_studio_cur.setEnabled(self._studio_source(t))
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
            c = picture_part(tab.scene, QRect(x, y, 1, 1)).pixelColor(0, 0)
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
            if r == QMessageBox.Save:
                ok = self.save_project() if getattr(t, "project_path", None) else self.save_tab()
                if not ok:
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
        try:
            self.handle_capture(img, purpose, desc)
        except Exception as e:  # noqa - an error in a slot would otherwise vanish silently in the exe
            import traceback
            try:
                base = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "SnapStudio")
                os.makedirs(base, exist_ok=True)
                with open(os.path.join(base, "capture.log"), "a", encoding="utf-8") as f:
                    f.write(f"{datetime.datetime.now()} purpose={purpose}\n{traceback.format_exc()}\n")
            except Exception:
                pass
            QMessageBox.warning(self, "SnapStudio", f"Could not finish the capture ({purpose}):\n{e}\n\nDetails: %APPDATA%\\SnapStudio\\capture.log")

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
        files, _ = QFileDialog.getOpenFileNames(self, "Open images", start, imaging.OPEN_FILTER + ";;SnapStudio project (*" + PROJ_EXT + ")")
        for f in files:
            self.open_path(f)

    def open_studio(self, path=None, image=None, title=None):
        """New 'Image Studio' tab. With no picture given, asks for a file."""
        from .studio import StudioTab
        if image is None:
            if not path:
                start = self.cfg.get("last_dir") or self.cfg.get("save_dir") or ""
                path, _ = QFileDialog.getOpenFileName(self, "Image Studio - load a picture", start,
                                                      "Pictures and video (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp "
                                                      + " ".join(f"*.{e}" for e in ve.VIDEO_EXTS if e != "gif") + ");;" + imaging.OPEN_FILTER)
                if not path:
                    return None
            if ve.is_video(path) and not path.lower().endswith(".gif"):       # the same adjustments, in the video editor
                vt = self.open_video(path)
                if vt is not None:
                    vt.show_adjust(True)
                return vt
            image = QImage(path)
            if image.isNull():
                QMessageBox.warning(self, "Image Studio", f"Could not open the picture:\n{path}")
                return None
            self.cfg.set("last_dir", os.path.dirname(path))
        title = title or ("Studio: " + (os.path.basename(path) if path else f"{self.counter}"))
        t = StudioTab(image, title, path, self.tool_props, self)
        self.new_tab(None, title, None, tab=t)
        self.show_front()
        return t

    @staticmethod
    def _studio_source(t) -> bool:
        """True if the tab holds a picture that can be sent to Image Studio (not a video, not already a studio tab)."""
        return t is not None and not getattr(t, "is_video", False) and not getattr(t, "is_studio", False)

    def studio_quick(self):
        """Button at the top right / Ctrl+I: the picture or video in the current tab, otherwise ask for a file."""
        t = self.cur()
        if getattr(t, "is_video", False):
            return t.show_adjust(not t.adjust_visible())
        return self.studio_from_current() if self._studio_source(self.cur()) else self.open_studio()

    def studio_from_clipboard(self):
        img = QApplication.clipboard().image()
        if img.isNull():
            self.statusBar().showMessage("No image on the clipboard.", 4000)
            return None
        return self.open_studio(image=img, title="Studio: " + tr("Clipboard"))

    def _tab_menu(self, pos):
        i = self.tabs.tabBar().tabAt(pos)
        if i < 0:
            return
        self.tabs.setCurrentIndex(i)
        m = QMenu(self)
        m.addActions([self.a_studio_cur, self.a_save, self.a_copy])
        m.addSeparator()
        m.addAction(self.a_close)
        m.exec(self.tabs.tabBar().mapToGlobal(pos))

    def studio_from_current(self):
        t = self.cur()
        if not self._studio_source(t):
            return None
        return self.open_studio(image=t.export_image(), title="Studio: " + t.title_text)

    def open_video_dialog(self):
        start = self.cfg.get("last_dir") or self.cfg.get("save_dir")
        f, _ = QFileDialog.getOpenFileName(self, "Open video", start, ve.VIDEO_FILTER + ";;All files (*)")
        if f:
            self.open_video(f)

    def open_video(self, path: str):
        for i in range(self.tabs.count()):
            tb = self.tabs.widget(i)
            if getattr(tb, "is_video", False) and os.path.normcase(tb.path) == os.path.normcase(path):
                self.tabs.setCurrentIndex(i)
                self.show_front()
                return tb
        from .videoedit import VideoTab
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            vt = VideoTab(path, self.tool_props)
        except Exception as e:  # noqa
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Open video", f"Could not open the video:\n{path}\n\n{e}")
            return None
        QApplication.restoreOverrideCursor()
        vt.scene.sticky = self.cfg.get("sticky_tools")
        vt.exported.connect(lambda out: self._video_exported(out))
        self.cfg.set("last_dir", os.path.dirname(path))
        self.cfg.add_recent(path)
        self.new_tab(None, os.path.basename(path), path, tab=vt)
        vt.main = self
        i18n.retranslate(vt)                       # built while the window is already open
        self.show_front()
        return vt

    def _video_exported(self, out):
        self._notify("Video exported", os.path.basename(out))

    def open_path(self, path: str):
        if path.lower().endswith(PROJ_EXT):
            self.open_project(path)
            return
        if ve.is_video(path) and not path.lower().endswith(".gif"):
            self.open_video(path)
            return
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
        if getattr(t, "is_video", False):
            return t.export_dialog()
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
            if d.exec() != QDialog.DialogCode.Accepted:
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
        if t and t.has_area():
            self.area_action("clip")
            return
        if t:
            QApplication.clipboard().setImage(t.export_image())
            self.statusBar().showMessage("Image copied to the clipboard.", 3000)

    def send_to(self, target):
        t = self.cur()
        if not t:
            return
        from . import sendto
        self.statusBar().showMessage("Sending...", 2000)
        ok, msg = sendto.send(target, t.export_image(), t.title_text)
        if ok:
            self.statusBar().showMessage("Sent to " + target.capitalize() + ".", 4000)
        else:
            QMessageBox.warning(self, "Send to", msg)

    def combine_images(self):
        from .combine import CombineDialog
        d = CombineDialog(self)
        if d.exec() and d.result_image is not None and not d.result_image.isNull():
            self.new_tab(d.result_image, "Combined", None, True)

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
        if t and getattr(t, "is_video", False):
            self.statusBar().showMessage("Image operations are not available for video tabs.", 5000)
            return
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

    def op_enhance(self):
        t = self.cur()
        if not t:
            return
        if getattr(t, "is_video", False):
            self.statusBar().showMessage("Image operations are not available for video tabs.", 5000)
            return
        from .enhance_ui import run
        run(t, self.cfg, self)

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

    def op_straighten(self):
        t = self.cur()
        if t and getattr(t, "is_video", False):
            self.statusBar().showMessage("Image operations are not available for video tabs.", 5000)
        elif t:
            from .studio_tools import run_straighten
            run_straighten(t, self)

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

    def show_help(self, topic: str = "start"):
        from .help_ui import show_help
        show_help(self, topic)

    def open_settings(self, tab: str | None = None):
        d = SettingsDialog(self.cfg, self)
        if tab:
            d.show_tab(tab)
        if d.exec():
            d.apply()
            self.cfg.save()
            lang = self.cfg.get("language") or i18n.language()
            if lang != i18n.language():
                i18n.set_language(lang)
                i18n.retranslate_all()
            apply_theme(QApplication.instance(), self.cfg.get("theme"), self.cfg.get("accent"))
            self.retheme()
            self.restart_hotkeys()
            editor.SNAP["on"] = bool(self.cfg.get("snap_shapes"))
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
