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
