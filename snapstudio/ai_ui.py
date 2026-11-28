"""Gemini AI features in the editor: ask questions, create images, edit images, AI edit plans for image/video."""
import hashlib
import os
import subprocess
import tempfile

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QSpinBox, QTextBrowser, QToolButton, QVBoxLayout, QWidget)

from . import gemini as gm
from . import videoengine as ve
from .i18n import language, tr
from .icons import icon
from .items import BubbleItem, LineItem, RectItem, TextItem
from .jobs import Job

LANG_NAMES = {"en": "English", "sv": "Swedish"}
_UPLOADS: dict = {}          # (path, mtime, size) -> uploaded file info


# ============================================================================== helpers
def qimage_bytes(img: QImage, max_side=2560) -> tuple[bytes, str]:
    if max(img.width(), img.height()) > max_side:
        img = img.scaled(max_side, max_side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    for fmt, mime, q in (("PNG", "image/png", -1), ("JPEG", "image/jpeg", 88)):
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        (img.convertToFormat(QImage.Format_RGB32) if fmt == "JPEG" else img).save(buf, fmt, q)
        buf.close()
        if len(ba) < 4_000_000 or fmt == "JPEG":
            return bytes(ba), mime
    return b"", "image/png"


def image_from_bytes(data: bytes) -> QImage:
    img = QImage()
    img.loadFromData(data)
    return img


def app_language_name() -> str:
    return LANG_NAMES.get(language(), "English")


def base_system() -> str:
    return ("You are an assistant built into a screenshot and video editor. The user may attach a screenshot, photo, "
            "video frame or video. Be concise, concrete and accurate; say so when you cannot see something. "
            f"Reply in {app_language_name()} unless the user writes in another language.")


def is_video_tab(tab) -> bool:
    return bool(getattr(tab, "is_video", False))


def prepare_video_for_upload(info: ve.VideoInfo, status=None) -> str:
    """Smaller copy for upload (max 960 px wide, <=15 fps, low bitrate) - much faster, still fine for analysis."""
    out = os.path.join(tempfile.gettempdir(), f"snapstudio_ai_{abs(hash(info.path)) % 10**8}.mp4")
    cmd = [ve.ffmpeg_exe(), "-y", "-loglevel", "error", "-i", info.path, "-vf",
           f"scale='min(960,iw)':-2,fps={min(15, info.fps):g}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "30",
           "-pix_fmt", "yuv420p"]
    cmd += (["-c:a", "aac", "-b:a", "64k"] if info.has_audio else ["-an"])
    cmd += ["-movflags", "+faststart", out]
    r = subprocess.run(cmd, capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0)
    if r.returncode != 0 or not os.path.exists(out):
        raise gm.GeminiError("Could not prepare the video: " + r.stderr.decode("utf-8", "replace")[-200:])
    return out


def upload_video(client: gm.GeminiClient, info: ve.VideoInfo, reduce=True) -> dict:
    st = os.stat(info.path)
    key = (info.path, st.st_mtime, st.st_size, reduce)
    if key in _UPLOADS:
        return _UPLOADS[key]
    path = prepare_video_for_upload(info) if reduce else info.path
    mime = "video/mp4" if reduce or info.path.lower().endswith(".mp4") else "video/" + info.path.rsplit(".", 1)[-1].lower()
    f = client.upload_file(path, mime)
    _UPLOADS[key] = f
    return f


def sample_frames(info: ve.VideoInfo, n=12, width=768) -> list:
    """Evenly spread frames as Gemini parts, each preceded by its timestamp."""
    parts = []
    for i in range(n):
        t = info.duration * (i + 0.5) / n
        img = ve.read_frame(info, t)
        if img is None:
            continue
        data, mime = qimage_bytes(img, width)
        parts.append(gm.text_part(f"Frame at {t:.1f} s:"))
        parts.append(gm.image_part(data, mime))
    return parts


def friendly_error(msg: str) -> str:
    if msg == "NO_KEY":
        return tr("No Gemini API key is set. Open Settings > Gemini AI and paste your key.")
    if "API key not valid" in msg or "API_KEY_INVALID" in msg or msg.startswith("HTTP 400") and "key" in msg.lower():
        return tr("Google does not accept the API key. Check it in Settings > Gemini AI.")
    if msg.startswith("HTTP 429"):
        return tr("Too many requests or the free quota is used up. Wait a while or check your quota at Google.")
    if msg.startswith("HTTP 404"):
        return tr("That model was not found. Pick another model in Settings > Gemini AI (use Refresh models).") + "\n" + msg
    if msg.startswith("HTTP 403"):
        return tr("Access was denied by Google (403). The key may lack permission, or the region/model is not allowed.") + "\n" + msg
    return msg


# ============================================================================== applying plans
def build_items(scene, ops, W, H, base_props, video=False, default_fade=0.25):
    """Creates annotation items from validated plan ops. Returns the items."""
    made = []
    for o in ops:
        t = o["type"]
        pr = dict(base_props)
        if o.get("color"):
            pr["color"] = o["color"]
        if "opacity" in o:
            pr["opacity"] = o["opacity"]
        it = None
        if t == "text":
            pr["font_size"] = max(8, int(o["size"] * H))
            it = TextItem(pr, o["text"])
            it.setPos(o["x"] * W, o["y"] * H)
        elif t == "box":
            shape = o.get("shape", "rect")
            rect = QRectF(o["x"] * W, o["y"] * H, o["w"] * W, o["h"] * H)
            if shape == "highlight":
                pr["color"] = o.get("color") or pr.get("fill", "#ffeb3b")
            elif shape == "redact":
                pr["color"] = "#000000"
            elif o.get("fill"):
                pr["fill"], pr["fill_on"] = o.get("color") or pr.get("fill"), True
            it = RectItem(shape, pr, rect)
        elif t == "arrow":
            it = LineItem("arrow", pr, QPointF(o["x1"] * W, o["y1"] * H), QPointF(o["x2"] * W, o["y2"] * H))
        elif t == "bubble":
            pr["text"] = o["text"]
            tail = QPointF(o["tail_x"] * W, o["tail_y"] * H) if "tail_x" in o else None
            it = BubbleItem(pr, QRectF(o["x"] * W, o["y"] * H, o["w"] * W, o["h"] * H), tail)
        elif t == "step":
            size = max(30, pr.get("font_size", 28) * 1.3)
            pr["number"] = o.get("number", 1)
            it = RectItem("step", pr, QRectF(o["x"] * W - size / 2, o["y"] * H - size / 2, size, size))
        if it is None:
            continue
        if video and "start" in o:
            span = o["end"] - o["start"]
            f = min(o.get("fade", default_fade), span / 2)
            it.props.update(t_start=o["start"], t_end=o["end"], fade_in=round(f, 3), fade_out=round(f, 3))
        it.setZValue(scene.next_z())
        scene.addItem(it)
        made.append(it)
    return made


def apply_plan(main, tab, ops):
    """Applies ops to an EditorTab or VideoTab as ONE undo step."""
    sc = tab.scene
    W, H = tab.image_size()
    video = is_video_tab(tab)
    ann = [o for o in ops if o["type"] in ("text", "box", "arrow", "bubble", "step")]
    sc.clearSelection()
    made = build_items(sc, ann, W, H, dict(main.tool_props), video)
    if video:
        segs = [(o["start"], o["end"], o["speed"]) for o in ops if o["type"] == "speed"]
        if segs:
            keep = [s for s in tab.speed_segments if not any(s[0] < b and a < s[1] for a, b, _ in segs)]
            tab.speed_segments = sorted(keep + segs)
        for o in ops:
            if o["type"] == "trim":
                tab.trim_in, tab.trim_out = o["start"], max(o["end"], o["start"] + 0.05)
        tab._update_labels()
        tab.timeline.update()
    for it in made:
        it.setSelected(False)
    if made:
        sc.commit()
    return made


# ============================================================================== base dialog
class _AiDialog(QDialog):
    help_topic = "gemini"

    def __init__(self, main, tab, title, size=(720, 620)):
        super().__init__(main)
        self.main, self.tab = main, tab
        self.setWindowTitle(title)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.resize(*size)
        self.job = None
        self.lay = QVBoxLayout(self)
        head = QHBoxLayout()
        self.lbl_model = QLabel("")
        self.lbl_model.setObjectName("welcomeHint")
        b_set = QPushButton(tr("Settings"))
        b_set.clicked.connect(lambda: main.open_settings("ai"))
        b_help = QPushButton(tr("Help"))
        b_help.clicked.connect(lambda: main.show_help(self.help_topic))
        head.addWidget(self.lbl_model, 1)
        head.addWidget(b_set)
        head.addWidget(b_help)
        self.lay.addLayout(head)
        self.body = QVBoxLayout()
        self.lay.addLayout(self.body, 1)
        foot = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(120)
        self.progress.hide()
        self.status = QLabel("")
        self.status.setWordWrap(True)
        foot.addWidget(self.progress)
        foot.addWidget(self.status, 1)
        self.lay.addLayout(foot)
        self.refresh_model_label()

    # ---- config
    def text_model(self):
        return self.main.cfg.get("gemini.model") or gm.DEFAULT_TEXT_MODEL

    def image_model(self):
        return self.main.cfg.get("gemini.image_model") or gm.DEFAULT_IMAGE_MODEL

    def refresh_model_label(self):
        self.lbl_model.setText(tr("Text model: {t}   |   Image model: {i}", t=self.text_model(), i=self.image_model()))

    def client(self):
        key = gm.get_key(self.main.cfg)
        if not key:
            self.set_status(friendly_error("NO_KEY"), error=True)
            r = QMessageBox.question(self, tr("Gemini API key"),
                                     tr("No Gemini API key is set yet. Open the settings to add one?"))
            if r == QMessageBox.Yes:
                self.main.open_settings("ai")
            return None
        return gm.GeminiClient(key, self.main.cfg.get("gemini.base_url", ""))

    # ---- jobs
    def set_status(self, text, error=False):
        self.status.setText(text)
        self.status.setStyleSheet("color:#ff6b6b;" if error else "")

    def run(self, fn, on_done, msg=""):
        if self.job is not None and self.job.isRunning():
            return
        self.set_busy(True, msg)
        self.job = Job(fn, parent=self)
        self.job.done.connect(lambda r: (self.set_busy(False), on_done(r)))
        self.job.error.connect(lambda e: (self.set_busy(False), self.set_status(friendly_error(e), True), self.failed()))
        self.job.start()

    def failed(self):
        pass

    def set_busy(self, busy, msg=""):
        self.progress.setVisible(busy)
        if busy:
            self.set_status(msg or tr("Working..."))
        for w in self.findChildren(QPushButton):
            if w.property("ai_action"):
                w.setEnabled(not busy)

    def closeEvent(self, e):
        j = self.job
        if j is not None and j.isRunning():
            j.wait(200)
        super().closeEvent(e)

    # ---- image of the current tab
    def tab_image(self) -> QImage | None:
        if self.tab is None:
            return None
        try:
            return self.tab.export_image()
        except Exception:
            return None


# ============================================================================== ask
class AskDialog(_AiDialog):
    help_topic = "ai_ask"

    def __init__(self, main, tab):
        super().__init__(main, tab, tr("Ask Gemini"), (760, 700))
        self.history = []
        self.attached = None
        self.chat_md = ""
        self.src = QComboBox()
        if tab is None:
            self.src.addItem(tr("Nothing - just chat"), "none")
        elif is_video_tab(tab):
            self.src.addItem(tr("The current frame (with my annotations)"), "frame")
            self.src.addItem(tr("The whole video (uploads it to Google)"), "video")
            self.src.addItem(tr("12 sample frames across the video"), "frames")
            self.src.addItem(tr("Nothing - just chat"), "none")
        else:
            self.src.addItem(tr("The image (with my annotations)"), "img")
            self.src.addItem(tr("Nothing - just chat"), "none")
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Gemini sees:")))
        row.addWidget(self.src, 1)
        self.body.addLayout(row)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        self.body.addWidget(self.view, 1)
        quick = QHBoxLayout()
        prompts = [(tr("Describe"), tr("Describe in detail what you see.")),
                   (tr("Read all text"), tr("Read out all visible text exactly as written, keeping the structure.")),
                   (tr("Explain"), tr("Explain what is shown and what is happening, step by step.")),
                   (tr("Find problems"), tr("Look for errors, problems, inconsistencies or anything unusual and list them."))]
        if tab is not None and is_video_tab(tab):
            prompts.append((tr("Summarize"), tr("Summarize the video with timestamps for the important moments.")))
        for lbl, p in prompts:
            b = QPushButton(lbl)
            b.clicked.connect(lambda _=False, pp=p: self.send(pp))
            quick.addWidget(b)
        quick.addStretch(1)
        self.body.addLayout(quick)
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText(tr("Ask something about the picture or video... (Ctrl+Enter to send)"))
        self.input.setMaximumHeight(90)
        self.body.addWidget(self.input)
        btns = QHBoxLayout()
        self.b_send = QPushButton(icon("spark"), "  " + tr("Send"))
        self.b_send.setDefault(True)
        self.b_send.setProperty("ai_action", True)
        self.b_send.clicked.connect(lambda: self.send())
        b_copy = QPushButton(tr("Copy last answer"))
        b_copy.clicked.connect(self.copy_last)
        b_clear = QPushButton(tr("New conversation"))
        b_clear.clicked.connect(self.clear)
        btns.addWidget(self.b_send)
        btns.addStretch(1)
        btns.addWidget(b_copy)
        btns.addWidget(b_clear)
        self.body.addLayout(btns)
        sc = QShortcut(QKeySequence("Ctrl+Return"), self.input)
        sc.setContext(Qt.WidgetShortcut)
        sc.activated.connect(lambda: self.send())
        self.last_answer = ""
        self._render()

    def _render(self):
        if not self.chat_md:
            self.view.setMarkdown("*" + tr("Ask anything about what Gemini can see. It remembers the conversation.") + "*")
        else:
            self.view.setMarkdown(self.chat_md)
            sb = self.view.verticalScrollBar()
            sb.setValue(sb.maximum())

    def clear(self):
        self.history, self.attached, self.chat_md, self.last_answer = [], None, "", ""
        self._render()

    def copy_last(self):
        if self.last_answer:
            QApplication.clipboard().setText(self.last_answer)
            self.set_status(tr("Copied."))

    def send(self, text=None):
        text = (text or self.input.toPlainText()).strip()
        if not text:
            return
        client = self.client()
        if client is None:
            return
        mode = self.src.currentData()
        tab = self.tab
        parts_extra = []
        prep = None
        key = None
        if mode in ("frame", "img"):
            img = self.tab_image()
            if img is not None:
                data, mime = qimage_bytes(img)
                key = ("img", hashlib.md5(data).hexdigest())
                if key != self.attached:
                    parts_extra = [gm.image_part(data, mime)]
        elif mode == "frames":
            key = ("frames", tab.path)
            if key != self.attached:
                prep = lambda: sample_frames(tab.info)          # noqa: E731
        elif mode == "video":
            key = ("video", tab.path)
            if key != self.attached:
                prep = lambda: [gm.file_part(*(lambda f: (f["uri"], f["mime"]))(upload_video(client, tab.info)))]  # noqa: E731
        model = self.text_model()
        history = list(self.history)

        def work():
            extra = parts_extra + (prep() if prep else [])
            user = {"role": "user", "parts": extra + [gm.text_part(text)]}
            res = client.generate(model, history + [user], system=base_system())
            return user, res.text

        def done(r):
            user, answer = r
            self.history += [user, {"role": "model", "parts": [gm.text_part(answer)]}]
            if key is not None:
                self.attached = key
            self.last_answer = answer
            self.chat_md += f"\n\n**{tr('You')}:** {text}\n\n**Gemini:** {answer}\n\n---"
            self._render()
            self.input.clear()
            self.set_status("")

        msg = tr("Uploading the video and asking Gemini... (can take a minute)") if mode == "video" and prep else \
            tr("Asking Gemini...")
        self.run(work, done, msg)


# ============================================================================== create images
class CreateDialog(_AiDialog):
    help_topic = "ai_create"

    ASPECTS = ["auto", "1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3"]

    def __init__(self, main, tab=None):
        super().__init__(main, tab, tr("Create image with Gemini"), (760, 680))
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText(tr("Describe the image you want... For example: a cozy cabin by a lake at sunset, photo style"))
        self.prompt.setMaximumHeight(110)
        self.body.addWidget(self.prompt)
        row = QHBoxLayout()
        self.aspect = QComboBox()
        for a in self.ASPECTS:
            self.aspect.addItem(tr("Automatic") if a == "auto" else a, a)
        self.count = QSpinBox()
        self.count.setRange(1, 4)
        self.count.setPrefix(tr("Images: "))
        self.use_cur = QCheckBox(tr("Use the current image as reference"))
        self.use_cur.setEnabled(tab is not None)
        row.addWidget(QLabel(tr("Shape:")))
        row.addWidget(self.aspect)
        row.addWidget(self.count)
        row.addWidget(self.use_cur)
        row.addStretch(1)
        self.body.addLayout(row)
        self.b_go = QPushButton(icon("spark"), "  " + tr("Create"))
        self.b_go.setDefault(True)
        self.b_go.setProperty("ai_action", True)
        self.b_go.clicked.connect(self.go)
        self.body.addWidget(self.b_go)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(200, 200))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
        self.list.itemDoubleClicked.connect(lambda it: self.open_items([it]))
        self.body.addWidget(self.list, 1)
        row = QHBoxLayout()
        for lbl, fn in ((tr("Open in editor"), lambda: self.open_items(self.list.selectedItems() or self._all())),
                        (tr("Copy"), self.copy_sel), (tr("Save..."), self.save_sel)):
            b = QPushButton(lbl)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        self.body.addLayout(row)
        self.imgs = []
        sc = QShortcut(QKeySequence("Ctrl+Return"), self.prompt)
        sc.setContext(Qt.WidgetShortcut)
        sc.activated.connect(self.go)

    def _all(self):
        return [self.list.item(i) for i in range(self.list.count())]

    def go(self):
        text = self.prompt.toPlainText().strip()
        if not text:
            return
        client = self.client()
        if client is None:
            return
        parts = [gm.text_part(text)]
        if self.use_cur.isChecked():
            img = self.tab_image()
            if img is not None:
                data, mime = qimage_bytes(img)
                parts = [gm.image_part(data, mime), gm.text_part(text)]
        n, aspect, model = self.count.value(), self.aspect.currentData(), self.image_model()

        def work():
            out, last_text = [], ""
            for _ in range(n):
                r = client.generate(model, parts, image_out=True, aspect=aspect)
                out += r.images
                last_text = r.text or last_text
                if not r.images:
                    raise gm.GeminiError(last_text or "Gemini did not return an image.")
            return out, last_text

        def done(r):
            imgs, txt = r
            for data in imgs:
                im = image_from_bytes(data)
                if im.isNull():
                    continue
                self.imgs.append(im)
                it = QListWidgetItem(QPixmap.fromImage(im.scaled(200, 200, Qt.KeepAspectRatio, Qt.SmoothTransformation)),
                                     f"{im.width()} x {im.height()}")
                it.setData(Qt.UserRole, len(self.imgs) - 1)
                self.list.addItem(it)
            self.set_status(txt if txt else tr("Done."))

        self.run(work, done, tr("Gemini is creating the image..."))

    def _imgs(self, items):
        return [self.imgs[i.data(Qt.UserRole)] for i in items]

    def open_items(self, items):
        for im in self._imgs(items):
            self.main.new_tab(im, tr("AI image"), modified=True)
        if items:
            self.main.show_front()

    def copy_sel(self):
        ims = self._imgs(self.list.selectedItems() or self._all()[:1])
        if ims:
            QApplication.clipboard().setImage(ims[0])
            self.set_status(tr("Copied."))

    def save_sel(self):
        for i, im in enumerate(self._imgs(self.list.selectedItems() or self._all())):
            path, _ = QFileDialog.getSaveFileName(self, tr("Save image"),
                                                  os.path.join(self.main.cfg.get("save_dir"), f"gemini_{i + 1}.png"),
                                                  "PNG (*.png);;JPEG (*.jpg)")
            if path:
                im.save(path)


# ============================================================================== edit image
class ImageEditDialog(_AiDialog):
    help_topic = "ai_edit"

    PRESETS = [("Remove background", "Remove the background and replace it with a plain white background."),
               ("Improve quality", "Improve the quality: sharper, better light and color balance, remove noise. Do not change the content."),
               ("Remove object", "Remove the object I describe: "),
               ("Colorize", "Colorize this image in natural colors."),
               ("Change style", "Redraw this image as a clean flat illustration."),
               ("Translate text", "Translate all text in this image to English, keeping the layout and style."),
               ("Hide personal data", "Cover faces, license plates and personal information with clean blur.")]

    def __init__(self, main, tab):
        super().__init__(main, tab, tr("Edit image with Gemini"), (900, 700))
        self.result = None
        self.original = self.tab_image()
        pr = QHBoxLayout()
        for lbl, text in self.PRESETS:
            b = QPushButton(tr(lbl))
            b.clicked.connect(lambda _=False, t=tr(text): (self.prompt.setPlainText(t), self.prompt.setFocus()))
            pr.addWidget(b)
        w = QWidget(); w.setLayout(pr)
        from PySide6.QtWidgets import QScrollArea
        sa = QScrollArea(); sa.setWidget(w); sa.setWidgetResizable(True); sa.setMaximumHeight(62)
        self.body.addWidget(sa)
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText(tr("Describe the change... For example: make the sky more dramatic, remove the person on the left"))
        self.prompt.setMaximumHeight(90)
        self.body.addWidget(self.prompt)
        self.b_go = QPushButton(icon("spark"), "  " + tr("Edit"))
        self.b_go.setDefault(True)
        self.b_go.setProperty("ai_action", True)
        self.b_go.clicked.connect(self.go)
        self.body.addWidget(self.b_go)
        pics = QHBoxLayout()
        self.l_before, self.l_after = QLabel(), QLabel()
        for lab, cap in ((self.l_before, tr("Before")), (self.l_after, tr("After"))):
            col = QVBoxLayout()
            c = QLabel(f"<b>{cap}</b>")
            c.setAlignment(Qt.AlignCenter)
            lab.setAlignment(Qt.AlignCenter)
            lab.setMinimumSize(300, 260)
            col.addWidget(c)
            col.addWidget(lab, 1)
            pics.addLayout(col, 1)
        self.body.addLayout(pics, 1)
        row = QHBoxLayout()
        self.b_apply = QPushButton(tr("Apply to this image (can be undone)"))
        self.b_apply.setEnabled(False)
        self.b_apply.clicked.connect(self.apply)
        self.b_new = QPushButton(tr("Open as new image"))
        self.b_new.setEnabled(False)
        self.b_new.clicked.connect(self.open_new)
        row.addWidget(self.b_apply)
        row.addWidget(self.b_new)
        row.addStretch(1)
        self.body.addLayout(row)
        self._show(self.l_before, self.original)

    def _show(self, label, img):
        if img is None or img.isNull():
            label.setText("-")
            return
        label.setPixmap(QPixmap.fromImage(img.scaled(400, 340, Qt.KeepAspectRatio, Qt.SmoothTransformation)))

    def go(self):
        text = self.prompt.toPlainText().strip()
        if not text or self.original is None:
            return
        client = self.client()
        if client is None:
            return
        data, mime = qimage_bytes(self.original)
        model = self.image_model()
        parts = [gm.image_part(data, mime), gm.text_part(text)]

        def work():
            r = client.generate(model, parts, image_out=True)
            if not r.images:
                raise gm.GeminiError(r.text or "Gemini did not return an image.")
            return r.images[0], r.text

        def done(r):
            img = image_from_bytes(r[0])
            self.result = img
            self._show(self.l_after, img)
            self.b_new.setEnabled(not img.isNull())
            self.b_apply.setEnabled(not img.isNull() and not is_video_tab(self.tab))
            self.set_status(r[1] or tr("Done."))

        self.run(work, done, tr("Gemini is editing the image..."))

    def apply(self):
        if self.result is not None and self.tab is not None:
            self.tab.replace_image(self.result)
            self.main.statusBar().showMessage(tr("Image replaced by Gemini's version. Ctrl+Z undoes it."), 6000)
            self.main._update_actions()
            self.original = self.result
            self._show(self.l_before, self.original)

    def open_new(self):
        if self.result is not None:
            self.main.new_tab(self.result, tr("AI edit"), modified=True)
            self.main.show_front()


# ============================================================================== edit plan (image + video)
class PlanDialog(_AiDialog):
    help_topic = "ai_plan"

    IMAGE_PRESETS = [("Mark all buttons and fields", "Draw a thin red rectangle around every button, input field and important control, and number them with steps."),
                     ("Hide personal data", "Cover every face, name, e-mail address, phone number and other personal information with a blur box."),
                     ("Add a title", "Add a short, clear title at the top of the picture."),
                     ("Point out the important part", "Point out the most important thing with an arrow and a short speech bubble.")]
    VIDEO_PRESETS = [("Add a title", "Show a short title for the first 3 seconds, fading in and out."),
                     ("Hide faces / plates", "Blur every face and license plate while it is visible."),
                     ("Slow down the action", "Play the most important action in slow motion (0.33x), then normal speed again."),
                     ("Highlight what is said", "Add speech bubbles with short captions of the important things that are said."),
                     ("Cut the boring parts", "Speed up (4x) the parts where little happens and keep the rest at normal speed.")]

    def __init__(self, main, tab):
        video = is_video_tab(tab)
        super().__init__(main, tab, tr("Edit video with Gemini") if video else tr("Annotate image with Gemini"), (820, 700))
        self.video = video
        self.plan = None
        pr = QHBoxLayout()
        for lbl, text in (self.VIDEO_PRESETS if video else self.IMAGE_PRESETS):
            b = QPushButton(tr(lbl))
            b.clicked.connect(lambda _=False, t=tr(text): (self.prompt.setPlainText(t), self.prompt.setFocus()))
            pr.addWidget(b)
        w = QWidget(); w.setLayout(pr)
        from PySide6.QtWidgets import QScrollArea
        sa = QScrollArea(); sa.setWidget(w); sa.setWidgetResizable(True); sa.setMaximumHeight(62)
        self.body.addWidget(sa)
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText(tr("Tell Gemini what to add or change... For example: put a text 'Warning' at the top between 5 and 8 seconds"))
        self.prompt.setMaximumHeight(100)
        self.body.addWidget(self.prompt)
        if video:
            row = QHBoxLayout()
            self.src = QComboBox()
            self.src.addItem(tr("Watch the whole video (best result, uploads the video)"), "video")
            self.src.addItem(tr("Look at 12 sample frames (faster, no sound)"), "frames")
            if tab.info.duration > 2700:
                self.src.setCurrentIndex(1)
            row.addWidget(QLabel(tr("Gemini sees:")))
            row.addWidget(self.src, 1)
            self.body.addLayout(row)
        self.follow = None
        if video:
            self.follow = QCheckBox(tr("Let blur / hide boxes follow the object they cover (tracking)"))
            self.follow.setChecked(True)
            self.body.addWidget(self.follow)
        self.b_go = QPushButton(icon("spark"), "  " + tr("Make a plan"))
        self.b_go.setDefault(True)
        self.b_go.setProperty("ai_action", True)
        self.b_go.clicked.connect(self.go)
        self.body.addWidget(self.b_go)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        self.body.addWidget(self.summary)
        self.list = QListWidget()
        self.body.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.b_apply = QPushButton(tr("Apply the checked items"))
        self.b_apply.setEnabled(False)
        self.b_apply.clicked.connect(self.apply)
        row.addWidget(self.b_apply)
        row.addStretch(1)
        self.body.addLayout(row)

    def go(self):
        text = self.prompt.toPlainText().strip()
        if not text:
            return
        client = self.client()
        if client is None:
            return
        tab, video = self.tab, self.video
        model = self.text_model()
        mode = self.src.currentData() if video else "img"
        img = None if video else self.tab_image()
        dur = tab.info.duration if video else None
        W, H = tab.image_size()
        ctx = f"Picture size: {W} x {H} px." + (f" Video length: {dur:.1f} s." if video else "")

        def work():
            if video:
                if mode == "video":
                    f = upload_video(client, tab.info)
                    parts = [gm.file_part(f["uri"], f["mime"])]
                else:
                    parts = sample_frames(tab.info)
            else:
                data, mime = qimage_bytes(img)
                parts = [gm.image_part(data, mime)]
            parts.append(gm.text_part(ctx + "\nRequest: " + text))
            r = client.generate(model, parts, system=gm.plan_system(video) + f"\nThe user's interface language is {app_language_name()}.",
                                json_mode=True, temperature=0.2)
            return gm.clean_plan(gm.parse_json_loose(r.text), dur)

        def done(r):
            summary, ops = r
            self.plan = ops
            self.summary.setText(summary)
            self.list.clear()
            for i, o in enumerate(ops):
                it = QListWidgetItem(gm.describe_op(o))
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked)
                it.setData(Qt.UserRole, i)
                self.list.addItem(it)
            self.b_apply.setEnabled(bool(ops))
            self.set_status(tr("Nothing to do - try describing it differently.") if not ops else
                            tr("{n} change(s) proposed. Uncheck any you do not want, then apply.", n=len(ops)))

        self.run(work, done, tr("Gemini is watching and planning... (a video can take a minute)") if video and mode == "video"
                 else tr("Gemini is planning..."))

    def apply(self):
        ops = [self.plan[self.list.item(i).data(Qt.UserRole)] for i in range(self.list.count())
               if self.list.item(i).checkState() == Qt.Checked]
        if not ops:
            return
        made = apply_plan(self.main, self.tab, ops)
        self.main._update_actions()
        if self.follow is not None and self.follow.isChecked():
            movers = [i for i in made if getattr(i, "kind", "") in ("blur", "redact")]
            if movers:
                self.tab.follow_items(movers)
        self.set_status(tr("Applied. Everything can be undone with Ctrl+Z and adjusted by hand."))
        self.b_apply.setEnabled(False)


# ============================================================================== main window mixin
class AiMixin:
    def init_ai(self):
        self._ai_dialogs = []

    def _ai_actions(self):
        A = self._act
        self.a_ai_ask = A(tr("Ask Gemini..."), self.ai_ask, "Ctrl+Shift+G", "spark")
        self.a_ai_create = A(tr("Create image with Gemini..."), self.ai_create, "Ctrl+Alt+G", "spark")
        self.a_ai_edit = A(tr("Edit image with Gemini..."), self.ai_edit, None, "spark")
        self.a_ai_plan = A(tr("Annotate / edit with Gemini (plan)..."), self.ai_plan, None, "spark")
        self.a_ai_settings = A(tr("Gemini settings..."), lambda: self.open_settings("ai"))
        self.a_ai_key = A(tr("Get a Gemini API key (web page)..."), lambda: QDesktopServices.openUrl(QUrl(gm.KEY_URL)))

    def add_ai_menu(self):
        self._ai_actions()
        mb = self.menuBar()
        help_act = next((a for a in mb.actions() if a.text().replace("&", "") == "Help"), None)
        m = QMenu(tr("&AI (Gemini)"), mb)
        m.addActions([self.a_ai_ask, self.a_ai_create, self.a_ai_edit, self.a_ai_plan])
        m.addSeparator()
        m.addActions([self.a_ai_settings, self.a_ai_key])
        if help_act:
            mb.insertMenu(help_act, m)
        else:
            mb.addMenu(m)
        self.ai_menu = m
        self.ai_menu_action = m.menuAction()

    def add_ai_toolbutton(self, toolbar):
        btn = QToolButton()
        btn.setText(tr("AI"))
        btn.setIcon(icon("spark"))
        btn.setProperty("ik", "spark")
        btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        btn.setPopupMode(QToolButton.InstantPopup)
        btn.setMenu(self.ai_menu)
        toolbar.addSeparator()
        toolbar.addWidget(btn)

    def _open_ai(self, cls, *args):
        d = cls(self, *args)
        self._ai_dialogs = [x for x in self._ai_dialogs if x is not None]
        self._ai_dialogs.append(d)
        d.show()
        d.raise_()
        return d

    def ai_ask(self):
        return self._open_ai(AskDialog, self.cur())

    def ai_create(self):
        return self._open_ai(CreateDialog, self.cur())

    def ai_edit(self):
        t = self.cur()
        if t is None:
            self.statusBar().showMessage(tr("Open an image or a video first."), 4000)
            return None
        return self._open_ai(ImageEditDialog, t)

    def ai_plan(self):
        t = self.cur()
        if t is None:
            self.statusBar().showMessage(tr("Open an image or a video first."), 4000)
            return None
        return self._open_ai(PlanDialog, t)
