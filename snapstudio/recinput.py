"""Mouse / keyboard tracking and on-screen overlays for screen recordings.

Windows only (polls GetAsyncKeyState / GetCursorPos - no hooks, no admin rights).  On other systems the tracker
is silent.  The overlay painter is plain Qt and works everywhere (used by the tests)."""
import math
import threading
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF

from . import winapi

CLICK_SECONDS = 0.55
KEY_SECONDS = 1.4

_SPECIAL = {0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x1B: "Esc", 0x20: "Space", 0x21: "PgUp", 0x22: "PgDn",
            0x23: "End", 0x24: "Home", 0x25: "←", 0x26: "↑", 0x27: "→", 0x28: "↓", 0x2C: "PrtSc", 0x2D: "Ins",
            0x2E: "Del", 0x5B: "Win", 0x5C: "Win"}
_MODS = {0x10: "Shift", 0x11: "Ctrl", 0x12: "Alt"}
_OEM = {0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/", 0xC0: "`", 0xDB: "[", 0xDC: "\\", 0xDD: "]",
        0xDE: "'"}


def key_name(vk: int) -> str:
    if vk in _SPECIAL:
        return _SPECIAL[vk]
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk)
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}"
    if 0x60 <= vk <= 0x69:
        return f"Num{vk - 0x60}"
    return _OEM.get(vk, "")


def combo_label(vk: int, ctrl: bool, alt: bool, shift: bool, win: bool, shortcuts_only: bool) -> str:
    """Text to show for one key press, or '' when it should not be shown (typing in shortcuts-only mode)."""
    name = key_name(vk)
    if not name or vk in _MODS:
        return ""
    is_special = vk in _SPECIAL or 0x70 <= vk <= 0x87
    if shortcuts_only and not (ctrl or alt or win or is_special):
        return ""
    if shortcuts_only and vk in (0x08, 0x20, 0x09) and not (ctrl or alt or win):
        return ""                                   # space / backspace / tab alone would reveal typing rhythm only
    parts = (["Ctrl"] if ctrl else []) + (["Alt"] if alt else []) + (["Shift"] if shift and (ctrl or alt or win or is_special) else []) \
        + (["Win"] if win else []) + [name]
    return " + ".join(parts)


class InputTracker:
    """Polls the mouse and keyboard on a background thread and keeps a time-stamped event list."""

    def __init__(self, t0: float, clicks=True, keys=False, keys_all=False, cursor=True, hz=90, log=False):
        self.t0, self.clicks, self.keys, self.keys_all, self.cursor = t0, clicks, keys, keys_all, cursor
        self.log = log                 # keep a plain click / cursor log for auto-zoom
        self.clicklog: list = []       # [t, x, y, button]
        self.track: list = []          # [t, x, y] ~10 per second, only when the pointer moved
        self._last_track = (-1.0, -1, -1)
        self.hz = hz
        self.events: list = []         # ("click", t, x, y, button) | ("key", t, label)
        self.pos = (0, 0)
        self._stop = threading.Event()
        self._th = None
        self._lock = threading.Lock()
        self._typed = ""
        self._typed_t = 0.0

    def start(self):
        if not winapi.IS_WIN:
            return
        self._th = threading.Thread(target=self._run, daemon=True)
        self._th.start()

    def stop(self):
        self._stop.set()
        if self._th is not None:
            self._th.join(0.5)

    def snapshot(self):
        with self._lock:
            return self.events[-40:], self.pos

    def add(self, ev):
        with self._lock:
            self.events.append(ev)

    def _run(self):
        down = set()
        step = 1.0 / self.hz
        while not self._stop.is_set():
            t = time.time() - self.t0
            try:
                self.pos = winapi.cursor_pos()
                if self.log and t - self._last_track[0] >= 0.1 and self.pos != self._last_track[1:]:
                    self._last_track = (t, self.pos[0], self.pos[1])
                    self.track.append([round(t, 3), self.pos[0], self.pos[1]])
                if self.clicks or self.log:
                    for vk, b in ((0x01, "L"), (0x02, "R"), (0x04, "M")):
                        d = winapi.key_down(vk)
                        if d and vk not in down:
                            if self.clicks:
                                self.add(("click", t, self.pos[0], self.pos[1], b))
                            if self.log:
                                self.clicklog.append([round(t, 3), self.pos[0], self.pos[1], b])
                        (down.add if d else down.discard)(vk)
                if self.keys:
                    ctrl, alt, shift = (winapi.key_down(v) for v in (0x11, 0x12, 0x10))
                    win = winapi.key_down(0x5B) or winapi.key_down(0x5C)
                    for vk in range(0x08, 0x88):
                        if vk in _MODS:
                            continue
                        d = winapi.key_down(vk)
                        if d and vk not in down:
                            self._on_key(t, vk, ctrl, alt, shift, win)
                        (down.add if d else down.discard)(vk)
                    for vk in (0xBA, 0xBB, 0xBC, 0xBD, 0xBE, 0xBF, 0xC0, 0xDB, 0xDC, 0xDD, 0xDE):
                        d = winapi.key_down(vk)
                        if d and vk not in down:
                            self._on_key(t, vk, ctrl, alt, shift, win)
                        (down.add if d else down.discard)(vk)
            except Exception:
                pass
            time.sleep(step)

    def _on_key(self, t, vk, ctrl, alt, shift, win):
        if self.keys_all and not (ctrl or alt or win):
            name = key_name(vk)
            if len(name) == 1:
                ch = name if shift or not name.isalpha() else name.lower()
                self._typed = (self._typed if t - self._typed_t < 1.5 else "") + ch
                self._typed_t = t
                self.add(("key", t, self._typed[-24:]))
                return
            if vk == 0x20:
                self._typed += " "
                self._typed_t = t
                self.add(("key", t, self._typed[-24:]))
                return
        label = combo_label(vk, ctrl, alt, shift, win, shortcuts_only=not self.keys_all)
        if label:
            self.add(("key", t, label))


# ------------------------------------------------------------------------------ overlay painting
def _arrow(p: QPainter, x: float, y: float, s: float):
    poly = QPolygonF([QPointF(0, 0), QPointF(0, 17), QPointF(4.2, 13.2), QPointF(7.2, 20), QPointF(10, 18.8),
                      QPointF(7.2, 12.2), QPointF(12.5, 12.2)])
    p.save()
    p.translate(x, y)
    p.scale(s, s)
    p.setPen(QPen(QColor(0, 0, 0, 230), 1.4))
    p.setBrush(QColor(255, 255, 255, 245))
    p.drawPolygon(poly)
    p.restore()


def draw_overlay(img, rect, t: float, events, pos, cursor=True, scale=1.0):
    """Paints cursor, click rings and key labels onto img (the captured region, physical px)."""
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    s = max(0.8, scale)
    for ev in events:
        if ev[0] == "click" and 0 <= t - ev[1] <= CLICK_SECONDS:
            k = (t - ev[1]) / CLICK_SECONDS
            cx, cy = ev[2] - rect.x(), ev[3] - rect.y()
            col = {"L": QColor(255, 204, 0), "R": QColor(80, 160, 255), "M": QColor(120, 220, 140)}.get(ev[4], QColor(255, 204, 0))
            r = (10 + 26 * k) * s
            col.setAlpha(int(230 * (1 - k)))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(col, 4 * s * (1 - 0.5 * k)))
            p.drawEllipse(QPointF(cx, cy), r, r)
            fill = QColor(col)
            fill.setAlpha(int(70 * (1 - k)))
            p.setBrush(fill)
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(cx, cy), r * 0.6, r * 0.6)
    keys = [e for e in events if e[0] == "key" and 0 <= t - e[1] <= KEY_SECONDS]
    if keys:
        ev = keys[-1]
        age = t - ev[1]
        alpha = 1.0 if age < KEY_SECONDS - 0.35 else max(0.0, (KEY_SECONDS - age) / 0.35)
        f = QFont("Segoe UI")
        f.setBold(True)
        f.setPixelSize(max(14, int(22 * s)))
        p.setFont(f)
        tw = p.fontMetrics().horizontalAdvance(ev[2])
        pad = 14 * s
        w, h = tw + 2 * pad, p.fontMetrics().height() + 12 * s
        box = QRectF((img.width() - w) / 2, img.height() - h - 24 * s, w, h)
        path = QPainterPath()
        path.addRoundedRect(box, h / 2.6, h / 2.6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 22, 28, int(215 * alpha)))
        p.drawPath(path)
        p.setPen(QColor(255, 255, 255, int(255 * alpha)))
        p.drawText(box, Qt.AlignCenter, ev[2])
    if cursor and pos is not None:
        cx, cy = pos[0] - rect.x(), pos[1] - rect.y()
        if -20 <= cx <= img.width() and -20 <= cy <= img.height():
            _arrow(p, cx, cy, s)
    p.end()
