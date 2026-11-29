"""Auto-zoom: turn the clicks and pointer movements saved with a screen recording into zoom regions."""
import json
import os

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel,
                               QVBoxLayout)

from .i18n import tr
from .vidzoom import default_rect

SUFFIX = ".snapevents.json"


def events_path(video_path: str) -> str:
    return video_path + SUFFIX


def load_events(video_path: str, W: int, H: int):
    """Clicks and pointer track scaled to the video size, or None when there is nothing saved."""
    p = events_path(video_path)
    if not os.path.exists(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            d = json.load(f)
        sw, sh = d.get("size", [W, H])
        sx, sy = W / max(1, sw), H / max(1, sh)
        clicks = [(c[0], c[1] * sx, c[2] * sy, c[3]) for c in d.get("clicks", [])]
        cursor = [(c[0], c[1] * sx, c[2] * sy) for c in d.get("cursor", [])]
        return {"clicks": clicks, "cursor": cursor, "duration": d.get("duration", 0.0)}
    except Exception:
        return None


def _clamp(cx, cy, w, h, W, H):
    return min(max(w / 2, cx), W - w / 2), min(max(h / 2, cy), H - h / 2)


def zooms_from_clicks(ev, W, H, factor=2.0, duration=None, lead=0.9, tail=1.4, gap=3.0, buttons="LR"):
    """One zoom per group of clicks that follow each other within `gap` seconds; the camera moves between them."""
    clicks = [c for c in ev["clicks"] if c[3] in buttons]
    clicks.sort()
    groups, cur = [], []
    for c in clicks:
        if cur and c[0] - cur[-1][0] > gap:
            groups.append(cur)
            cur = []
        cur.append(c)
    if cur:
        groups.append(cur)
    w = W / factor
    h = w * H / W
    out = []
    for g in groups:
        t0 = max(0.0, g[0][0] - lead)
        t1 = g[-1][0] + tail
        if duration:
            t1 = min(duration, t1)
        if t1 - t0 < 1.2:
            continue
        keys = []
        for c in g:
            cx, cy = _clamp(c[1], c[2], w, h, W, H)
            if keys and abs(cx - keys[-1][1]) < w * 0.12 and abs(cy - keys[-1][2]) < h * 0.12:
                continue                              # almost the same place: no need to move
            keys.append([round(c[0] - 0.05, 2), round(cx, 1), round(cy, 1)])
        keys[0][0] = round(t0 + 0.5, 2)               # settled on the first click before it happens
        out.append({"t0": round(t0, 2), "t1": round(t1, 2), "ease": 0.5, "a": default_rect(W, H, factor, keys[0][1], keys[0][2]),
                    "b": None, "keys": keys})
    # merge groups that would leave only a tiny gap of the full picture
    merged = []
    for z in out:
        if merged and z["t0"] - merged[-1]["t1"] < 1.0:
            m = merged[-1]
            m["t1"] = z["t1"]
            m["keys"] += [k for k in z["keys"]]
        else:
            merged.append(z)
    return merged


def zooms_from_cursor(ev, W, H, factor=2.0, duration=None, dead=0.55, min_step=0.9):
    """The camera follows the pointer, but only moves when the pointer leaves a calm middle area."""
    pts = ev["cursor"]
    if len(pts) < 3:
        return []
    w = W / factor
    h = w * H / W
    # smooth the track a little
    sm = []
    for i, p in enumerate(pts):
        seg = pts[max(0, i - 2):i + 3]
        sm.append((p[0], sum(q[1] for q in seg) / len(seg), sum(q[2] for q in seg) / len(seg)))
    t_end = duration or pts[-1][0]
    cx, cy = _clamp(sm[0][1], sm[0][2], w, h, W, H)
    keys = [[round(sm[0][0] + 0.6, 2), round(cx, 1), round(cy, 1)]]
    last_t = keys[0][0]
    for t, x, y in sm:
        if t < keys[0][0]:
            continue
        if (abs(x - cx) > w / 2 * dead or abs(y - cy) > h / 2 * dead) and t - last_t >= min_step:
            cx, cy = _clamp(x, y, w, h, W, H)
            keys.append([round(t + 0.35, 2), round(cx, 1), round(cy, 1)])
            last_t = t
    return [{"t0": round(max(0.0, sm[0][0]), 2), "t1": round(t_end, 2), "ease": 0.8,
             "a": default_rect(W, H, factor, keys[0][1], keys[0][2]), "b": None, "keys": keys}]


class AutoZoomDialog(QDialog):
    def __init__(self, ev, W, H, duration, parent=None):
        super().__init__(parent)
        self.ev, self.W, self.H, self.duration = ev, W, H, duration
        self.setWindowTitle(tr("Auto-zoom"))
        lay = QVBoxLayout(self)
        n = len(ev["clicks"])
        lay.addWidget(QLabel(tr("The recording saved {n} click(s) and the pointer movements. SnapStudio can create zoom areas from them. "
                                "You can change or remove every zoom afterwards under Zoom...").replace("{n}", str(n))))
        f = QFormLayout()
        self.mode = QComboBox()
        self.mode.addItem(tr("Zoom in at every click"), "clicks")
        self.mode.addItem(tr("Follow the mouse pointer"), "cursor")
        self.factor = QDoubleSpinBox()
        self.factor.setRange(1.2, 6)
        self.factor.setSingleStep(0.25)
        self.factor.setValue(2.0)
        self.factor.setSuffix(" x")
        self.replace = QCheckBox(tr("Replace the zooms I already made"))
        self.replace.setChecked(True)
        f.addRow(tr("Method:"), self.mode)
        f.addRow(tr("Zoom level:"), self.factor)
        f.addRow(self.replace)
        lay.addLayout(f)
        self.info = QLabel("")
        lay.addWidget(self.info)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.mode.currentIndexChanged.connect(self._preview)
        self.factor.valueChanged.connect(self._preview)
        self._preview()

    def zooms(self):
        fn = zooms_from_clicks if self.mode.currentData() == "clicks" else zooms_from_cursor
        return fn(self.ev, self.W, self.H, self.factor.value(), self.duration)

    def _preview(self, *_):
        z = self.zooms()
        self.info.setText(tr("This will create {n} zoom(s).").replace("{n}", str(len(z))))
