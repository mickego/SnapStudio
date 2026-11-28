"""Copy / paste annotation objects between tabs (images and videos)."""
import json

from PySide6.QtCore import QMimeData, QPointF, QRectF
from PySide6.QtWidgets import QApplication

from .items import ANN_TYPES, item_from_dict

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
        self.a_pasteobj = A("Paste objects", self.paste_objects, "Ctrl+Shift+V", None,
                            "Paste annotations copied from another tab")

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
        data = {"size": [W, H], "video": bool(getattr(t, "is_video", False)), "items": [i.to_dict() for i in sel]}
        md = QMimeData()
        md.setData(MIME, json.dumps(data).encode("utf-8"))
        QApplication.clipboard().setMimeData(md)
        self._paste_n = 0
        self.statusBar().showMessage(f"Copied {len(sel)} object(s). Paste with Ctrl+Shift+V in any tab.", 5000)

    def paste_objects(self):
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
        if (sw, sh) == (W, H):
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
