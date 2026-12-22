"""Copy / paste annotation objects between tabs, and paste pictures as objects (images and videos)."""
import json
import os

from PySide6.QtCore import QMimeData, QPointF, QRectF
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu

from . import imaging
from .i18n import tr
from .items import ANN_TYPES, item_from_dict, json_dict

MIME = "application/x-snapstudio-objects"
TIME_KEYS = ("t_start", "t_end", "fade_in", "fade_out")


def _geom(it) -> QRectF:
    return it.mapRectToScene(it.shape().boundingRect())


class ObjClipMixin:
    def init_objclip(self):
        self._paste_n = 0

    def _objclip_actions(self):
        A = self._act
        self.a_copyobj = A("Copy objects", self.copy_objects, "Ctrl+Shift+C", None,
                           "Copy the selected annotations - paste them in any image or video tab")
        self.a_pasteobj = A("Paste into the picture", self.paste_into, "Ctrl+Shift+V", None,
                            "Puts the picture on the clipboard, or copied objects, on top of the open picture as an object you can move and resize")
        self.a_insert_pic = A("Insert picture from file...", self.insert_picture_dialog, None, None,
                              "Puts a picture from a file on top of the open picture as an object")

    # ---- pictures as objects
    def clipboard_pictures(self) -> list:
        """The picture on the clipboard, or the picture files copied in Explorer."""
        cb = QApplication.clipboard()
        md = cb.mimeData()
        files = [u.toLocalFile() for u in md.urls() if u.isLocalFile()] if md.hasUrls() else []
        out = [i for i in map(self._read_picture, files) if not i.isNull()]
        if out:
            return out
        img = cb.image()
        return [] if img.isNull() else [img]

    @staticmethod
    def _read_picture(path: str) -> QImage:
        try:
            from PIL import Image, ImageOps
            with Image.open(path) as im:
                return imaging.pil_to_qimage(ImageOps.exif_transpose(im))
        except Exception:
            return QImage(path)

    def can_paste_into(self) -> bool:
        md = QApplication.clipboard().mimeData()
        return md.hasFormat(MIME) or md.hasImage() or md.hasUrls()

    def insert_pictures(self, images: list, tab=None, center=None) -> int:
        """Places the pictures as objects in the given tab (or the current one)."""
        t = tab if tab is not None else self.cur()
        if t is None:
            self.statusBar().showMessage("Open a picture first.", 4000)
            return 0
        if t is not self.cur():
            self.tabs.setCurrentWidget(t)
        n = len(t.paste_pictures(images, center))
        if n:
            self.statusBar().showMessage("Picture pasted. Drag it to move, drag the handles to resize or rotate.", 8000)
        else:
            self.statusBar().showMessage("The picture could not be read.", 5000)
        return n

    def paste_into(self, tab=None, center=None) -> int:
        """Ctrl+Shift+V: copied objects or the picture on the clipboard, into the open picture."""
        if QApplication.clipboard().mimeData().hasFormat(MIME):
            if tab is not None and tab is not self.cur():
                self.tabs.setCurrentWidget(tab)
            return self.paste_objects(center)
        imgs = self.clipboard_pictures()
        if not imgs:
            self.statusBar().showMessage("No image on the clipboard.", 4000)
            return 0
        return self.insert_pictures(imgs, tab, center)

    def insert_picture_dialog(self, center=None):
        if self.cur() is None:
            return 0
        files, _ = QFileDialog.getOpenFileNames(self, "Insert picture", self.cfg.get("last_dir") or "",
                                                "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff *.ico);;All files (*)")
        if not files:
            return 0
        return self.insert_pictures([self._read_picture(f) for f in files], None, center)

    def canvas_menu(self, pos) -> QMenu:
        """Right-click menu on the picture; pos = where in the picture."""
        t = self.cur()
        m = QMenu(self)
        if any(isinstance(i, ANN_TYPES) for i in t.scene.selectedItems()):
            m.addActions([self.a_dup, self.a_copyobj, self.a_front, self.a_back])
            om = m.addMenu("Object: rotate / mirror")
            om.addActions(self.xform_actions[:-1])
            m.addActions([self.a_xreset, self.a_del])
            m.addSeparator()
        m.addAction("Paste here", lambda: self.paste_into(None, pos)).setEnabled(self.can_paste_into())
        m.addAction("Insert picture from file...", lambda: self.insert_picture_dialog(pos))
        m.addSeparator()
        m.addActions([self.a_copy, self.a_paste])
        return m

    def show_canvas_menu(self, pos, global_pos):
        self.canvas_menu(pos).exec(global_pos)

    def copy_objects(self):
        t = self.cur()
        if t is None:
            return
        sel = [i for i in t.scene.selectedItems() if isinstance(i, ANN_TYPES)]
        if not sel:
            self.statusBar().showMessage("Select one or more objects first.", 4000)
            return
        sel.sort(key=lambda i: i.zValue())
        W, H = t.image_size()
        data = {"size": [W, H], "video": bool(getattr(t, "is_video", False)), "items": [json_dict(i.to_dict()) for i in sel]}
        md = QMimeData()
        md.setData(MIME, json.dumps(data).encode("utf-8"))
        QApplication.clipboard().setMimeData(md)
        self._paste_n = 0
        self.statusBar().showMessage(f"Copied {len(sel)} object(s). Paste with Ctrl+Shift+V in any tab.", 5000)

    def paste_objects(self, center=None):
        t = self.cur()
        md = QApplication.clipboard().mimeData()
        if t is None or not md.hasFormat(MIME):
            self.statusBar().showMessage("No copied objects. Select objects and use Ctrl+Shift+C first.", 5000)
            return 0
        data = json.loads(bytes(md.data(MIME)).decode("utf-8"))
        sc = t.scene
        W, H = t.image_size()
        to_video = bool(getattr(t, "is_video", False))
        items = []
        for d in data["items"]:
            d = json.loads(json.dumps(d))
            pr = d.get("props", {})
            if not to_video:
                for k in TIME_KEYS:
                    pr.pop(k, None)
            elif data.get("video"):
                dur = t.info.duration
                if pr.get("t_end") is not None:
                    pr["t_end"] = min(float(pr["t_end"]), dur)
                    pr["t_start"] = min(float(pr.get("t_start", 0)), max(0.0, pr["t_end"] - 0.1))
            it = item_from_dict(d)
            items.append(it)
        sc.clearSelection()
        for it in items:
            it.setZValue(sc.next_z())
            sc.addItem(it)
        union = QRectF()
        for it in items:
            union = union.united(_geom(it))
        sw, sh = data["size"]
        if center is not None:                      # "Paste here"
            dx, dy = center.x() - union.center().x(), center.y() - union.center().y()
        elif (sw, sh) == (W, H):
            self._paste_n += 1
            dx = dy = 24.0 * self._paste_n
        else:                                       # other size: centre it
            self._paste_n = 0
            c, sr = union.center(), QRectF(0, 0, W, H)
            dx, dy = sr.center().x() - c.x(), sr.center().y() - c.y()
            if union.width() > W:
                dx = -union.left()
            if union.height() > H:
                dy = -union.top()
        for it in items:
            it.moveBy(dx, dy)
            it.setSelected(True)
        sc.commit()
        self.statusBar().showMessage(f"Pasted {len(items)} object(s).", 4000)
        return len(items)
