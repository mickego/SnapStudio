"""Capture history: stored on disk (PNG + thumbnail + OCR text) and shown in a sidebar."""
import datetime
import json
import os
import uuid

from PySide6.QtCore import QMimeData, QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QDockWidget, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QPushButton, QVBoxLayout, QWidget)

from . import ocr
from .config import data_dir

THUMB = QSize(150, 100)


class HistoryStore:
    def __init__(self, folder=None):
        self.dir = folder or (data_dir() / "history")
        os.makedirs(self.dir, exist_ok=True)
        self.index_path = os.path.join(self.dir, "index.json")
        self.entries: list = []
        self.load()

    def load(self):
        try:
            with open(self.index_path, "r", encoding="utf-8") as f:
                self.entries = [e for e in json.load(f) if os.path.exists(self.path_of(e, "file"))]
        except Exception:
            self.entries = []

    def save(self):
        try:
            with open(self.index_path, "w", encoding="utf-8") as f:
                json.dump(self.entries, f, ensure_ascii=False)
        except Exception:
            pass

    def path_of(self, e, key="file"):
        return os.path.join(self.dir, e[key])

    def add(self, img: QImage, desc: str, kind="image", out_path="") -> dict:
        eid = uuid.uuid4().hex[:12]
        img.save(os.path.join(self.dir, eid + ".png"), "PNG")
        th = img.scaled(THUMB * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        th.save(os.path.join(self.dir, eid + "_t.jpg"), "JPG", 80)
        e = {"id": eid, "time": datetime.datetime.now().isoformat(timespec="seconds"), "desc": desc,
             "w": img.width(), "h": img.height(), "file": eid + ".png", "thumb": eid + "_t.jpg",
             "text": "", "kind": kind, "out": out_path}
        self.entries.insert(0, e)
        self.save()
        return e

    def get(self, eid):
        return next((e for e in self.entries if e["id"] == eid), None)

    def image(self, e) -> QImage:
        return QImage(self.path_of(e))

    def set_text(self, eid, text):
        e = self.get(eid)
        if e is not None:
            e["text"] = text
            e["indexed"] = True
            self.save()

    def remove(self, eid):
        e = self.get(eid)
        if not e:
            return
        for k in ("file", "thumb"):
            try:
                os.remove(self.path_of(e, k))
            except OSError:
                pass
        self.entries.remove(e)
        self.save()

    def clear(self):
        for e in list(self.entries):
            self.remove(e["id"])

    def prune(self, max_items: int):
        while len(self.entries) > max(10, max_items):
            self.remove(self.entries[-1]["id"])

    def search(self, q: str) -> list:
        words = [w for w in q.lower().split() if w]
        if not words:
            return list(self.entries)
        out = []
        for e in self.entries:
            hay = (e["desc"] + " " + e.get("text", "") + " " + e["time"]).lower()
            if all(w in hay for w in words):
                out.append(e)
        return out


class TextIndexer(QThread):
    indexed = Signal(str, str)

    def __init__(self, store: HistoryStore, cfg, parent=None):
        super().__init__(parent)
        self.store, self.cfg = store, cfg
        self.queue = []

    def enqueue(self, eid):
        if eid not in self.queue:
            self.queue.append(eid)
        if not self.isRunning():
            self.start()

    def run(self):
        while self.queue:
            eid = self.queue.pop(0)
            e = self.store.get(eid)
            if not e or e.get("kind") != "image":
                continue
            try:
                r = ocr.recognize(self.store.image(e), self.cfg.get("ocr.engine"), self.cfg.get("ocr.lang"),
                                  self.cfg.get("ocr.tesseract_path"), self.cfg.get("ocr.upscale"))
                self.indexed.emit(eid, r.text)
            except Exception:
                self.indexed.emit(eid, "")


class _List(QListWidget):
    def __init__(self, store):
        super().__init__()
        self.store = store

    def mimeData(self, items):
        md = QMimeData()
        urls = []
        for it in items:
            e = self.store.get(it.data(Qt.UserRole))
            if e:
                urls.append(QUrl.fromLocalFile(self.store.path_of(e)))
        md.setUrls(urls)
        return md


class HistoryDock(QDockWidget):
    open_requested = Signal(str)
    merge_requested = Signal(list)
    slideshow_requested = Signal(list)
    save_requested = Signal(list)
    copy_requested = Signal(str)
    ocr_requested = Signal(str)
    index_all_requested = Signal()

    def __init__(self, store: HistoryStore, parent=None):
        super().__init__("Captures", parent)
        self.setObjectName("HistoryDock")
        self.store = store
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 4, 4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search captures and text in images...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        lay.addWidget(self.search)
        self.list = _List(store)
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(THUMB)
        self.list.setGridSize(QSize(THUMB.width() + 14, THUMB.height() + 38))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setWordWrap(True)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setDragEnabled(True)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.itemActivated.connect(lambda it: self.open_requested.emit(it.data(Qt.UserRole)))
        lay.addWidget(self.list, 1)
        self.count = QLabel("")
        lay.addWidget(self.count)
        row = QHBoxLayout()
        for lbl, fn in (("Merge", lambda: self.merge_requested.emit(self.selected_ids())),
                        ("Save...", lambda: self.save_requested.emit(self.selected_ids())),
                        ("Delete", self.delete_selected)):
            b = QPushButton(lbl)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.setWidget(w)
        self.setMinimumWidth(190)
        self.refresh()

    def selected_ids(self) -> list:
        return [it.data(Qt.UserRole) for it in self.list.selectedItems()]

    def refresh(self, *_):
        self.list.clear()
        entries = self.store.search(self.search.text())
        for e in entries:
            it = QListWidgetItem()
            pm = QPixmap(self.store.path_of(e, "thumb"))
            it.setIcon(QIcon(pm))
            t = e["time"][11:16] + "  " + e["desc"]
            if e.get("kind") == "video":
                t = "▶ " + t
            it.setText(t)
            tip = f'{e["desc"]}\n{e["time"].replace("T", " ")}\n{e["w"]} x {e["h"]}'
            if e.get("text"):
                tip += "\n\n" + e["text"][:300]
            it.setToolTip(tip)
            it.setData(Qt.UserRole, e["id"])
            it.setSizeHint(QSize(THUMB.width() + 12, THUMB.height() + 36))
            self.list.addItem(it)
        self.count.setText(f"{len(entries)} of {len(self.store.entries)}")

    def delete_selected(self):
        for eid in self.selected_ids():
            self.store.remove(eid)
        self.refresh()

    def _menu(self, pos):
        ids = self.selected_ids()
        if not ids:
            return
        m = QMenu(self)
        m.addAction("Open", lambda: [self.open_requested.emit(i) for i in ids])
        m.addAction("Copy image", lambda: self.copy_requested.emit(ids[0]))
        m.addAction("Read text (OCR)", lambda: self.ocr_requested.emit(ids[0]))
        m.addAction("Save as...", lambda: self.save_requested.emit(ids))
        if len(ids) > 1:
            m.addAction("Merge into one image", lambda: self.merge_requested.emit(ids))
            m.addAction("Make a slideshow video of these", lambda: self.slideshow_requested.emit(ids))
        m.addSeparator()
        m.addAction("Index text of all captures (for search)", self.index_all_requested.emit)
        m.addAction("Delete", self.delete_selected)
        m.exec(self.list.mapToGlobal(pos))
