"""Project files (.snapproj): save an image or video editing session and continue later.

Image project: the picture (PNG, embedded) + every annotation object.
Video project: a link to the video file + annotations with timing, trim, speed segments, zooms and tracking."""
import base64
import json
import os

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QFileDialog, QMessageBox

from . import vidgrade
from .items import item_from_dict

EXT = ".snapproj"
VERSION = 1


def _png_b64(img: QImage) -> str:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return base64.b64encode(bytes(ba)).decode("ascii")


def _img_from_b64(s: str) -> QImage:
    img = QImage()
    img.loadFromData(base64.b64decode(s), "PNG")
    return img


def tab_to_dict(tab, project_path: str) -> dict:
    sc = tab.scene
    items = [i.to_dict() for i in sc.ann_items()]
    d = {"app": "SnapStudio", "version": VERSION, "title": tab.title_text, "step": sc.step, "items": items}
    if getattr(tab, "is_video", False):
        base = os.path.dirname(os.path.abspath(project_path))
        try:
            rel = os.path.relpath(tab.path, base)
        except ValueError:                           # other drive on Windows
            rel = ""
        d.update(type="video", video=os.path.abspath(tab.path), video_rel=rel,
                 size=[tab.info.w, tab.info.h], duration=tab.info.duration,
                 trim=[tab.trim_in, tab.trim_out], t=tab.t,
                 speed=[list(s) for s in tab.speed_segments], markers=list(getattr(tab, "markers", [])),
                 zooms=[dict(z) for z in tab.zooms], grades=vidgrade.to_json(tab.grades))
    else:
        d.update(type="image", image=_png_b64(sc.base_image), size=[sc.base_image.width(), sc.base_image.height()])
    return d


def write(path: str, data: dict):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def read(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    if d.get("app") != "SnapStudio" or d.get("type") not in ("image", "video"):
        raise ValueError("Not a SnapStudio project file.")
    return d


def find_video(d: dict, project_path: str) -> str:
    base = os.path.dirname(os.path.abspath(project_path))
    cands = [d.get("video", "")]
    if d.get("video_rel"):
        cands.insert(0, os.path.normpath(os.path.join(base, d["video_rel"])))
    cands.append(os.path.join(base, os.path.basename(d.get("video", ""))))
    for c in cands:
        if c and os.path.exists(c):
            return c
    return ""


def fill_items(tab, items: list):
    sc = tab.scene
    for it in list(sc.ann_items()):
        sc.removeItem(it)
    for d in items:
        it = item_from_dict(d)
        sc.addItem(it)
        sc._z = max(sc._z, it.zValue())
    sc.update()


class ProjectMixin:
    def _project_actions(self):
        A = self._act
        self.a_saveproj = A("Save project...", lambda: self.save_project(), "Ctrl+Shift+P", None,
                            "Save this image or video with all objects, zooms and speed settings so you can continue later")
        self.a_saveproj_as = A("Save project as...", lambda: self.save_project(True))
        self.a_openproj = A("Open project...", self.open_project_dialog, "Ctrl+Alt+O", None,
                            "Open a SnapStudio project file (.snapproj)")

    def save_project(self, save_as=False) -> bool:
        t = self.cur()
        if t is None:
            return False
        path = getattr(t, "project_path", None)
        if save_as or not path:
            start = path or os.path.join(os.path.dirname(t.path) if t.path else self.cfg.get("last_dir") or "",
                                         os.path.splitext(t.title_text.lstrip("* "))[0] + EXT)
            path, _ = QFileDialog.getSaveFileName(self, "Save project", start, "SnapStudio project (*" + EXT + ")")
            if not path:
                return False
            if not path.lower().endswith(EXT):
                path += EXT
        try:
            write(path, tab_to_dict(t, path))
        except Exception as e:  # noqa
            QMessageBox.critical(self, "Save failed", str(e))
            return False
        t.project_path = path
        t.mark_saved()
        self.cfg.add_recent(path)
        self.statusBar().showMessage(f"Project saved: {path}", 6000)
        return True

    def open_project_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open project", self.cfg.get("last_dir") or "",
                                              "SnapStudio project (*" + EXT + ")")
        if path:
            self.open_project(path)

    def open_project(self, path: str):
        try:
            d = read(path)
        except Exception as e:  # noqa
            QMessageBox.warning(self, "Open project", f"Could not open the project:\n{path}\n\n{e}")
            return None
        for i in range(self.tabs.count()):
            tb = self.tabs.widget(i)
            if getattr(tb, "project_path", None) and os.path.normcase(tb.project_path) == os.path.normcase(path):
                self.tabs.setCurrentIndex(i)
                return tb
        if d["type"] == "image":
            img = _img_from_b64(d["image"])
            if img.isNull():
                QMessageBox.warning(self, "Open project", "The picture inside the project could not be read.")
                return None
            t = self.new_tab(img, d.get("title") or os.path.basename(path), None)
            fill_items(t, d.get("items", []))
            t.scene.step = d.get("step", t.scene.step)
        else:
            video = find_video(d, path)
            if not video:
                QMessageBox.information(self, "Open project",
                                        f"The video file was not found:\n{d.get('video', '')}\n\nPick it manually.")
                video, _ = QFileDialog.getOpenFileName(self, "Find the video", os.path.dirname(path),
                                                       "Video (*.mp4 *.mov *.mkv *.avi *.webm *.gif);;All files (*)")
                if not video:
                    return None
            t = self.open_video(video)
            if t is None:
                return None
            fill_items(t, d.get("items", []))
            dur = t.info.duration
            t.trim_in = min(max(0.0, d.get("trim", [0, dur])[0]), dur)
            t.trim_out = min(max(t.trim_in, d.get("trim", [0, dur])[1]), dur)
            t.speed_segments = [tuple(s) for s in d.get("speed", [])]
            t.markers = [float(x) for x in d.get("markers", [])]
            t.zooms = [dict(z) for z in d.get("zooms", [])]
            t.set_grades(vidgrade.from_json(d.get("grades"), dur))
            t.timeline.update()
            t._update_labels()
            t.seek_to(min(max(0.0, d.get("t", 0.0)), dur))
        t.scene.commit()
        t.project_path = path
        t.title_text = os.path.basename(path)
        t.mark_saved()
        self.cfg.add_recent(path)
        self.cfg.set("last_dir", os.path.dirname(path))
        self.show_front()
        return t
