"""Dialog 'Use on several pictures': the same adjustments on many files. The originals are never changed."""
import os

from PIL import Image, ImageOps
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
                               QProgressBar, QPushButton, QVBoxLayout)

from . import imaging
from . import studio_engine as E
from .i18n import tr
from .jobs import Job

FORMATS = {".png": "png", ".jpg": "jpg", ".jpeg": "jpg", ".webp": "webp", ".bmp": "bmp", ".tif": "tiff", ".tiff": "tiff"}


def free_name(folder: str, stem: str, ext: str) -> str:
    n, path = 1, os.path.join(folder, stem + ext)
    while os.path.exists(path):
        n += 1
        path = os.path.join(folder, f"{stem}_{n}{ext}")
    return path


def run_batch(files, params, folder, fmt="", cancel=lambda: False, progress=lambda i: None) -> tuple:
    """Returns ([written files], [(file, reason)]). fmt '' keeps the format of each file (PNG if it can't be written)."""
    done, bad = [], []
    os.makedirs(folder, exist_ok=True)
    for i, f in enumerate(files):
        if cancel():
            break
        progress(i)
        try:
            with Image.open(f) as im:
                dpi = im.info.get("dpi", (96, 96))[0]
                im = ImageOps.exif_transpose(im).convert("RGBA")
            out = E.process_pil(im, params)
            stem, ext = os.path.splitext(os.path.basename(f))
            kind = fmt or FORMATS.get(ext.lower(), "png")
            path = free_name(folder, stem + "_studio", {"jpg": ".jpg", "tiff": ".tif"}.get(kind, "." + kind))
            done.append(E.save_export(out, path, kind, 95, max(1, round(float(dpi) or 96))))
        except Exception as e:  # noqa - one broken file must not stop the others
            bad.append((f, str(e)))
    return done, bad


class _Sig(QObject):
    at = Signal(int)


class BatchDialog(QDialog):
    def __init__(self, choices, folder, parent=None):
        """choices: [(name, params)]"""
        super().__init__(parent)
        self.setWindowTitle(tr("Use on several pictures"))
        self.resize(620, 480)
        self.job, self.stop = None, False
        self.sig = _Sig()
        lay = QVBoxLayout(self)
        r = QHBoxLayout()
        r.addWidget(QLabel(tr("Adjustments to use:")))
        self.c_set = QComboBox()
        self.c_set.setProperty("i18n_items", True)
        for name, p in choices:
            self.c_set.addItem(name, p)
        r.addWidget(self.c_set, 1)
        lay.addLayout(r)
        self.files = QListWidget()
        self.files.setSelectionMode(QListWidget.ExtendedSelection)
        lay.addWidget(self.files, 1)
        r = QHBoxLayout()
        self.b_add = QPushButton(tr("Add pictures...")); self.b_add.clicked.connect(self.add)
        self.b_del = QPushButton(tr("Remove selected")); self.b_del.clicked.connect(self.remove)
        r.addWidget(self.b_add); r.addWidget(self.b_del); r.addStretch(1)
        lay.addLayout(r)
        r = QHBoxLayout()
        r.addWidget(QLabel(tr("Save in:")))
        self.folder = QLineEdit(folder)
        r.addWidget(self.folder, 1)
        b = QPushButton(tr("Choose folder...")); b.clicked.connect(self.pick)
        r.addWidget(b)
        self.c_fmt = QComboBox()
        for lbl, k in ((tr("Same format"), ""), ("PNG", "png"), ("JPEG", "jpg"), ("WebP", "webp")):
            self.c_fmt.addItem(lbl, k)
        r.addWidget(self.c_fmt)
        lay.addLayout(r)
        n = QLabel(tr("The originals are not changed. The new files get _studio at the end of the name."))
        n.setWordWrap(True)
        lay.addWidget(n)
        self.bar = QProgressBar(); self.bar.hide()
        lay.addWidget(self.bar)
        r = QHBoxLayout()
        r.addStretch(1)
        self.b_close = QPushButton(tr("Close")); self.b_close.clicked.connect(self.reject)
        self.b_go = QPushButton(tr("Start")); self.b_go.setDefault(True); self.b_go.clicked.connect(self.start)
        r.addWidget(self.b_close); r.addWidget(self.b_go)
        lay.addLayout(r)
        self.sig.at.connect(self.bar.setValue)

    def paths(self):
        return [self.files.item(i).text() for i in range(self.files.count())]

    def add_files(self, files):
        have = set(self.paths())
        self.files.addItems([f for f in files if f not in have])

    def add(self):
        files, _ = QFileDialog.getOpenFileNames(self, tr("Add pictures..."), "", imaging.OPEN_FILTER)
        self.add_files(files)

    def remove(self):
        for it in self.files.selectedItems():
            self.files.takeItem(self.files.row(it))

    def pick(self):
        d = QFileDialog.getExistingDirectory(self, tr("Choose folder..."), self.folder.text())
        if d:
            self.folder.setText(d)

    def start(self):
        files, folder = self.paths(), self.folder.text().strip()
        if not files or not folder:
            QMessageBox.information(self, "SnapStudio", tr("Add pictures and choose a folder first."))
            return
        self.stop = False
        p, fmt = self.c_set.currentData(), self.c_fmt.currentData()
        self.bar.setRange(0, len(files)); self.bar.setValue(0); self.bar.show()
        self._lock(True)
        self.job = Job(lambda: run_batch(files, p, folder, fmt, lambda: self.stop, self.sig.at.emit), parent=self)
        self.job.done.connect(self._done)
        self.job.error.connect(lambda m: self._done(([], [(folder, m)])))
        self.job.start()

    def _lock(self, on):
        for w in (self.b_go, self.b_add, self.b_del, self.c_set, self.c_fmt, self.folder):
            w.setEnabled(not on)
        self.b_close.setText(tr("Cancel") if on else tr("Close"))

    def _done(self, res):
        done, bad = res
        self.job.wait()
        self.job = None
        self._lock(False)
        self.bar.hide()
        msg = tr("{n} picture(s) saved in {f}").replace("{n}", str(len(done))).replace("{f}", self.folder.text())
        if bad:
            msg += "\n\n" + tr("Could not be processed:") + "\n" + "\n".join(f"{os.path.basename(f)}: {e}" for f, e in bad[:10])
        QMessageBox.information(self, "SnapStudio", msg)

    def reject(self):
        if self.job is not None:              # Cancel / Esc / the window's X: finish the picture in progress, then stop
            self.stop = True
            return
        super().reject()
