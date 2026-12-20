"""Automatic capture series (time-lapse / watch for changes)."""
import os

import numpy as np
from PySide6.QtCore import QObject, QRect, QTimer, Signal
from PySide6.QtGui import QImage, Qt

from . import imaging
from .capture import grab_all, grab_rect, grab_rect_fast, union_rect


class SeriesCapturer(QObject):
    saved = Signal(str, int)
    finished = Signal(str)

    def __init__(self, rect: QRect | None, interval: float, folder: str, fmt="png", quality=90,
                 on_change=False, threshold=2.0, max_count=0, parent=None):
        super().__init__(parent)
        self.rect, self.folder, self.fmt, self.quality = rect, folder, fmt, quality
        self.on_change, self.threshold, self.max_count = on_change, threshold, max_count
        self.timer = QTimer(self)
        self.timer.setInterval(max(200, int(interval * 1000)))
        self.timer.timeout.connect(self.tick)
        self.n = 0
        self.last_sig = None
        os.makedirs(folder, exist_ok=True)

    def start(self):
        self.timer.start()
        self.tick()

    def running(self):
        return self.timer.isActive()

    def stop(self, msg="Series stopped."):
        if self.timer.isActive():
            self.timer.stop()
            self.finished.emit(f"{msg} {self.n} images saved.")

    @staticmethod
    def signature(img: QImage):
        s = img.scaled(64, 64, Qt.IgnoreAspectRatio, Qt.FastTransformation).convertToFormat(QImage.Format_Grayscale8)
        return np.frombuffer(bytes(s.constBits()), dtype=np.uint8).reshape(64, s.bytesPerLine())[:, :64].astype(np.float32)

    def grab(self) -> QImage:
        if self.rect is None:
            shots = grab_all()
            return grab_rect(shots, union_rect(shots))
        return grab_rect_fast(self.rect)

    def tick(self):
        try:
            img = self.grab()
            if self.on_change:
                sig = self.signature(img)
                if self.last_sig is not None and float(np.abs(sig - self.last_sig).mean()) < self.threshold:
                    return
                self.last_sig = sig
            self.n += 1
            import datetime
            name = datetime.datetime.now().strftime("series_%Y-%m-%d_%H-%M-%S") + f"_{self.n:04d}." + self.fmt
            path = os.path.join(self.folder, name)
            imaging.save_image(img, path, quality=self.quality)
            self.saved.emit(path, self.n)
            if self.max_count and self.n >= self.max_count:
                self.stop("Series complete.")
        except Exception as e:  # noqa
            self.stop(f"Series stopped: {e}.")


class ClipSeries(QObject):
    """Every `interval` seconds a short MP4 clip of `clip_seconds` is recorded (no editor, no clicks)."""
    saved = Signal(str, int)
    finished = Signal(str)

    def __init__(self, rect: QRect | None, interval: float, clip_seconds: float, folder: str, rec_opts: dict,
                 max_count=0, parent=None):
        super().__init__(parent)
        self.rect, self.folder, self.opts = rect, folder, dict(rec_opts or {})
        self.clip_seconds = max(1.0, min(float(clip_seconds), max(1.0, interval - 0.5)))
        self.max_count = max_count
        self.timer = QTimer(self)
        self.timer.setInterval(max(1500, int(interval * 1000)))
        self.timer.timeout.connect(self.tick)
        self.n = 0
        self.done = 0
        self.rec = None
        self._stopping = False
        os.makedirs(folder, exist_ok=True)

    def start(self):
        self.timer.start()
        self.tick()

    def running(self):
        return self.timer.isActive()

    def tick(self):
        if self.rec is not None and self.rec.active:
            return                                   # the previous clip is still being recorded
        from .recorder import Recorder
        import datetime
        rect = self.rect
        if rect is None:
            shots = grab_all()
            rect = union_rect(shots)
        self.n += 1
        name = datetime.datetime.now().strftime("clip_%Y-%m-%d_%H-%M-%S") + f"_{self.n:04d}.mp4"
        o = dict(self.opts)
        o.update(clicks=False, keys=False, keys_all=False, autozoom_log=False, audio_mic=False, audio_sys=False)
        rec = Recorder(rect, os.path.join(self.folder, name), "mp4", o.get("fps", 10) or 10, self.clip_seconds, 800, self, opts=o)
        rec.finished.connect(self._clip_done)
        if not rec.start():
            self.stop("Could not record a clip.")
            return
        self.rec = rec
        if self.max_count and self.n >= self.max_count:
            self.timer.stop()                        # the last clip is recorded; finish when it has been saved
            self._stopping = True

    def _clip_done(self, path, msg):
        if path:
            self.done += 1
            self.saved.emit(path, self.done)
        if self._stopping and (self.rec is None or not self.rec.active):
            self._stopping = False
            self.finished.emit(f"Series complete. {self.done} clips saved.")

    def stop(self, msg="Series stopped."):
        was = self.timer.isActive() or self._stopping
        self.timer.stop()
        if self.rec is not None and self.rec.active:
            self.rec.stop("Series stopped.")
        if was:
            self.finished.emit(f"{msg} {self.n} clips recorded.")
