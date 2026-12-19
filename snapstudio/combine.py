"""Combine several images into one picture (stacked, side by side or in a grid) or into a multi-page PDF."""
import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox, QVBoxLayout)

from . import imaging
from .i18n import tr


def combine(images: list, mode: str = "v", cols: int = 2, gap: int = 12, margin: int = 12,
            bg: str = "#ffffff", equalize: bool = True) -> QImage:
    """mode: 'v' stacked, 'h' side by side, 'g' grid. equalize scales pictures to the same width (v) / height (h)."""
    imgs = [i.convertToFormat(QImage.Format_ARGB32) for i in images if i is not None and not i.isNull()]
    if not imgs:
        return QImage()
    if equalize and mode in ("v", "h"):
        key = (lambda i: i.width()) if mode == "v" else (lambda i: i.height())
        target = max(key(i) for i in imgs)
        out = []
        for i in imgs:
            if key(i) != target:
                i = i.scaledToWidth(target, Qt.SmoothTransformation) if mode == "v" else i.scaledToHeight(target, Qt.SmoothTransformation)
            out.append(i)
        imgs = out
    if mode == "v":
        cols = 1
    elif mode == "h":
        cols = len(imgs)
    cols = max(1, min(cols, len(imgs)))
    rows = [imgs[i:i + cols] for i in range(0, len(imgs), cols)]
    colw = [max((r[c].width() for r in rows if c < len(r)), default=0) for c in range(cols)]
    rowh = [max(i.height() for i in r) for r in rows]
    W = margin * 2 + sum(colw) + gap * (cols - 1)
    H = margin * 2 + sum(rowh) + gap * (len(rows) - 1)
    out = QImage(W, H, QImage.Format_ARGB32)
    out.fill(QColor(0, 0, 0, 0) if bg == "transparent" else QColor(bg))
    p = QPainter(out)
    y = margin
    for r, row in enumerate(rows):
        x = margin
        for c, im in enumerate(row):
            p.drawImage(x + (colw[c] - im.width()) // 2, y + (rowh[r] - im.height()) // 2, im)
            x += colw[c] + gap
        y += rowh[r] + gap
    p.end()
    return out


def save_pdf(images: list, path: str, a4: bool = False) -> None:
    """One picture per page. With a4=True every picture is fitted on an A4 page (portrait or landscape)."""
    from PIL import Image
    pages = []
    for q in images:
        im = imaging.qimage_to_pil(q)
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.getchannel("A"))
        if a4:
            land = bg.width > bg.height
            pw, ph = (1754, 1240) if land else (1240, 1754)
            k = min((pw - 120) / bg.width, (ph - 120) / bg.height, 1.0)
            if k < 1.0:
                bg = bg.resize((max(1, int(bg.width * k)), max(1, int(bg.height * k))), Image.LANCZOS)
            page = Image.new("RGB", (pw, ph), (255, 255, 255))
            page.paste(bg, ((pw - bg.width) // 2, 60))
            bg = page
        pages.append(bg)
    if not pages:
        raise ValueError("No pictures")
    pages[0].save(path, "PDF", save_all=True, append_images=pages[1:], resolution=150.0 if a4 else 100.0)


class CombineDialog(QDialog):
    """result_image is set when the user chose 'Create picture'."""

    def __init__(self, main, parent=None):
        super().__init__(parent or main)
        self.main = main
        self.result_image = None
        self.setWindowTitle(tr("Combine images / PDF"))
        self.resize(760, 560)
        self.items = []                            # [(name, QImage)]
        v = QVBoxLayout(self)
        v.addWidget(QLabel(tr("Add pictures, put them in order, then create one picture or a PDF with one picture per page.")))
        self.list = QListWidget()
        self.list.setIconSize(QSize(120, 72))
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
        v.addWidget(self.list, 1)
        row = QHBoxLayout()
        for text, fn in ((tr("Add files..."), self.add_files), (tr("Add open tabs"), self.add_tabs),
                         (tr("From clipboard"), self.add_clip), (tr("Up"), lambda: self.move(-1)),
                         (tr("Down"), lambda: self.move(1)), (tr("Remove"), self.remove)):
            b = QPushButton(text); b.clicked.connect(fn); row.addWidget(b)
        v.addLayout(row)
        f = QFormLayout()
        self.mode = QComboBox()
        self.mode.addItem(tr("Stacked (top to bottom)"), "v")
        self.mode.addItem(tr("Side by side"), "h")
        self.mode.addItem(tr("Grid"), "g")
        self.cols = QSpinBox(); self.cols.setRange(1, 12); self.cols.setValue(2)
        self.gap = QSpinBox(); self.gap.setRange(0, 200); self.gap.setValue(12); self.gap.setSuffix(" px")
        self.bg = QComboBox()
        for lbl, val in ((tr("White"), "#ffffff"), (tr("Black"), "#000000"), (tr("Light grey"), "#e9ecf1"), (tr("Transparent"), "transparent")):
            self.bg.addItem(lbl, val)
        self.eq = QCheckBox(tr("Make the pictures the same width / height")); self.eq.setChecked(True)
        self.a4 = QCheckBox(tr("PDF: fit every picture on an A4 page"))
        f.addRow(tr("Layout:"), self.mode); f.addRow(tr("Columns (grid):"), self.cols)
        f.addRow(tr("Spacing:"), self.gap); f.addRow(tr("Background:"), self.bg)
        f.addRow(self.eq); f.addRow(self.a4)
        v.addLayout(f)
        row = QHBoxLayout(); row.addStretch(1)
        b1 = QPushButton(tr("Create picture")); b1.setDefault(True); b1.clicked.connect(self.make_image)
        b2 = QPushButton(tr("Save as PDF...")); b2.clicked.connect(self.make_pdf)
        b3 = QPushButton(tr("Close")); b3.clicked.connect(self.reject)
        row.addWidget(b1); row.addWidget(b2); row.addWidget(b3)
        v.addLayout(row)

    # ---- list handling
    def _add(self, name, img):
        if img is None or img.isNull():
            return
        self.items.append((name, img))
        it = QListWidgetItem(f"{name}   {img.width()} x {img.height()}")
        it.setIcon(QIcon(QPixmap.fromImage(img.scaled(240, 144, Qt.KeepAspectRatio, Qt.SmoothTransformation))))
        self.list.addItem(it)

    def add_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, tr("Add pictures"), self.main.cfg.get("last_dir") or "", imaging.OPEN_FILTER)
        for f in files:
            q = QImage(f)
            self._add(os.path.basename(f), q)

    def add_tabs(self):
        t = self.main.tabs
        for i in range(t.count()):
            w = t.widget(i)
            if hasattr(w, "export_image"):
                try:
                    self._add(t.tabText(i).lstrip("* "), w.export_image())
                except Exception:
                    pass

    def add_clip(self):
        img = QApplication.clipboard().image()
        if img.isNull():
            QMessageBox.information(self, tr("Combine images / PDF"), tr("There is no picture on the clipboard."))
            return
        self._add(tr("Clipboard"), img)

    def move(self, d):
        r = self.list.currentRow()
        n = r + d
        if r < 0 or not (0 <= n < len(self.items)):
            return
        self.items[r], self.items[n] = self.items[n], self.items[r]
        it = self.list.takeItem(r)
        self.list.insertItem(n, it)
        self.list.setCurrentRow(n)

    def remove(self):
        for r in sorted({i.row() for i in self.list.selectedIndexes()}, reverse=True):
            self.list.takeItem(r)
            del self.items[r]

    def _images(self):
        if not self.items:
            QMessageBox.information(self, tr("Combine images / PDF"), tr("Add at least one picture first."))
            return None
        return [i for _, i in self.items]

    def make_image(self):
        imgs = self._images()
        if imgs is None:
            return
        self.result_image = combine(imgs, self.mode.currentData(), self.cols.value(), self.gap.value(), self.gap.value(),
                                    self.bg.currentData(), self.eq.isChecked())
        self.accept()

    def make_pdf(self):
        imgs = self._images()
        if imgs is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, tr("Save as PDF..."), os.path.join(self.main.cfg.get("save_dir") or "", "pictures.pdf"), "PDF (*.pdf)")
        if not path:
            return
        try:
            save_pdf(imgs, path, self.a4.isChecked())
        except Exception as e:  # noqa
            QMessageBox.warning(self, tr("Save as PDF..."), str(e))
            return
        QMessageBox.information(self, tr("Save as PDF..."), tr("Saved: ") + path)
