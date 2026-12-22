"""Feature handlers for MainWindow: history sidebar, quick mode, recording, series, mask, translate, share ..."""
import datetime
import os
import tempfile

from PySide6.QtCore import QRect, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QImage
from PySide6.QtWidgets import (QApplication, QFileDialog, QInputDialog, QMenu, QMessageBox, QToolButton)

from . import effects, imaging, mask, ocr, share, translate, winapi
from .capture import phys_rect_to_logical
from .dialogs import OcrDialog
from .i18n import tr
from .dialogs_extra import (MaskDialog, MergeDialog, RegionsDialog, SeriesDialog, TextToImageDialog, merge_images)
from .history import HistoryDock, HistoryStore, TextIndexer
from .jobs import Job
from .recorder import Recorder
from .series import ClipSeries, SeriesCapturer
from .widgets import AreaFrame, RecordBar, Toast

PURPOSES = {
    "region": ("region", "edit"), "quick_region": ("region", "quick"), "fullscreen": ("fullscreen", "edit"),
    "active_window": ("active_window", "edit"), "window": ("window", "edit"),
    "element": ("element", "edit"), "colorpick": ("colorpick", "edit"), "ruler": ("ruler", "edit"), "pin": ("region", "pin"), "freehand": ("freehand", "edit"),
    "scroll": ("scroll", "edit"), "repeat": ("repeat", "edit"), "quick_repeat": ("repeat", "quick"),
    "fixed": ("fixed", "edit"), "ocr": ("region", "ocr"), "table": ("region", "table"),
    "list": ("region", "list"),
}
STYLE_KEYS = ("color", "fill", "fill_on", "width", "font_size", "bold", "shadow", "opacity", "blur_mode", "blur_strength")


class FeaturesMixin:
    _area_frame = None
    # ------------------------------------------------------------------ setup
    def init_features(self):
        self.history = HistoryStore()
        self.indexer = TextIndexer(self.history, self.cfg, self)
        self.indexer.indexed.connect(self._indexed)
        self.dock = HistoryDock(self.history, self)
        self.addDockWidget(Qt.RightDockWidgetArea, self.dock)
        self.dock.open_requested.connect(self.open_history)
        self.dock.copy_requested.connect(self.history_copy)
        self.dock.ocr_requested.connect(self.history_ocr)
        self.dock.studio_requested.connect(self.history_studio)
        self.dock.insert_requested.connect(self.history_insert)
        self.dock.paste_requested.connect(lambda: self.paste_into())
        self.dock.paste_targets = self._paste_targets
        self.dock.can_paste = self.can_paste_into
        self.dock.save_requested.connect(self.history_save)
        self.dock.merge_requested.connect(self.history_merge)
        self.dock.slideshow_requested.connect(self.history_slideshow)
        self.dock.index_all_requested.connect(self.history_index_all)
        self._dock_timer = QTimer(self)
        self._dock_timer.setSingleShot(True)
        self._dock_timer.timeout.connect(self.dock.refresh)
        self.series = None
        self.recorder = None
        self._rec_bar = None
        self._rec_first = None
        self._pending_fmt = None
        self._pick_cb = None
        self._toast = None
        self._jobs = []
        self.cap.rect_picked.connect(self._on_rect_picked)
        self._menu("View").addSeparator()
        self._menu("View").addAction(self.dock.toggleViewAction())
        self.dock.toggleViewAction().setText("Captures sidebar")

    def _menu(self, title):
        for a in self.menuBar().actions():
            if a.text().replace("&", "") == title:
                return a.menu()

    def build_feature_actions(self):
        A = self._act
        self.a_table = A("Region to table (paste as table)", lambda: self.start_capture("region", "table"))
        self.a_list = A("Region to bullet list", lambda: self.start_capture("region", "list"))
        self.a_quick = A("Quick region (no editor)", lambda: self.start_capture("region", "quick"), "", "region",
                         "Select a region; it goes straight to the clipboard and a file")
        self.a_repeat_quick = A("Quick repeat last region", lambda: self.start_capture("repeat", "quick"))
        self.a_fixed = A("Fixed-size area...", lambda: self.start_capture("fixed"))
        self.a_regions = A("Manage saved regions...", self.manage_regions)
        self.a_rec_gif = A("Record region as GIF", lambda: self.toggle_record("gif"))
        self.a_rec_mp4 = A("Record region as MP4", lambda: self.toggle_record("mp4"))
        self.a_rec_stop = A("Stop recording", lambda: self.recorder and self.recorder.stop())
        self.a_clip = A("Quick video clip (no editor)", self.quick_clip,
                        tip="Records a short MP4 clip of the same area as last time and saves it - nothing is opened")
        self.a_clip_new = A("Quick video clip - choose a new area", lambda: self.quick_clip(True))
        self.a_rec_pause = A("Pause / resume recording", lambda: self.recorder and self.recorder.toggle_pause(),
                             tip="Pause the recording and carry on later with the same recording area; the pause is not in the video")
        self.a_series = A("Start / stop automatic series...", self.toggle_series)
        self.a_mask = A("Auto-mask sensitive text...", lambda: self.run_mask())
        self.a_translate = A("Translate text in image (overlay)...", self.translate_image)
        self.a_t2i = A("Text to image...", self.text_to_image)
        self.a_effects = A("Apply effects / watermark now", self.apply_effects_now)
        self.a_sh_copy = A("Copy file to clipboard (paste into mail/chat)", self.share_copy_file)
        self.a_sh_up = A("Upload and copy link", self.share_upload)
        self.a_sh_mail = A("E-mail...", self.share_mail)

    def add_feature_menus(self):
        m = self._menu("Capture")
        m.addSeparator()
        m.addActions([self.a_quick, self.a_repeat_quick, self.a_fixed])
        self.saved_menu = m.addMenu("Saved regions")
        self.saved_menu.aboutToShow.connect(lambda: self._fill_saved(self.saved_menu))
        m.addAction(self.a_regions)
        m.addSeparator()
        m.addActions([self.a_rec_gif, self.a_rec_mp4, self.a_clip, self.a_clip_new, self.a_rec_pause, self.a_rec_stop, self.a_series])
        m = self._menu("Image")
        m.addSeparator()
        m.addActions([self.a_mask, self.a_translate, self.a_effects])
        m = self._menu("File")
        sh = QMenu("Share", m)
        sh.addActions([self.a_sh_copy, self.a_sh_up, self.a_sh_mail])
        m.insertMenu(self.a_close, sh)
        m.insertAction(self.a_close, self.a_t2i)
        m.insertSeparator(self.a_close)
        self._menu("OCR").addActions([self.a_translate, self.a_table, self.a_list])

    def _fill_saved(self, menu: QMenu):
        menu.clear()
        for r in self.cfg.get("regions", []):
            a = menu.addAction(f'{r["name"]}  ({r["w"]}x{r["h"]})')
            a.triggered.connect(lambda _=False, rr=r: self.start_capture("saved:" + rr["name"], "quick" if rr.get("quick", True) else "edit"))
        if menu.isEmpty():
            menu.addAction("(none - add under Manage saved regions)").setEnabled(False)

    def add_styles_button(self, toolbar):
        btn = QToolButton()
        btn.setText("Styles")
        btn.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(btn)
        menu.aboutToShow.connect(lambda: self._fill_styles(menu))
        btn.setMenu(menu)
        toolbar.addSeparator()
        toolbar.addWidget(btn)

    def _fill_styles(self, menu: QMenu):
        menu.clear()
        styles = self.cfg.get("styles", {})
        for name, props in styles.items():
            menu.addAction(name, lambda p=props: self.apply_style(p))
        menu.addSeparator()
        menu.addAction("Save current look as style...", self.save_style)
        dm = menu.addMenu("Delete style")
        for name in styles:
            dm.addAction(name, lambda n=name: (self.cfg.get("styles").pop(n, None), self.cfg.save()))

    def apply_style(self, props: dict):
        self.tool_props.update(props)
        self._set_prop_widgets(self.tool_props)
        t = self.cur()
        if t:
            t.apply_props(**props)

    def _set_prop_widgets(self, pr):
        for w, key, kind in ((self.p_color, "color", "c"), (self.p_fill, "fill", "c"), (self.p_fill_on, "fill_on", "b"),
                             (self.p_width, "width", "v"), (self.p_font, "font_size", "v"), (self.p_bold, "bold", "b"),
                             (self.p_shadow, "shadow", "b"), (self.p_opacity, "opacity", "v"),
                             (self.p_blur_mode, "blur_mode", "t"), (self.p_strength, "blur_strength", "v")):
            if key not in pr:
                continue
            w.blockSignals(True)
            {"c": lambda: w.set_color(pr[key]), "b": lambda: w.setChecked(bool(pr[key])),
             "v": lambda: w.setValue(int(pr[key])), "t": lambda: w.setCurrentText(pr[key])}[kind]()
            w.blockSignals(False)

    def save_style(self):
        name, ok = QInputDialog.getText(self, "Save style", "Name:")
        if ok and name.strip():
            self.cfg.get("styles")[name.strip()] = {k: self.tool_props[k] for k in STYLE_KEYS if k in self.tool_props}
            self.cfg.save()

    # ------------------------------------------------------------------ hotkeys
    def hotkey_map(self) -> dict:
        m = dict(self.cfg.get("hotkeys"))
        for r in self.cfg.get("regions", []):
            if r.get("hotkey"):
                m["saved:" + r["name"]] = r["hotkey"]
        return m

    def dispatch_hotkey(self, name):
        if name == "record":
            self.toggle_record()
        elif name == "clip":
            self.quick_clip()
        elif name == "record_pause":
            if self.recorder is not None and self.recorder.active:
                self.recorder.toggle_pause()
        elif name == "series":
            self.toggle_series()
        elif name.startswith("saved:"):
            reg = next((r for r in self.cfg.get("regions", []) if r["name"] == name[6:]), None)
            self.start_capture(name, "quick" if (reg or {}).get("quick", True) else "edit")
        elif name in PURPOSES:
            self.start_capture(*PURPOSES[name])

    # ------------------------------------------------------------------ captured image handling
    def pin_image(self, img: QImage, title: str = ""):
        from .pin import PinWindow
        w = PinWindow(img, title)
        w.edit_requested.connect(lambda im: (self._open_capture_tab(im, "Pinned", None, None), self.show_front()))
        w.show()
        w.raise_()
        w.activateWindow()
        self._notify("Pinned to the screen", "Drag it, scroll to zoom, Ctrl+scroll for transparency, double-click to close.")

    def pin_current(self):
        t = self.cur()
        if t:
            self.pin_image(t.export_image(), getattr(t, "title_text", ""))

    def handle_capture(self, img: QImage, purpose: str, desc: str):
        if img is None or img.isNull():
            return
        if purpose == "ocr":
            self._ocr_flow(img)
            return
        if purpose in ("table", "list"):
            self._table_flow(img, purpose)
            return
        if purpose == "pin":
            self.pin_image(img, desc)
            return
        img = effects.apply_auto(img, self.cfg)
        entry = self._history_add(img, desc)
        tab = None
        if purpose == "quick":
            self._quick(img, desc, entry)
        else:
            ac = self.cfg.get("after_capture")
            msgs, saved = [], None
            if ac["clipboard"]:
                QApplication.clipboard().setImage(img)
                msgs.append("copied")
            if ac["autosave"]:
                saved = self.make_filename(self.cfg.get("format"))
                try:
                    imaging.save_image(img, saved, quality=self.cfg.get("jpeg_quality"))
                    msgs.append("saved " + os.path.basename(saved))
                except Exception as e:  # noqa
                    msgs.append(f"save failed: {e}")
            if ac["editor"]:
                tab = self._open_capture_tab(img, desc, saved, entry)
                self.show_front()
            self._notify(f"{desc} captured", f"{img.width()} x {img.height()}" + (" - " + ", ".join(msgs) if msgs else ""))
        if tab is not None and self.cfg.get("mask.auto"):
            self.run_mask(tab, silent=True)

    def _table_flow(self, img, kind):
        self.statusBar().showMessage("Reading the table..." if kind == "table" else "Reading the list...", 0)
        oc = self.cfg.get("ocr")

        def work():
            return ocr.recognize(img, oc["engine"], oc["lang"], oc["tesseract_path"], oc["upscale"])

        def done(res):
            QApplication.clipboard().setMimeData(ocr.clipboard_mime(kind, res))
            n = len(ocr.words_to_table(res.words)) if kind == "table" else len(res.lines)
            self._notify("Copied as " + ("table" if kind == "table" else "list"),
                         f"{n} rows - paste into Excel, Word or PowerPoint." if n else "No text found.")

        self._run_job(work, (), done)

    def _open_capture_tab(self, img, desc, saved, entry):
        t = self.new_tab(img, f"{desc} {self.counter}")
        t.history_id = entry["id"] if entry else None
        if saved:
            t.path = saved
            t.title_text = os.path.basename(saved)
            t.mark_saved(saved)
        return t

    def _quick(self, img, desc, entry):
        q = self.cfg.get("quick")
        msgs, saved = [], None
        if q["clipboard"]:
            QApplication.clipboard().setImage(img)
            msgs.append("copied")
        if q["save"]:
            saved = self.make_filename(self.cfg.get("format"))
            try:
                imaging.save_image(img, saved, quality=self.cfg.get("jpeg_quality"))
                msgs.append("saved " + os.path.basename(saved))
            except Exception as e:  # noqa
                msgs.append(f"save failed: {e}")
        text = f"{img.width()} x {img.height()}" + (" - " + ", ".join(msgs) if msgs else "")
        if q["toast"]:
            if self._toast is not None:
                try:
                    self._toast.close()
                except RuntimeError:
                    pass
            self._toast = Toast(img, f"{desc} captured", text)
            self._toast.clicked.connect(lambda: (self._open_capture_tab(img, desc, saved, entry), self.show_front()))
            self._toast.show()
        else:
            self.statusBar().showMessage(f"{desc}: {text}", 5000)

    # ------------------------------------------------------------------ history sidebar
    def _history_add(self, img, desc, kind="image", out="", folder=""):
        if not self.cfg.get("history.keep"):
            return None
        e = self.history.add(img, desc, kind, out, folder)
        self.history.prune(self.cfg.get("history.max"))
        self.dock.refresh()
        if kind == "image" and self.cfg.get("history.index_text"):
            self.indexer.enqueue(e["id"])
        return e

    def _indexed(self, eid, text):
        self.history.set_text(eid, text)
        self._dock_timer.start(1200)

    def open_history(self, eid):
        e = self.history.get(eid)
        if not e:
            return
        if e.get("kind") == "video" and e.get("out") and os.path.exists(e["out"]):
            from . import videoengine as ve
            if ve.ffmpeg_exe():
                self.open_video(e["out"])
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(e["out"]))
            return
        for i in range(self.tabs.count()):
            if getattr(self.tabs.widget(i), "history_id", None) == eid:
                self.tabs.setCurrentIndex(i)
                self.show_front()
                return
        t = self.new_tab(self.history.image(e), e["desc"])
        t.history_id = eid
        self.show_front()

    def history_copy(self, eid):
        e = self.history.get(eid)
        if e:
            QApplication.clipboard().setImage(self.history.image(e))

    def _paste_targets(self) -> list:
        cur = self.cur()
        tabs = [self.tabs.widget(i) for i in range(self.tabs.count())]
        tabs.sort(key=lambda t: t is not cur)
        return [(t.title_text, t) for t in tabs if hasattr(t, "paste_pictures")]

    def history_insert(self, ids, tab=None):
        """Clips from the panel as objects in an open picture."""
        self.insert_pictures([self.history.image(e) for e in map(self.history.get, ids) if e], tab)

    def history_studio(self, eid):
        e = self.history.get(eid)
        if e:
            self.open_studio(image=self.history.image(e), title="Studio: " + e["desc"])

    def history_ocr(self, eid):
        e = self.history.get(eid)
        if e:
            OcrDialog(self.history.image(e), self.cfg, self, auto_copy=self.cfg.get("ocr.copy_result")).exec()

    def history_index_all(self):
        n = 0
        for e in self.history.entries:
            if e.get("kind") == "image" and not e.get("indexed"):
                self.indexer.enqueue(e["id"])
                n += 1
        self.statusBar().showMessage(f"Reading text in {n} captures in the background...", 5000)

    def history_merge(self, ids):
        imgs = [self.history.image(self.history.get(i)) for i in ids if self.history.get(i)]
        if len(imgs) < 2:
            self.statusBar().showMessage("Select two or more captures to merge.", 4000)
            return
        d = MergeDialog(self)
        if d.exec():
            out = merge_images(imgs, d.dir.currentData(), d.gap.value(), d.bg.color, d.fit.isChecked())
            self.new_tab(out, "Merged")
            self.show_front()

    def history_slideshow(self, ids):
        imgs = [self.history.image(self.history.get(i)) for i in ids if self.history.get(i)]
        self.slideshow(imgs)

    def slideshow(self, images=None):
        from .slideshow import SlideshowDialog
        d = SlideshowDialog(self, images)
        if d.exec() and getattr(d, "result_path", None):
            self._notify("Video created", d.result_path)
            if QMessageBox.question(self, "SnapStudio", "Open the video in the video editor?") == QMessageBox.Yes:
                self.open_video(d.result_path)

    def history_save(self, ids):
        es = [self.history.get(i) for i in ids if self.history.get(i)]
        if not es:
            return
        if len(es) == 1:
            path, _ = QFileDialog.getSaveFileName(self, "Save image", self.make_filename(self.cfg.get("format")), imaging.save_filter())
            if path:
                imaging.save_image(self.history.image(es[0]), path, quality=self.cfg.get("jpeg_quality"))
            return
        folder = QFileDialog.getExistingDirectory(self, "Save all selected to folder", self.cfg.get("save_dir"))
        if not folder:
            return
        ext = self.cfg.get("format")
        for n, e in enumerate(es, 1):
            stamp = e["time"].replace(":", "-").replace("T", "_")
            imaging.save_image(self.history.image(e), os.path.join(folder, f"{stamp}_{n}.{ext}"), quality=self.cfg.get("jpeg_quality"))
        self.statusBar().showMessage(f"Saved {len(es)} images to {folder}", 5000)

    # ------------------------------------------------------------------ region picking / saved regions
    def _pick_rect(self, cb):
        if self.cap.busy:
            return
        self._pick_cb = cb
        self._was_visible = False
        self.hide()
        self.cap.capture("region", "pick", 250)

    def _on_rect_picked(self, rect):
        cb, self._pick_cb = self._pick_cb, None
        if cb:
            cb(rect)

    def manage_regions(self):
        d = RegionsDialog(self.cfg, self._pick_rect, self)
        if d.exec():
            d.apply()
            self.restart_hotkeys()

    # ------------------------------------------------------------------ recording
    def toggle_record(self, fmt=None, seconds=None):
        if self.recorder is not None and self.recorder.active:
            self.recorder.stop()
            return
        self._pending_fmt = fmt
        self._pending_secs = seconds
        self._pick_rect(self._begin_record)

    def quick_clip(self, new_area=False):
        """Hotkey: records a clip of N seconds (Settings > Recording) of the same area as last time and saves it.
        Nothing is opened - the editor is not loaded."""
        if self.recorder is not None and self.recorder.active:
            self.recorder.stop()
            return
        self._pending_fmt = "mp4"
        self._pending_secs = float(self.cfg.get("record.clip_seconds") or 10)
        last = getattr(self, "_last_clip_rect", None)
        if last is not None and not new_area:
            self._begin_record(QRect(last))
        else:
            self._pick_rect(self._begin_record)

    def _begin_record(self, rect: QRect):
        rc = self.cfg.get("record")
        fmt = self._pending_fmt or rc["format"]
        secs = getattr(self, "_pending_secs", None)
        self._pending_secs = None
        if secs:
            self._last_clip_rect = QRect(rect)
        path = self.make_filename("mp4" if fmt == "mp4" else "gif")
        rec = Recorder(rect, path, fmt, rc["fps"], secs or (rc["max_seconds"] if fmt == "gif" else rc.get("max_seconds_mp4", 0)), rc["gif_width"], self, opts=rc)
        rec.finished.connect(self._rec_done)
        rec.tick.connect(self._rec_tick)
        try:
            self._rec_first = rec.first_frame()
        except Exception:
            self._rec_first = None
        geo, lrect = phys_rect_to_logical(rect)
        if not rec.start():
            return
        self.recorder = rec
        if geo is not None:
            self._rec_bar = RecordBar(lrect, geo)
            self._rec_bar.stop_clicked.connect(rec.stop)
            self._rec_bar.pause_clicked.connect(rec.toggle_pause)
            rec.paused_changed.connect(self._rec_bar.set_paused)
            rec.stopping.connect(self._rec_bar.set_saving)
            if self._rec_bar.visible_ok:
                self._rec_bar.show()
        if geo is not None and self.cfg.get("record.show_frame"):
            adj = bool(self.cfg.get("record.frame_adjust"))
            self._show_frame(lrect, "#d32f3f", adj)
            if adj and self._area_frame is not None:
                k = rec.rect.width() / max(1, lrect.width())               # physical pixels per logical pixel
                p0, l0 = QRect(rec.rect), QRect(lrect)

                def _moved(lr, rec=rec, k=k, p0=p0, l0=l0):
                    rec.set_rect(QRect(int(round(p0.x() + (lr.x() - l0.x()) * k)), int(round(p0.y() + (lr.y() - l0.y()) * k)),
                                       int(round(lr.width() * k)), int(round(lr.height() * k))))
                self._area_frame.rect_changed.connect(_moved)
            rec.paused_changed.connect(lambda pz: self._area_frame and self._area_frame.set_color("#ff9800" if pz else "#d32f3f"))
        self.tray.setToolTip("Recording... press the hotkey again or use the tray menu to stop")
        self._notify("Recording started", "Press the record hotkey again, or use the tray menu, to stop.")

    def _rec_tick(self, t):
        if self._rec_bar is not None:
            self._rec_bar.set_time(t)

    def _show_frame(self, lrect, color, adjustable=False):
        self._hide_frame()
        try:
            self._area_frame = AreaFrame(lrect, color, adjustable)
            self._area_frame.show()
        except Exception:
            self._area_frame = None

    def _hide_frame(self):
        if self._area_frame is not None:
            self._area_frame.close()
            self._area_frame = None

    def _rec_done(self, path, msg):
        self._hide_frame()
        if self._rec_bar is not None:
            self._rec_bar.close()
            self._rec_bar = None
        self.tray.setToolTip("SnapStudio")
        if not path:
            self._notify("Recording failed", msg)
            return
        thumb = self._rec_first if self._rec_first is not None else QImage(160, 100, QImage.Format_RGB32)
        self._history_add(thumb, os.path.basename(path), "video", path)
        self._toast = Toast(thumb, "Recording saved", os.path.basename(path) + "<br>" + msg)
        self._toast.clicked.connect(lambda p=path: self.open_video(p))
        self._toast.show()

    # ------------------------------------------------------------------ automatic series
    def toggle_series(self):
        if self.series is not None and self.series.running():
            self.series.stop()
            return
        d = SeriesDialog(self.cfg, self)
        if not d.exec():
            return
        d.apply()
        src = self.cfg.get("series.source")
        if src == "pick":
            self._pick_rect(self._start_series)
        elif src == "full":
            self._start_series(None)
        elif src.startswith("saved:"):
            reg = next((r for r in self.cfg.get("regions", []) if r["name"] == src[6:]), None)
            self._start_series(QRect(reg["x"], reg["y"], reg["w"], reg["h"]) if reg else None)
        else:
            if self.cap.last_rect is None:
                self._pick_rect(self._start_series)
            else:
                self._start_series(QRect(self.cap.last_rect))

    def _series_to_history(self, folder, path, n, video=False):
        """Every picture / clip of an automatic series goes into its own folder in the side panel."""
        try:
            if video:
                from . import videoengine as ve
                info = ve.probe(path)
                img = ve.read_frame(info, 0.0) if info else None
                if img is None or img.isNull():
                    img = QImage(160, 100, QImage.Format_RGB32)
                self._history_add(img, os.path.basename(path), "video", path, folder)
            else:
                img = QImage(path)
                if not img.isNull():
                    self._history_add(img, os.path.basename(path), "image", path, folder)
        except Exception:
            pass

    def _start_series(self, rect):
        import datetime
        sc = self.cfg.get("series")
        sfolder = f"{tr('Series')} {datetime.datetime.now():%Y-%m-%d %H:%M}"
        if rect is not None and self.cfg.get("record.show_frame"):
            _g, _lr = phys_rect_to_logical(rect)
            if _g is not None:
                self._show_frame(_lr, "#2e9d6a")
        folder = sc["folder"] or os.path.join(self.cfg.get("save_dir"), "Series")
        if sc.get("mode") == "clips":
            self.series = ClipSeries(rect, sc["interval"], sc.get("clip_seconds", 5), folder, self.cfg.get("record"), sc["max"], self)
            self.series.saved.connect(lambda p, n: self._series_to_history(sfolder, p, n, True))
            self.series.saved.connect(lambda p, n: (self.statusBar().showMessage(f"Series: {n} clips ({os.path.basename(p)})", 4000),
                                                    self.tray.setToolTip(f"Series running: {n} clips")))
            self.series.finished.connect(lambda m: (self.tray.setToolTip("SnapStudio"), self._notify("Series", m + f"\n{folder}")))
            self.series.saved.connect(lambda *_: self._area_frame and self._area_frame.flash())
            self.series.finished.connect(lambda *_: self._hide_frame())
            self.series.start()
            self._notify("Series started", f"A {sc.get('clip_seconds', 5):g} s clip every {sc['interval']:g} s to {folder}. Use the series hotkey or tray menu to stop.")
            return
        self.series = SeriesCapturer(rect, sc["interval"], folder, self.cfg.get("format"), self.cfg.get("jpeg_quality"),
                                     sc["on_change"], sc["threshold"], sc["max"], self)
        self.series.saved.connect(lambda p, n: self._series_to_history(sfolder, p, n))
        self.series.saved.connect(lambda p, n: (self.statusBar().showMessage(f"Series: {n} images ({os.path.basename(p)})", 4000),
                                                self.tray.setToolTip(f"Series running: {n} images")))
        self.series.finished.connect(lambda m: (self.tray.setToolTip("SnapStudio"), self._notify("Series", m + f"\n{folder}")))
        self.series.saved.connect(lambda *_: self._area_frame and self._area_frame.flash())
        self.series.finished.connect(lambda *_: self._hide_frame())
        self.series.start()
        self._notify("Series started", f"Saving to {folder}. Use the series hotkey or tray menu to stop.")

    # ------------------------------------------------------------------ mask / translate / text to image / effects
    def _run_job(self, fn, args, done, err=None):
        j = Job(fn, *args, parent=self)
        self._jobs.append(j)

        def cleanup():
            if j in self._jobs:
                self._jobs.remove(j)
        j.done.connect(lambda r: (done(r), cleanup()))
        j.error.connect(lambda m: ((err or (lambda mm: self._notify("Error", mm.splitlines()[0] if mm else "failed")))(m), cleanup()))
        j.start()

    def run_mask(self, tab=None, silent=False):
        tab = tab or self.cur()
        if not tab:
            return
        if silent:
            kinds, custom, style = self.cfg.get("mask.kinds"), [l for l in (self.cfg.get("mask.custom") or "").splitlines() if l.strip()], self.cfg.get("mask.mode")
        else:
            d = MaskDialog(self.cfg, self)
            if not d.exec():
                return
            kinds, custom, style = d.values()
        img = tab.scene.picture().copy()
        self.statusBar().showMessage("Looking for sensitive text...", 0)

        def work():
            res = ocr.recognize(img, self.cfg.get("ocr.engine"), self.cfg.get("ocr.lang"), self.cfg.get("ocr.tesseract_path"), self.cfg.get("ocr.upscale"))
            return mask.find_sensitive(res, kinds, custom)

        def done(hits):
            if style == "redact":
                tab.add_rect_items([r for _, r in hits], "redact", {"color": "#000000"})
            else:
                tab.add_rect_items([r for _, r in hits], "blur", {"blur_mode": style, "blur_strength": 14})
            self.statusBar().showMessage(f"Masked {len(hits)} item(s)." if hits else "Nothing sensitive found.", 6000)

        self._run_job(work, (), done)

    def translate_image(self):
        tab = self.cur()
        if not tab:
            return
        img = tab.scene.picture().copy()
        tc = self.cfg.get("translate")
        self.statusBar().showMessage("Reading and translating text...", 0)

        def work():
            res = ocr.recognize(img, self.cfg.get("ocr.engine"), self.cfg.get("ocr.lang"), self.cfg.get("ocr.tesseract_path"), self.cfg.get("ocr.upscale"))
            texts = [t for t, _ in res.lines]
            out = translate.translate_many(texts, tc["target"], "auto", tc["provider"], tc["url"], tc["key"])
            return [(r, o) for (t, r), o in zip(res.lines, out)]

        def done(lines):
            tab.add_translation_overlays(lines)
            self.statusBar().showMessage(f"Translated {len(lines)} line(s).", 6000)

        self._run_job(work, (), done)

    def text_to_image(self):
        d = TextToImageDialog("", self)
        if d.exec():
            self.new_tab(d.render(), "Text image")
            self.show_front()

    def apply_effects_now(self):
        e = dict(self.cfg.get("effects"))
        if not effects.any_enabled(e):
            QMessageBox.information(self, "Effects", "Turn on a watermark, border, rounded corners or shadow in Settings > Effects first.")
            return
        self.op(lambda im: effects.apply_pil(im, e), "Effects applied", True)

    # ------------------------------------------------------------------ share
    def _tmp_png(self, tab):
        if tab.path and not tab.modified and tab.path.lower().endswith(".png"):
            return tab.path
        p = os.path.join(tempfile.gettempdir(), f"snapstudio_{datetime.datetime.now():%H%M%S}.png")
        tab.export_image().save(p, "PNG")
        return p

    def share_copy_file(self):
        t = self.cur()
        if t:
            share.copy_file(self._tmp_png(t), t.export_image())
            self.statusBar().showMessage("File copied - paste it into an e-mail or chat.", 4000)

    def share_upload(self):
        t = self.cur()
        if not t:
            return
        p = self._tmp_png(t)
        s = dict(self.cfg.get("share"))
        self.statusBar().showMessage("Uploading...", 0)
        self._run_job(share.upload_http, (p, s), lambda link: (QApplication.clipboard().setText(link),
                                                                self._notify("Uploaded", f"Link copied: {link}")))

    def share_mail(self):
        t = self.cur()
        if not t:
            return
        p = self._tmp_png(t)
        share.copy_file(p, t.export_image())
        share.mail(f"Screenshot: {t.title_text}", "The screenshot is on your clipboard - paste it here (Ctrl+V).\n\nFile: " + p)
