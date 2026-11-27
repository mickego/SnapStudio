"""Screen recording of a region to animated GIF or MP4 (MP4 needs the bundled ffmpeg of imageio-ffmpeg)."""
import os
import subprocess
import time

from PIL import Image
from PySide6.QtCore import QObject, QRect, QThread, QTimer, Signal
from PySide6.QtGui import QImage

from . import imaging
from .capture import grab_rect_fast


def ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


class _GifEncoder(QThread):
    done = Signal(str)
    error = Signal(str)

    def __init__(self, frames, times, path, parent=None):
        super().__init__(parent)
        self.frames, self.times, self.path = frames, times, path

    def run(self):
        try:
            pal = [f.convert("RGB").quantize(128, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
                   for f in self.frames]
            dur = [max(20, int((self.times[i + 1] - self.times[i]) * 1000)) for i in range(len(self.times) - 1)]
            dur.append(dur[-1] if dur else 100)
            pal[0].save(self.path, save_all=True, append_images=pal[1:], duration=dur, loop=0, disposal=1)
            self.done.emit(self.path)
        except Exception as e:  # noqa
            self.error.emit(str(e))


class Recorder(QObject):
    tick = Signal(float)
    finished = Signal(str, str)    # path or "", message

    def __init__(self, rect: QRect, path: str, fmt="gif", fps=10, max_seconds=60, gif_width=800, parent=None):
        super().__init__(parent)
        self.rect, self.path, self.fmt = QRect(rect), path, fmt
        if fmt == "mp4":   # even dimensions for yuv420p
            self.rect.setWidth(self.rect.width() & ~1)
            self.rect.setHeight(self.rect.height() & ~1)
        self.fps, self.max_seconds, self.gif_width = max(1, fps), max_seconds, gif_width
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt_Precise())
        self.timer.setInterval(int(1000 / self.fps))
        self.timer.timeout.connect(self._grab)
        self.frames, self.times = [], []
        self.t0 = 0.0
        self.proc = None
        self.active = False
        self._enc = None

    def start(self):
        if self.fmt == "mp4":
            exe = ffmpeg_exe()
            if not exe:
                self.finished.emit("", "MP4 needs the 'imageio-ffmpeg' package (pip install imageio-ffmpeg).")
                return False
            w, h = self.rect.width(), self.rect.height()
            cmd = [exe, "-y", "-loglevel", "error", "-use_wallclock_as_timestamps", "1", "-f", "rawvideo",
                   "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-i", "-", "-vf", f"fps={self.fps}", "-c:v", "libx264",
                   "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", self.path]
            flags = 0x08000000 if os.name == "nt" else 0
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
        self.t0 = time.time()
        self.active = True
        self.timer.start()
        self._grab()
        return True

    def _grab(self):
        if not self.active:
            return
        t = time.time() - self.t0
        try:
            img = grab_rect_fast(self.rect)
            if self.fmt == "mp4":
                if img.size() != self.rect.size():
                    img = img.scaled(self.rect.size())
                self.proc.stdin.write(imaging.qimage_to_np(img).tobytes())
            else:
                im = imaging.qimage_to_pil(img).convert("RGB")
                if im.width > self.gif_width:
                    im = im.resize((self.gif_width, int(im.height * self.gif_width / im.width)), Image.BILINEAR)
                self.frames.append(im)
                self.times.append(t)
        except Exception as e:  # noqa
            self.stop(f"Recording error: {e}")
            return
        self.tick.emit(t)
        if t >= self.max_seconds:
            self.stop("Time limit reached.")

    def stop(self, msg="Recording stopped."):
        if not self.active:
            return
        self.active = False
        self.timer.stop()
        if self.fmt == "mp4":
            try:
                self.proc.stdin.close()
                self.proc.wait(timeout=60)
                err = self.proc.stderr.read().decode("utf-8", "replace")
            except Exception as e:  # noqa
                err = str(e)
            ok = os.path.exists(self.path) and os.path.getsize(self.path) > 0
            self.finished.emit(self.path if ok else "", msg if ok else f"ffmpeg failed: {err[-300:]}")
        else:
            if not self.frames:
                self.finished.emit("", "No frames captured.")
                return
            self._enc = _GifEncoder(self.frames, self.times, self.path, self)
            self._enc.done.connect(lambda p: self.finished.emit(p, msg + f" {len(self.frames)} frames."))
            self._enc.error.connect(lambda e: self.finished.emit("", f"GIF encoding failed: {e}"))
            self._enc.start()

    def first_frame(self) -> QImage:
        return grab_rect_fast(self.rect)


def Qt_Precise():
    from PySide6.QtCore import Qt
    return Qt.PreciseTimer
