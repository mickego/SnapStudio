"""Capture history: stored on disk (PNG + thumbnail + OCR text) and shown in a sidebar."""
import datetime
import json
import os
import uuid

from PySide6.QtCore import QMimeData, QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QFont, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDockWidget, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QMenu, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .i18n import tr

from . import ocr
from .config import data_dir

THUMB = QSize(120, 80)
DEFAULT_FOLDERS = {"image": "Pictures", "video": "Videos"}


class HistoryStore:
    def __init__(self, folder=None):
        self.dir = folder or (data_dir() / "history")
        os.makedirs(self.dir, exist_ok=True)
        self.index_path = os.path.join(self.dir, "index.json")
        self.entries: list = []
        self.extra_folders: list = []              # folders the user made that may still be empty
        self.folders_path = os.path.join(self.dir, "folders.json")
        self.load()

    def load(self):
        try:
            with open(self.index_path, "r", encoding="utf-8") as f:
                self.entries = [e for e in json.load(f) if os.path.exists(self.path_of(e, "file"))]
        except Exception:
            self.entries = []
        try:
            with open(self.folders_path, "r", encoding="utf-8") as f:
                self.extra_folders = [str(x) for x in json.load(f)]
        except Exception:
            self.extra_folders = []

    # ---- folders
    def folder_of(self, e) -> str:
        return e.get("folder") or DEFAULT_FOLDERS.get(e.get("kind"), "Pictures")

    def folder_names(self) -> list:
        """Folders in order of latest activity, then empty ones the user made."""
        out = []
        for e in self.entries:
            f = self.folder_of(e)
            if f not in out:
                out.append(f)
        for f in self.extra_folders:
            if f not in out:
                out.append(f)
        return out

    def _save_folders(self):
        try:
            with open(self.folders_path, "w", encoding="utf-8") as f:
                json.dump(self.extra_folders, f, ensure_ascii=False)
        except Exception:
            pass

    def make_folder(self, name):
        if name and name not in self.folder_names():
            self.extra_folders.append(name)
            self._save_folders()

    def move_to_folder(self, ids, name):
        self.make_folder(name)
        for i in ids:
            e = self.get(i)
            if e is not None:
                e["folder"] = "" if name == DEFAULT_FOLDERS.get(e.get("kind")) else name
        self.save()

    def rename_folder(self, old, new):
        if not new or new == old:
            return
        for e in self.entries:
            if self.folder_of(e) == old:
                e["folder"] = "" if new == DEFAULT_FOLDERS.get(e.get("kind")) else new
        self.extra_folders = [new if f == old else f for f in self.extra_folders]
        self._save_folders()
        self.save()

    def remove_folder(self, name, delete_items=False):
        """Without delete_items the pictures/videos go back to their automatic folders."""
        for e in list(self.entries):
            if self.folder_of(e) == name:
                if delete_items:
                    self.remove(e["id"])
                else:
                    e["folder"] = ""
        self.extra_folders = [f for f in self.extra_folders if f != name]
        self._save_folders()
        self.save()

    def save(self):
        try:
            with open(self.index_path, "w", encoding="utf-8") as f:
                json.dump(self.entries, f, ensure_ascii=False)
        except Exception:
            pass

    def path_of(self, e, key="file"):
        return os.path.join(self.dir, e[key])

    def add(self, img: QImage, desc: str, kind="image", out_path="", folder="") -> dict:
        eid = uuid.uuid4().hex[:12]
        img.save(os.path.join(self.dir, eid + ".png"), "PNG")
        th = img.scaled(THUMB * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        th.save(os.path.join(self.dir, eid + "_t.jpg"), "JPG", 80)
        e = {"id": eid, "time": datetime.datetime.now().isoformat(timespec="seconds"), "desc": desc,
             "w": img.width(), "h": img.height(), "file": eid + ".png", "thumb": eid + "_t.jpg",
             "text": "", "kind": kind, "out": out_path, "folder": folder}
        self.entries.insert(0, e)
        if folder:
            self.make_folder(folder)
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


class _Tree(QTreeWidget):
    moved = Signal(list, str)

    def __init__(self, store):
        super().__init__()
        self.store = store

    def child_ids(self):
        out = []
        for it in self.selectedItems():
            if it.parent() is not None or it.data(0, Qt.UserRole + 1) is None:
                out.append(it.data(0, Qt.UserRole))
        return [i for i in out if i]

    def mimeData(self, items):
        md = QMimeData()
        urls = []
        for it in items:
            e = self.store.get(it.data(0, Qt.UserRole)) if it.data(0, Qt.UserRole) else None
            if e:
                urls.append(QUrl.fromLocalFile(self.store.path_of(e)))
        md.setUrls(urls)
        return md

    def dragEnterEvent(self, ev):
        if ev.source() is self:
            ev.acceptProposedAction()

    def dragMoveEvent(self, ev):
        if ev.source() is self and self.itemAt(ev.position().toPoint()) is not None:
            ev.acceptProposedAction()
        else:
            ev.ignore()

    def dropEvent(self, ev):
        it = self.itemAt(ev.position().toPoint())
        if ev.source() is self and it is not None:
            folder = it.data(0, Qt.UserRole + 1) or (it.parent().data(0, Qt.UserRole + 1) if it.parent() else None)
            if folder:
                self.moved.emit(self.child_ids(), folder)
        ev.ignore()


class HistoryDock(QDockWidget):
    open_requested = Signal(str)
    merge_requested = Signal(list)
    slideshow_requested = Signal(list)
    save_requested = Signal(list)
    copy_requested = Signal(str)
    ocr_requested = Signal(str)
    studio_requested = Signal(str)
    index_all_requested = Signal()
    insert_requested = Signal(list, object)       # clip ids, tab to paste into
    paste_requested = Signal()                    # clipboard into the open picture

    def __init__(self, store: HistoryStore, parent=None):
        super().__init__("Captures", parent)
        self.setObjectName("HistoryDock")
        self.store = store
        self._collapsed: set = set()
        self.paste_targets = lambda: []           # [(title, tab)], the open one first - set by the main window
        self.can_paste = lambda: False
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 4, 4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search captures and text in images...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        lay.addWidget(self.search)
        top = QHBoxLayout()
        self.group = QCheckBox(tr("Folders"))
        self.group.setChecked(True)
        self.group.setToolTip(tr("Group the captures in folders (Pictures, Videos, series, your own)"))
        self.group.toggled.connect(self.refresh)
        top.addWidget(self.group)
        top.addStretch(1)
        b = QPushButton(tr("New folder..."))
        b.clicked.connect(self.new_folder)
        top.addWidget(b)
        lay.addLayout(top)
        self.list = _Tree(store)
        self.list.setHeaderHidden(True)
        self.list.setIconSize(THUMB)
        self.list.setIndentation(10)
        self.list.setUniformRowHeights(False)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setDragEnabled(True)
        self.list.setAcceptDrops(True)
        self.list.setDragDropMode(QAbstractItemView.DragDrop)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.itemActivated.connect(self._activated)
        self.list.itemCollapsed.connect(lambda it: self._collapsed.add(it.data(0, Qt.UserRole + 1)))
        self.list.itemExpanded.connect(lambda it: self._collapsed.discard(it.data(0, Qt.UserRole + 1)))
        self.list.moved.connect(self.move_ids)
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
        self.setMinimumWidth(210)
        self.refresh()

    def selected_ids(self) -> list:
        return self.list.child_ids()

    def _activated(self, it, _c=0):
        if it.data(0, Qt.UserRole):
            self.open_requested.emit(it.data(0, Qt.UserRole))

    def _make_item(self, e):
        it = QTreeWidgetItem()
        it.setIcon(0, QIcon(QPixmap(self.store.path_of(e, "thumb"))))
        t = e["time"][11:16] + "  " + e["desc"]
        if e.get("kind") == "video":
            t = "▶ " + t
        it.setText(0, t)
        tip = f'{e["desc"]}\n{e["time"].replace("T", " ")}\n{e["w"]} x {e["h"]}'
        if e.get("text"):
            tip += "\n\n" + e["text"][:300]
        it.setToolTip(0, tip)
        it.setData(0, Qt.UserRole, e["id"])
        it.setSizeHint(0, QSize(THUMB.width() + 60, THUMB.height() + 8))
        return it

    def refresh(self, *_):
        sel = set(self.selected_ids())
        self.list.clear()
        q = self.search.text().strip()
        entries = self.store.search(q)
        if self.group.isChecked():
            by = {}
            for e in entries:
                by.setdefault(self.store.folder_of(e), []).append(e)
            names = [n for n in self.store.folder_names() if n in by or not q]
            bold = QFont(); bold.setBold(True)
            for n in names:
                top = QTreeWidgetItem([f"{self._label(n)}  ({len(by.get(n, []))})"])
                top.setData(0, Qt.UserRole + 1, n)
                top.setFont(0, bold)
                top.setFlags(top.flags() & ~Qt.ItemIsDragEnabled)
                self.list.addTopLevelItem(top)
                for e in by.get(n, []):
                    c = self._make_item(e)
                    top.addChild(c)
                    if e["id"] in sel:
                        c.setSelected(True)
                top.setExpanded(bool(q) or n not in self._collapsed)
        else:
            for e in entries:
                c = self._make_item(e)
                self.list.addTopLevelItem(c)
                if e["id"] in sel:
                    c.setSelected(True)
        self.count.setText(f"{len(entries)} of {len(self.store.entries)}")

    @staticmethod
    def _label(name):
        return tr(name) if name in ("Pictures", "Videos") else name

    # ---- folders
    def new_folder(self):
        name, ok = QInputDialog.getText(self, tr("New folder..."), tr("Folder name:"))
        name = name.strip()
        if ok and name:
            ids = self.selected_ids()
            self.store.move_to_folder(ids, name) if ids else self.store.make_folder(name)
            self.refresh()

    def move_ids(self, ids, folder):
        if ids and folder:
            self.store.move_to_folder(ids, folder)
            self.refresh()

    def delete_selected(self):
        for eid in self.selected_ids():
            self.store.remove(eid)
        self.refresh()

    def _folder_menu(self, name, pos):
        m = QMenu(self)
        m.addAction(tr("Select all in this folder"), lambda: self._select_folder(name))
        ids = [e["id"] for e in self.store.entries if self.store.folder_of(e) == name]
        if len(ids) > 1:
            m.addAction(tr("Make a slideshow video of these"), lambda: self.slideshow_requested.emit(ids))
        m.addAction(tr("Rename folder..."), lambda: self._rename(name))
        m.addSeparator()
        m.addAction(tr("Remove folder (keep the pictures)"), lambda: (self.store.remove_folder(name), self.refresh()))
        m.addAction(tr("Delete folder and everything in it"), lambda: self._delete_folder(name, len(ids)))
        m.exec(self.list.mapToGlobal(pos))

    def _select_folder(self, name):
        self.list.clearSelection()
        for i in range(self.list.topLevelItemCount()):
            top = self.list.topLevelItem(i)
            if top.data(0, Qt.UserRole + 1) == name:
                for j in range(top.childCount()):
                    top.child(j).setSelected(True)

    def _rename(self, name):
        new, ok = QInputDialog.getText(self, tr("Rename folder..."), tr("Folder name:"), text=name)
        if ok and new.strip():
            self.store.rename_folder(name, new.strip())
            self.refresh()

    def _delete_folder(self, name, n):
        if QMessageBox.question(self, "SnapStudio", tr("Delete the folder and its {n} item(s)? The original files of series and recordings are not touched.").replace("{n}", str(n))) == QMessageBox.Yes:
            self.store.remove_folder(name, True)
            self.refresh()

    def _menu(self, pos):
        it = self.list.itemAt(pos)
        if it is not None and it.data(0, Qt.UserRole) is None and it.data(0, Qt.UserRole + 1):
            self._folder_menu(it.data(0, Qt.UserRole + 1), pos)
            return
        m = self.clip_menu(self.selected_ids() if it is not None else [])
        m.exec(self.list.mapToGlobal(pos))

    def _paste_actions(self, m, ids):
        """Paste clips, or the clipboard, into a picture that is open."""
        targets = self.paste_targets()
        pics = [i for i in ids if (self.store.get(i) or {}).get("kind", "image") == "image"]
        if pics:
            a = m.addAction("Paste into the open picture", lambda: self.insert_requested.emit(pics, targets[0][1]))
            a.setEnabled(bool(targets))
            if len(targets) > 1:
                sub = m.addMenu("Paste into another open picture")
                for title, tab in targets[1:]:
                    sub.addAction(title.replace("&", "&&"), lambda tab=tab: self.insert_requested.emit(pics, tab))
        a = m.addAction("Paste from the clipboard into the open picture", self.paste_requested.emit)
        a.setEnabled(bool(targets) and self.can_paste())

    def clip_menu(self, ids) -> QMenu:
        m = QMenu(self)
        if not ids:
            self._paste_actions(m, ids)
            return m
        m.addAction("Open", lambda: [self.open_requested.emit(i) for i in ids])
        self._paste_actions(m, ids)
        m.addSeparator()
        if any(e["id"] == ids[0] and e.get("kind", "image") == "image" for e in self.store.entries):
            m.addAction("Open in Image Studio", lambda: self.studio_requested.emit(ids[0]))
        m.addAction("Copy image", lambda: self.copy_requested.emit(ids[0]))
        m.addAction("Read text (OCR)", lambda: self.ocr_requested.emit(ids[0]))
        m.addAction("Save as...", lambda: self.save_requested.emit(ids))
        if len(ids) > 1:
            m.addAction("Merge into one image", lambda: self.merge_requested.emit(ids))
            m.addAction("Make a slideshow video of these", lambda: self.slideshow_requested.emit(ids))
        mv = m.addMenu(tr("Move to folder"))
        for n in self.store.folder_names():
            mv.addAction(self._label(n), lambda n=n: self.move_ids(ids, n))
        mv.addSeparator()
        mv.addAction(tr("New folder..."), self.new_folder)
        m.addSeparator()
        m.addAction("Index text of all captures (for search)", self.index_all_requested.emit)
        m.addAction("Delete", self.delete_selected)
        return m
