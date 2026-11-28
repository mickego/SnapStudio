"""Step-by-step guides: every click is captured as a step, then edited, written up (optionally by Gemini) and exported."""
import base64
import html
import json
import os
import re
from dataclasses import dataclass, field

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QRect, QSize, QThread, QTimer, QUrl, Qt, Signal, QObject
from PySide6.QtGui import (QColor, QCursor, QFont, QGuiApplication, QIcon, QImage, QPainter, QPen, QPixmap, QTextDocument)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QSplitter, QVBoxLayout, QWidget)

from . import gemini as gm
from . import winapi
from .capture import grab_rect_fast
from .i18n import language, tr
from .icons import icon


@dataclass
class Step:
    img: QImage
    x: int | None = None            # click position inside img
    y: int | None = None
    title: str = ""
    text: str = ""
    marker: bool = True


# ------------------------------------------------------------------------------ drawing / export helpers
def draw_marker(img: QImage, x: int, y: int, number: int) -> QImage:
    out = img.convertToFormat(QImage.Format_ARGB32)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing, True)
    r = max(20, out.width() // 55)
    p.setBrush(QColor(229, 57, 53, 40))
    p.setPen(QPen(QColor(229, 57, 53), max(3, r // 6)))
    p.drawEllipse(QPoint(x, y), r, r)
    br = int(r * 0.78)
    bx, by = x - r - br // 2, y - r - br // 2
    bx, by = max(br, bx), max(br, by)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(229, 57, 53))
    p.drawEllipse(QPoint(bx, by), br, br)
    f = QFont("Segoe UI")
    f.setBold(True)
    f.setPixelSize(int(br * 1.15))
    p.setFont(f)
    p.setPen(QColor("white"))
    p.drawText(QRect(bx - br, by - br, 2 * br, 2 * br), Qt.AlignCenter, str(number))
    p.end()
    return out


def render_step(step: Step, number: int) -> QImage:
    if step.marker and step.x is not None:
        return draw_marker(step.img, step.x, step.y, number)
    return step.img


def to_png_bytes(img: QImage, max_w=1400, fmt="PNG") -> bytes:
    if img.width() > max_w:
        img = img.scaledToWidth(max_w, Qt.SmoothTransformation)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, fmt)
    buf.close()
    return bytes(ba)


def guide_html(title: str, intro: str, steps: list, inline=True, img_names=None) -> str:
    """Self-contained HTML (images embedded) or, with inline=False, referencing img_names."""
    h = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title><style>"
         "body{font-family:Segoe UI,Arial,sans-serif;max-width:900px;margin:30px auto;padding:0 18px;color:#222;line-height:1.5}"
         "h1{font-size:28px}h2{font-size:20px;margin-top:34px}"
         ".n{display:inline-block;background:#e53935;color:#fff;border-radius:50%;width:30px;height:30px;line-height:30px;"
         "text-align:center;margin-right:10px;font-size:16px}"
         "img{max-width:100%;border:1px solid #ccc;border-radius:6px;margin-top:8px}p{white-space:pre-wrap}"
         "</style></head><body>", f"<h1>{html.escape(title)}</h1>"]
    if intro.strip():
        h.append(f"<p>{html.escape(intro)}</p>")
    for i, st in enumerate(steps):
        img = render_step(st, i + 1)
        if inline:
            src = "data:image/png;base64," + base64.b64encode(to_png_bytes(img)).decode()
        else:
            src = img_names[i]
        h.append(f"<h2><span class='n'>{i + 1}</span>{html.escape(st.title or tr('Step {n}', n=i + 1))}</h2>")
        if st.text.strip():
            h.append(f"<p>{html.escape(st.text)}</p>")
        h.append(f"<img src='{src}' alt='step {i + 1}'>")
    h.append("</body></html>")
    return "\n".join(h)


def export_html(path: str, title, intro, steps):
    with open(path, "w", encoding="utf-8") as f:
        f.write(guide_html(title, intro, steps))


def export_markdown(folder: str, title, intro, steps) -> str:
    os.makedirs(folder, exist_ok=True)
    lines = [f"# {title}", ""]
    if intro.strip():
        lines += [intro.strip(), ""]
    for i, st in enumerate(steps):
        name = f"step{i + 1:02d}.png"
        with open(os.path.join(folder, name), "wb") as f:
            f.write(to_png_bytes(render_step(st, i + 1), 1600))
        lines += [f"## {i + 1}. {st.title or tr('Step {n}', n=i + 1)}", ""]
        if st.text.strip():
            lines += [st.text.strip(), ""]
        lines += [f"![{i + 1}]({name})", ""]
    path = os.path.join(folder, "guide.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


def export_pdf(path: str, title, intro, steps):
    from PySide6.QtGui import QPageSize, QPdfWriter
    from PySide6.QtCore import QMarginsF, QSizeF
    names = [f"img{i}" for i in range(len(steps))]
    doc = QTextDocument()
    for i, st in enumerate(steps):
        img = render_step(st, i + 1)
        if img.width() > 1100:
            img = img.scaledToWidth(1100, Qt.SmoothTransformation)
        doc.addResource(QTextDocument.ImageResource, QUrl(names[i]), img)
    h = [f"<h1>{html.escape(title)}</h1>"]
    if intro.strip():
        h.append(f"<p>{html.escape(intro).replace(chr(10), '<br>')}</p>")
    for i, st in enumerate(steps):
        brk = " style='page-break-before:always'" if i else ""
        h.append(f"<h2{brk}>{i + 1}. {html.escape(st.title or tr('Step {n}', n=i + 1))}</h2>")
        if st.text.strip():
            h.append(f"<p>{html.escape(st.text).replace(chr(10), '<br>')}</p>")
        img = render_step(st, i + 1)
        w = min(680, img.width())
        h.append(f"<p><img src='{names[i]}' width='{w}'></p>")
    doc.setHtml("".join(h))
    w = QPdfWriter(path)
    w.setPageSize(QPageSize(QPageSize.A4))
    w.setPageMargins(QMarginsF(15, 15, 15, 15))
    w.setResolution(96)
    w.setTitle(title)
    doc.setPageSize(QSizeF(w.width(), w.height()))
    doc.print_(w)


# ------------------------------------------------------------------------------ capturing
def click_target(x: int, y: int, mode: str) -> QRect:
    """Physical-pixel rectangle to grab for a click at (x, y)."""
    if mode == "window":
        for w in winapi.list_windows():
            l, t, r, b = w.rect
            if l <= x < r and t <= y < b:
                return QRect(l, t, r - l, b - t)
    mons = winapi.monitors()
    for _, (l, t, r, b) in mons.items():
        if l <= x < r and t <= y < b:
            return QRect(l, t, r - l, b - t)
    sc = QGuiApplication.primaryScreen()
    g = sc.geometry()
    d = sc.devicePixelRatio()
    return QRect(0, 0, int(g.width() * d), int(g.height() * d))


class ClickWatcher(QThread):
    clicked = Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stop = False

    def run(self):
        import time
        down = False
        while not self._stop:
            d = winapi.key_down(0x01)
            if d and not down:
                x, y = winapi.cursor_pos()
                self.clicked.emit(x, y)
            down = d
            time.sleep(0.01)

    def stop(self):
        self._stop = True
        self.wait(500)


class GuideBar(QWidget):
    """Small always-on-top control bar shown while recording a guide."""
    capture_now = Signal()
    finished = Signal()

    def __init__(self):
        super().__init__(None, Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool)
        self.setObjectName("guideBar")
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        self.lbl = QLabel(tr("Guide: 0 steps"))
        f = self.lbl.font()
        f.setBold(True)
        self.lbl.setFont(f)
        self.auto = QCheckBox(tr("Capture every click"))
        self.auto.setChecked(True)
        self.mode = QComboBox()
        self.mode.addItem(tr("Window under the click"), "window")
        self.mode.addItem(tr("Whole screen"), "screen")
        self.b_now = QPushButton(tr("Capture step now"))
        self.b_now.clicked.connect(self.capture_now.emit)
        self.b_done = QPushButton(tr("Finish"))
        self.b_done.setDefault(True)
        self.b_done.clicked.connect(self.finished.emit)
        for w in (self.lbl, self.auto, self.mode, self.b_now, self.b_done):
            lay.addWidget(w)
        self.setStyleSheet("#guideBar{background:#1b1e26;border:1px solid #3a4152;border-radius:10px;}"
                           "#guideBar QLabel,#guideBar QCheckBox{color:#e8ebf2;}")
        self._drag = None

    def mousePressEvent(self, e):
        self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def set_count(self, n):
        self.lbl.setText(tr("Guide: {n} steps", n=n))


class GuideController(QObject):
    done = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.steps: list = []
        self.bar = GuideBar()
        self.bar.capture_now.connect(self.capture_manual)
        self.bar.finished.connect(self.finish)
        self.watcher = ClickWatcher(self)
        self.watcher.clicked.connect(self._clicked)

    def start(self):
        scr = QGuiApplication.primaryScreen().availableGeometry()
        self.bar.adjustSize()
        self.bar.move(scr.center().x() - self.bar.width() // 2, scr.bottom() - self.bar.height() - 14)
        self.bar.show()
        self.watcher.start()

    def _inside_bar(self) -> bool:
        return self.bar.isVisible() and self.bar.frameGeometry().contains(QCursor.pos())

    def _clicked(self, x, y):
        if self.bar.auto.isChecked() and not self._inside_bar():
            self.capture_at(x, y)

    def capture_manual(self):
        x, y = winapi.cursor_pos()
        QTimer.singleShot(250, lambda: self.capture_at(None, None))

    def capture_at(self, x, y):
        mode = self.bar.mode.currentData()
        if x is None:
            x, y = winapi.cursor_pos()
            click = False
        else:
            click = True
        rect = click_target(x, y, mode)
        img = grab_rect_fast(rect)
        self.add_step(img, (x - rect.x(), y - rect.y()) if click else None)

    def add_step(self, img: QImage, click=None, title="", text=""):
        st = Step(img, click[0] if click else None, click[1] if click else None, title, text, marker=click is not None)
        self.steps.append(st)
        self.bar.set_count(len(self.steps))
        return st

    def finish(self):
        self.watcher.stop()
        self.bar.close()
        self.done.emit(self.steps)


# ------------------------------------------------------------------------------ Gemini write-up
GUIDE_SYSTEM = """You write clear step-by-step user guides from screenshots. The screenshots come in order; in most of them a
red circle with a number marks where the user clicked. Reply ONLY with JSON:
{"title": "short guide title", "intro": "one or two sentences on what this guide helps with",
 "steps": [{"title": "short imperative title (max 8 words)", "text": "1-2 plain sentences telling the reader what to do and why"}]}
Exactly one entry per screenshot, in the same order. Name buttons/menus exactly as they are written in the screenshot.
Write in {lang}. Never invent things you cannot see."""


class _AiThread(QThread):
    done = Signal(object)
    error = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as e:  # noqa
            self.error.emit(str(e))


# ------------------------------------------------------------------------------ review dialog
class GuideDialog(QDialog):
    def __init__(self, main, steps: list):
        super().__init__(main)
        self.main = main
        self.steps = steps
        self.setWindowTitle(tr("Step-by-step guide"))
        self.resize(1100, 760)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self._loading = False
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.title = QLineEdit()
        self.title.setPlaceholderText(tr("Guide title"))
        self.topic = QLineEdit()
        self.topic.setPlaceholderText(tr("What is the guide about? (helps Gemini write better texts)"))
        top.addWidget(self.title, 1)
        top.addWidget(self.topic, 1)
        lay.addLayout(top)
        self.intro = QPlainTextEdit()
        self.intro.setPlaceholderText(tr("Introduction (optional)"))
        self.intro.setMaximumHeight(58)
        lay.addWidget(self.intro)
        sp = QSplitter()
        self.list = QListWidget()
        self.list.setIconSize(QSize(150, 96))
        self.list.setMinimumWidth(230)
        self.list.currentRowChanged.connect(self._select)
        sp.addWidget(self.list)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        self.st_title = QLineEdit()
        self.st_title.setPlaceholderText(tr("Step title"))
        self.st_title.textEdited.connect(self._edited)
        self.st_text = QPlainTextEdit()
        self.st_text.setPlaceholderText(tr("What should the reader do?"))
        self.st_text.setMaximumHeight(90)
        self.st_text.textChanged.connect(self._edited)
        self.marker = QCheckBox(tr("Show the click marker"))
        self.marker.toggled.connect(self._marker)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(300, 260)
        rl.addWidget(self.st_title)
        rl.addWidget(self.st_text)
        rl.addWidget(self.marker)
        rl.addWidget(self.preview, 1)
        sp.addWidget(right)
        sp.setStretchFactor(1, 1)
        lay.addWidget(sp, 1)
        row = QHBoxLayout()
        for lbl, fn in ((tr("Move up"), lambda: self._move(-1)), (tr("Move down"), lambda: self._move(1)),
                        (tr("Delete step"), self._delete), (tr("Add from clipboard"), self._add_clip),
                        (tr("Add current editor image"), self._add_tab), (tr("Open in editor"), self._open_editor)):
            b = QPushButton(lbl)
            b.setAutoDefault(False)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.b_ai = QPushButton(icon("spark"), "  " + tr("Write the texts with Gemini"))
        self.b_ai.clicked.connect(self.ai_write)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(110)
        self.progress.hide()
        self.status = QLabel("")
        self.status.setWordWrap(True)
        row.addWidget(self.b_ai)
        row.addWidget(self.progress)
        row.addWidget(self.status, 1)
        for lbl, fn in ((tr("Save as HTML..."), self.save_html), (tr("Save as PDF..."), self.save_pdf),
                        (tr("Save as Markdown..."), self.save_md), (tr("Close"), self.close)):
            b = QPushButton(lbl)
            b.setAutoDefault(False)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self._thread = None
        self._fill()

    # ---- list
    def _thumb(self, i):
        img = render_step(self.steps[i], i + 1)
        return QIcon(QPixmap.fromImage(img.scaled(150, 96, Qt.KeepAspectRatio, Qt.SmoothTransformation)))

    def _fill(self, keep=0):
        self.list.blockSignals(True)
        self.list.clear()
        for i, st in enumerate(self.steps):
            self.list.addItem(QListWidgetItem(self._thumb(i), f"{i + 1}. {st.title or tr('Step {n}', n=i + 1)}"))
        self.list.blockSignals(False)
        if self.steps:
            self.list.setCurrentRow(min(keep, len(self.steps) - 1))
            self._select(self.list.currentRow())
        else:
            self.preview.clear()
            self.st_title.clear()
            self.st_text.clear()
        self.status.setText(tr("{n} steps", n=len(self.steps)))

    def _row(self):
        r = self.list.currentRow()
        return r if 0 <= r < len(self.steps) else None

    def _select(self, r):
        if not (0 <= r < len(self.steps)):
            return
        st = self.steps[r]
        self._loading = True
        self.st_title.setText(st.title)
        self.st_text.setPlainText(st.text)
        self.marker.setChecked(st.marker and st.x is not None)
        self.marker.setEnabled(st.x is not None)
        self._loading = False
        self._preview(r)

    def _preview(self, r):
        img = render_step(self.steps[r], r + 1)
        self.preview.setPixmap(QPixmap.fromImage(img.scaled(self.preview.width() - 6, self.preview.height() - 6,
                                                            Qt.KeepAspectRatio, Qt.SmoothTransformation)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        r = self._row()
        if r is not None:
            self._preview(r)

    def _edited(self, *_):
        r = self._row()
        if r is None or self._loading:
            return
        self.steps[r].title = self.st_title.text()
        self.steps[r].text = self.st_text.toPlainText()
        it = self.list.item(r)
        it.setText(f"{r + 1}. {self.steps[r].title or tr('Step {n}', n=r + 1)}")

    def _marker(self, on):
        r = self._row()
        if r is None or self._loading:
            return
        self.steps[r].marker = on
        self.list.item(r).setIcon(self._thumb(r))
        self._preview(r)

    def _move(self, d):
        r = self._row()
        if r is None or not (0 <= r + d < len(self.steps)):
            return
        self.steps[r], self.steps[r + d] = self.steps[r + d], self.steps[r]
        self._fill(r + d)

    def _delete(self):
        r = self._row()
        if r is None:
            return
        del self.steps[r]
        self._fill(r)

    def _add_clip(self):
        img = QApplication.clipboard().image()
        if img.isNull():
            self.status.setText(tr("No image on the clipboard."))
            return
        self.steps.append(Step(img, None, None, marker=False))
        self._fill(len(self.steps) - 1)

    def _add_tab(self):
        t = self.main.cur()
        if t is None:
            self.status.setText(tr("Open an image or a video first."))
            return
        self.steps.append(Step(t.export_image(), None, None, marker=False))
        self._fill(len(self.steps) - 1)

    def _open_editor(self):
        r = self._row()
        if r is not None:
            self.main.new_tab(render_step(self.steps[r], r + 1), tr("Step {n}", n=r + 1), modified=True)
            self.main.show_front()

    # ---- Gemini
    def ai_write(self):
        if not self.steps:
            return
        key = gm.get_key(self.main.cfg)
        if not key:
            r = QMessageBox.question(self, tr("Gemini API key"), tr("No Gemini API key is set yet. Open the settings to add one?"))
            if r == QMessageBox.Yes:
                self.main.open_settings("ai")
            return
        client = gm.GeminiClient(key, self.main.cfg.get("gemini.base_url", ""))
        model = self.main.cfg.get("gemini.model") or gm.DEFAULT_TEXT_MODEL
        from .ai_ui import app_language_name, qimage_bytes, friendly_error
        lang = app_language_name()
        topic = self.topic.text().strip()
        imgs = [qimage_bytes(render_step(st, i + 1), 1280) for i, st in enumerate(self.steps)]
        n = len(imgs)

        def work():
            parts = []
            if topic:
                parts.append(gm.text_part("Topic of the guide: " + topic))
            for i, (data, mime) in enumerate(imgs):
                parts.append(gm.text_part(f"Screenshot {i + 1} of {n}:"))
                parts.append(gm.image_part(data, mime))
            parts.append(gm.text_part(f"Write the guide now. There are exactly {n} steps."))
            r = client.generate(model, parts, system=GUIDE_SYSTEM.replace("{lang}", lang), json_mode=True, temperature=0.3)
            return gm.parse_json_loose(r.text)

        def done(res):
            self.progress.hide()
            self.b_ai.setEnabled(True)
            if not isinstance(res, dict) or not isinstance(res.get("steps"), list):
                self.status.setText(tr("Gemini's answer had the wrong format - try again."))
                return
            if res.get("title") and not self.title.text().strip():
                self.title.setText(str(res["title"]))
            if res.get("intro") and not self.intro.toPlainText().strip():
                self.intro.setPlainText(str(res["intro"]))
            for st, d in zip(self.steps, res["steps"]):
                if isinstance(d, dict):
                    st.title = str(d.get("title", st.title))
                    st.text = str(d.get("text", st.text))
            cur = max(0, self.list.currentRow())
            self._fill(cur)
            self.status.setText(tr("Texts written. Read through and adjust them before saving."))

        def fail(e):
            self.progress.hide()
            self.b_ai.setEnabled(True)
            self.status.setText(friendly_error(e))

        self.b_ai.setEnabled(False)
        self.progress.show()
        self.status.setText(tr("Gemini is looking at the steps..."))
        th = _AiThread(work, self)
        th.done.connect(done)
        th.error.connect(fail)
        self._thread = th
        th.start()

    # ---- export
    def _name(self):
        t = re.sub(r"[^\w\- ]+", "", self.title.text().strip()) or "guide"
        return t.replace(" ", "_")

    def _meta(self):
        return self.title.text().strip() or tr("Guide"), self.intro.toPlainText()

    def _need_steps(self):
        if not self.steps:
            self.status.setText(tr("There are no steps yet."))
            return False
        return True

    def save_html(self):
        if not self._need_steps():
            return
        d = self.main.cfg.get("save_dir")
        path, _ = QFileDialog.getSaveFileName(self, tr("Save as HTML..."), os.path.join(d, self._name() + ".html"), "HTML (*.html)")
        if path:
            export_html(path, *self._meta(), self.steps)
            self.status.setText(tr("Saved {x}", x=path))

    def save_pdf(self):
        if not self._need_steps():
            return
        d = self.main.cfg.get("save_dir")
        path, _ = QFileDialog.getSaveFileName(self, tr("Save as PDF..."), os.path.join(d, self._name() + ".pdf"), "PDF (*.pdf)")
        if path:
            export_pdf(path, *self._meta(), self.steps)
            self.status.setText(tr("Saved {x}", x=path))

    def save_md(self):
        if not self._need_steps():
            return
        d = self.main.cfg.get("save_dir")
        folder = QFileDialog.getExistingDirectory(self, tr("Save as Markdown..."), d)
        if folder:
            path = export_markdown(os.path.join(folder, self._name()), *self._meta(), self.steps)
            self.status.setText(tr("Saved {x}", x=path))

    def closeEvent(self, e):
        if self._thread is not None and self._thread.isRunning():
            self._thread.wait(300)
        super().closeEvent(e)


# ------------------------------------------------------------------------------ main window mixin
class GuideMixin:
    def init_guide(self):
        self._guide = None
        self._guide_dialogs = []

    def start_guide(self):
        if self._guide is not None:
            return
        self._guide = GuideController(self)
        self._guide.done.connect(self._guide_done)
        self._was_vis = self.isVisible()
        self.hide()
        self._guide.start()

    def _guide_done(self, steps):
        g, self._guide = self._guide, None
        g.deleteLater()
        self.show_front()
        if not steps:
            self.statusBar().showMessage(tr("No steps were captured."), 5000)
            return
        d = GuideDialog(self, steps)
        self._guide_dialogs.append(d)
        d.show()
