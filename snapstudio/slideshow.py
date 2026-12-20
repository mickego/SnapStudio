"""Slideshow / film from a number of pictures (from files, open tabs, the capture history ...).
Every picture gets its own time on screen, optional slow zoom, a transition into it, and optional music."""
import os
import subprocess

import numpy as np
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressDialog, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from . import imaging
from .i18n import tr
from .videoengine import ffmpeg_exe

SIZES = (("1920 x 1080  (Full HD, 16:9)", 1920, 1080), ("1280 x 720  (HD, 16:9)", 1280, 720), ("854 x 480  (small)", 854, 480),
         ("1080 x 1080  (square)", 1080, 1080), ("1080 x 1920  (portrait / phone)", 1080, 1920))
TRANSITIONS = (("none", "Hard cut"), ("dissolve", "Dissolve (soft blend)"), ("flash", "Flash (white)"),
               ("black", "Through black"), ("slide", "Slide in from the right"))
MOTIONS = (("none", "Still"), ("in", "Slow zoom in"), ("out", "Slow zoom out"), ("auto", "Alternate in / out"))
IMG_FILTER = "Pictures (*.png *.jpg *.jpeg *.bmp *.webp *.gif *.tif *.tiff);;All files (*)"


def _canvas(img: QImage, W, H, fit: bool, zoom: float, bg: QColor) -> np.ndarray:
    out = QImage(W, H, QImage.Format_ARGB32)
    out.fill(bg)
    p = QPainter(out)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    k = (min if fit else max)(W / img.width(), H / img.height()) * zoom
    w, h = img.width() * k, img.height() * k
    p.drawImage(QRectF((W - w) / 2, (H - h) / 2, w, h), img)
    p.end()
    ptr = out.constBits()
    return np.frombuffer(ptr, dtype=np.uint8, count=W * H * 4).reshape(H, W, 4).copy()


def _zoom_for(motion: str, index: int, u: float) -> float:
    m = motion
    if m == "auto":
        m = "in" if index % 2 == 0 else "out"
    if m == "in":
        return 1.0 + 0.12 * u
    if m == "out":
        return 1.12 - 0.12 * u
    return 1.0


def _transition(prev: np.ndarray, cur: np.ndarray, kind: str, p: float) -> np.ndarray:
    if kind == "dissolve":
        return (prev.astype(np.float32) * (1 - p) + cur.astype(np.float32) * p).astype(np.uint8)
    if kind in ("flash", "black"):
        col = 255 if kind == "flash" else 0
        if p < 0.5:
            a, b = prev, None
            q = p * 2
        else:
            a, b = cur, None
            q = (1 - p) * 2
        out = a.astype(np.float32) * (1 - q) + col * q
        out[..., 3] = 255
        return out.astype(np.uint8)
    if kind == "slide":
        W = cur.shape[1]
        off = int(round(W * (1 - p)))
        out = cur.copy()
        if off > 0:
            out[:, :off] = prev[:, W - off:]
            out[:, off:] = cur[:, :W - off]
        return out
    return cur


def render(images, secs, path, o: dict, progress=None, tdurs=None) -> tuple:
    """images: [QImage]; secs: seconds each picture is shown; tdurs[i]: length of the transition from picture i to i+1. o: w,h,fps,fit,bg,motion,trans,trans_dur,fmt,music,crf.
    progress(i, n) may return False to cancel. Returns (ok, message)."""
    W, H, fps = o["w"], o["h"], o["fps"]
    W, H = W - W % 2, H - H % 2
    bg = QColor(o.get("bg", "#000000"))
    n_frames = [max(1, int(round(s * fps))) for s in secs]
    if o.get("trans", "none") == "none":
        tdurs = [0.0] * len(images)
    elif tdurs is None:
        tdurs = [o.get("trans_dur", 0.5)] * len(images)
    t_frames = [0] + [int(round(t * fps)) for t in tdurs[:len(images) - 1]]      # transition INTO picture i
    total = sum(n_frames) + sum(t_frames)
    exe = ffmpeg_exe()
    cmd = [exe, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", f"{fps:g}", "-i", "-"]
    music = o.get("music") or ""
    use_music = bool(music) and o["fmt"] != "gif" and os.path.isfile(music)
    length = total / fps
    if use_music:
        cmd += ["-stream_loop", "-1", "-i", music]
    cmd += ["-map", "0:v"]
    if use_music:
        cmd += ["-map", "1:a", "-af", f"afade=t=out:st={max(0.0, length - 1.5):.2f}:d=1.5", "-t", f"{length:.3f}"]
    if o["fmt"] == "gif":
        gw = min(o.get("gif_width", 800), W)
        cmd += ["-vf", f"fps={min(fps, 15):g},scale={gw}:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=192[p];[b][p]paletteuse=dither=bayer:bayer_scale=4", "-loop", "0"]
    elif o["fmt"] == "webm":
        cmd += ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", str(o.get("crf", 20) + 10), "-row-mt", "1", "-deadline", "good", "-cpu-used", "4"]
        if use_music:
            cmd += ["-c:a", "libopus", "-b:a", "128k"]
    else:
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(o.get("crf", 20)), "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
        if use_music:
            cmd += ["-c:a", "aac", "-b:a", "160k"]
    cmd += [path]
    errf = __import__("tempfile").TemporaryFile()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=errf, creationflags=0x08000000 if os.name == "nt" else 0)
    done, cancelled = 0, False
    prev_last = None
    try:
        for i, (img, nf) in enumerate(zip(images, n_frames)):
            tf = t_frames[i] if prev_last is not None else 0
            still = o.get("motion", "none") == "none"
            cached = _canvas(img, W, H, o["fit"], 1.0, bg) if still else None
            first = cached if still else _canvas(img, W, H, o["fit"], _zoom_for(o["motion"], i, 0.0), bg)
            for k in range(tf):                                   # the transition from the previous picture
                proc.stdin.write(_transition(prev_last, first, o["trans"], (k + 1) / (tf + 1)).tobytes())
                done += 1
                if progress and done % 3 == 0 and progress(done, total) is False:
                    cancelled = True
                    break
            if cancelled:
                break
            for k in range(nf):                                   # the picture itself
                u = k / max(1, nf - 1)
                fr = cached if still else (first if k == 0 else _canvas(img, W, H, o["fit"], _zoom_for(o["motion"], i, u), bg))
                proc.stdin.write(fr.tobytes())
                done += 1
                if progress and done % 3 == 0 and progress(done, total) is False:
                    cancelled = True
                    break
            if cancelled:
                break
            prev_last = cached if still else _canvas(img, W, H, o["fit"], _zoom_for(o["motion"], i, 1.0), bg)
        try:
            proc.stdin.close()
        except Exception:
            pass
        proc.wait(timeout=600)
    except Exception as e:  # noqa
        proc.kill()
        return False, str(e)
    if cancelled:
        try:
            proc.kill()
            os.remove(path)
        except Exception:
            pass
        return False, "Cancelled."
    if proc.returncode != 0:
        errf.seek(0)
        return False, errf.read().decode("utf-8", "replace")[-400:] or "ffmpeg failed"
    return True, f"{length:.1f} s"


class SlideshowDialog(QDialog):
    def __init__(self, main, images=None, parent=None):
        super().__init__(parent or main)
        self.main = main
        self.setWindowTitle(tr("Slideshow / film from pictures"))
        self.resize(820, 700)
        self.imgs, self.names = [], []
        v = QVBoxLayout(self)
        v.addWidget(QLabel(tr("Add pictures from anywhere, put them in order and set how long each is shown. The result is a video (MP4, WebM or GIF).")))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([tr("Picture"), tr("Size"), tr("Shown (s)"), tr("Transition to next (s)")])
        self.table.setIconSize(QSize(96, 54))
        self.table.verticalHeader().setDefaultSectionSize(58)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setColumnWidth(0, 300); self.table.setColumnWidth(1, 100); self.table.setColumnWidth(2, 110); self.table.horizontalHeader().setStretchLastSection(True)
        v.addWidget(self.table, 1)
        row = QHBoxLayout()
        for text, fn in ((tr("Add files..."), self.add_files), (tr("Add folder..."), self.add_folder), (tr("Add open tabs"), self.add_tabs),
                         (tr("From clipboard"), self.add_clip), (tr("Up"), lambda: self.move(-1)), (tr("Down"), lambda: self.move(1)),
                         (tr("Remove"), self.remove)):
            b = QPushButton(text); b.clicked.connect(fn); row.addWidget(b)
        v.addLayout(row)
        r2 = QHBoxLayout()
        self.all_s = QDoubleSpinBox(); self.all_s.setRange(0.5, 120); self.all_s.setValue(4.0); self.all_s.setSuffix(" s"); self.all_s.setDecimals(1)
        self.tdur = QDoubleSpinBox(); self.tdur.setRange(0.1, 3.0); self.tdur.setSingleStep(0.1); self.tdur.setDecimals(1); self.tdur.setValue(0.8); self.tdur.setSuffix(" s")
        b = QPushButton(tr("Set all: shown")); b.clicked.connect(self.set_all)
        r2.addWidget(b); r2.addWidget(self.all_s); r2.addWidget(QLabel(tr("transition"))); r2.addWidget(self.tdur); r2.addStretch(1)
        self.total = QLabel(""); r2.addWidget(self.total)
        v.addLayout(r2)
        f = QFormLayout()
        self.size = QComboBox()
        for lbl, w, h in SIZES:
            self.size.addItem(lbl, (w, h))
        self.size.setCurrentIndex(1)
        self.fps = QComboBox()
        for x in (24, 25, 30): self.fps.addItem(f"{x} fps", x)
        self.fps.setCurrentIndex(1)
        self.fit = QComboBox(); self.fit.addItem(tr("Whole picture visible (bars if needed)"), True); self.fit.addItem(tr("Fill the screen (crop the edges)"), False)
        self.bg = QComboBox()
        for lbl, c in ((tr("Black"), "#000000"), (tr("White"), "#ffffff"), (tr("Dark grey"), "#202020")): self.bg.addItem(lbl, c)
        self.motion = QComboBox()
        for k, lbl in MOTIONS: self.motion.addItem(tr(lbl), k)
        self.trans = QComboBox()
        for k, lbl in TRANSITIONS: self.trans.addItem(tr(lbl), k)
        self.trans.setCurrentIndex(1)
        self.trans.currentIndexChanged.connect(self._trans_changed)
        self.fmt = QComboBox(); self.fmt.addItem("MP4", "mp4"); self.fmt.addItem("WebM", "webm"); self.fmt.addItem("GIF", "gif")
        mrow = QHBoxLayout(); self.music = QLineEdit(); self.music.setPlaceholderText(tr("(no music)"))
        bm = QPushButton(tr("Choose...")); bm.clicked.connect(self.pick_music); mrow.addWidget(self.music, 1); mrow.addWidget(bm)
        f.addRow(tr("Video size:"), self.size); f.addRow(tr("Frame rate:"), self.fps); f.addRow(tr("Fit:"), self.fit)
        f.addRow(tr("Background:"), self.bg); f.addRow(tr("Movement:"), self.motion)
        f.addRow(tr("Transition type:"), self.trans)
        f.addRow(tr("Format:"), self.fmt); f.addRow(tr("Music (optional):"), mrow)
        v.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(tr("Create video..."))
        bb.accepted.connect(self.create); bb.rejected.connect(self.reject)
        v.addWidget(bb)
        for i, im in enumerate(images or []):
            self._add(f"{i + 1}", im)
        self._total()

    # ---- list
    def _add(self, name, img):
        if img is None or img.isNull():
            return
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.imgs.append(img.convertToFormat(QImage.Format_ARGB32)); self.names.append(name)
        it = QTableWidgetItem(name)
        it.setIcon(QIcon(QPixmap.fromImage(img.scaled(192, 108, Qt.KeepAspectRatio, Qt.SmoothTransformation))))
        it.setFlags(it.flags() & ~Qt.ItemIsEditable)
        self.table.setItem(r, 0, it)
        sz = QTableWidgetItem(f"{img.width()} x {img.height()}"); sz.setFlags(sz.flags() & ~Qt.ItemIsEditable)
        self.table.setItem(r, 1, sz)
        sp = QDoubleSpinBox(); sp.setRange(0.5, 120); sp.setDecimals(1); sp.setSuffix(" s"); sp.setValue(self.all_s.value())
        sp.valueChanged.connect(self._total)
        self.table.setCellWidget(r, 2, sp)
        tp = QDoubleSpinBox(); tp.setRange(0.0, 5.0); tp.setDecimals(1); tp.setSingleStep(0.1); tp.setSuffix(" s")
        tp.setValue(self.tdur.value()); tp.valueChanged.connect(self._total)
        self.table.setCellWidget(r, 3, tp)
        for rr in range(r + 1):                                   # the last picture has no transition after it
            self.table.cellWidget(rr, 3).setEnabled(rr < r)
        self._total()

    def add_files(self):
        fs, _ = QFileDialog.getOpenFileNames(self, tr("Add pictures"), self.main.cfg.get("last_dir") or "", IMG_FILTER)
        for f in fs:
            self._add(os.path.basename(f), QImage(f))

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, tr("Add folder..."), self.main.cfg.get("last_dir") or "")
        if d:
            exts = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff")
            for f in sorted(os.listdir(d), key=str.lower):
                if f.lower().endswith(exts):
                    self._add(f, QImage(os.path.join(d, f)))

    def add_tabs(self):
        t = self.main.tabs
        for i in range(t.count()):
            w = t.widget(i)
            if hasattr(w, "export_image") and not getattr(w, "is_video", False):
                try:
                    self._add(t.tabText(i).lstrip("* "), w.export_image())
                except Exception:
                    pass

    def add_clip(self):
        im = QApplication.clipboard().image()
        if im.isNull():
            QMessageBox.information(self, self.windowTitle(), tr("There is no picture on the clipboard."))
            return
        self._add(tr("Clipboard"), im)

    def _swap(self, a, b):
        self.imgs[a], self.imgs[b] = self.imgs[b], self.imgs[a]
        self.names[a], self.names[b] = self.names[b], self.names[a]
        for c in (0, 1):
            ia, ib = self.table.takeItem(a, c), self.table.takeItem(b, c)
            self.table.setItem(a, c, ib); self.table.setItem(b, c, ia)
        for c in (2, 3):
            wa, wb = self.table.cellWidget(a, c), self.table.cellWidget(b, c)
            va, vb = wa.value(), wb.value()
            wa.setValue(vb); wb.setValue(va)

    def move(self, d):
        r = self.table.currentRow(); n = r + d
        if r < 0 or not (0 <= n < len(self.imgs)):
            return
        self._swap(r, n)
        self.table.setCurrentCell(n, 0)

    def remove(self):
        for r in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(r)
            del self.imgs[r], self.names[r]
        for rr in range(self.table.rowCount()):
            self.table.cellWidget(rr, 3).setEnabled(rr < self.table.rowCount() - 1)
        self._total()

    def set_all(self):
        for r in range(self.table.rowCount()):
            self.table.cellWidget(r, 2).setValue(self.all_s.value())
            self.table.cellWidget(r, 3).setValue(self.tdur.value())

    def secs(self):
        return [self.table.cellWidget(r, 2).value() for r in range(self.table.rowCount())]

    def _trans_changed(self, *_):
        on = self.trans.currentData() != "none"
        for r in range(self.table.rowCount()):
            self.table.cellWidget(r, 3).setEnabled(on and r < self.table.rowCount() - 1)
        self.tdur.setEnabled(on)
        self._total()

    def tdurs(self):
        if self.trans.currentData() == "none":
            return [0.0] * self.table.rowCount()
        return [self.table.cellWidget(r, 3).value() for r in range(self.table.rowCount())]

    def _total(self, *_):
        s = self.secs()
        t = self.tdurs()[:-1] if s else []
        self.total.setText(f"{len(s)} " + tr("pictures") + f"   -   {sum(s) + sum(t):.1f} s")

    def pick_music(self):
        f, _ = QFileDialog.getOpenFileName(self, tr("Music (optional):"), "", "Audio (*.mp3 *.wav *.m4a *.aac *.ogg *.flac);;All files (*)")
        if f:
            self.music.setText(f)

    # ---- make it
    def create(self):
        if not self.imgs:
            QMessageBox.information(self, self.windowTitle(), tr("Add at least one picture first."))
            return
        fmt = self.fmt.currentData()
        start = os.path.join(self.main.cfg.get("save_dir") or "", "slideshow." + fmt)
        path, _ = QFileDialog.getSaveFileName(self, tr("Create video..."), start, f"{fmt.upper()} (*.{fmt})")
        if not path:
            return
        if not path.lower().endswith("." + fmt):
            path += "." + fmt
        w, h = self.size.currentData()
        o = dict(w=w, h=h, fps=self.fps.currentData(), fit=self.fit.currentData(), bg=self.bg.currentData(),
                 motion=self.motion.currentData(), trans=self.trans.currentData(),
                 fmt=fmt, music=self.music.text().strip(), crf=20, gif_width=800)
        secs = self.secs()
        pd = QProgressDialog(tr("Creating the video..."), tr("Cancel"), 0, 100, self)
        pd.setWindowModality(Qt.WindowModal); pd.setMinimumDuration(0); pd.show()

        def prog(i, n):
            pd.setValue(int(100 * i / max(1, n)))
            QApplication.processEvents()
            return not pd.wasCanceled()
        ok, msg = render(self.imgs, secs, path, o, prog, self.tdurs())
        pd.close()
        if not ok:
            if msg != "Cancelled.":
                QMessageBox.warning(self, self.windowTitle(), msg)
            return
        self.result_path = path
        self.accept()
