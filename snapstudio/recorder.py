"""Screen recording of a region to animated GIF or MP4 (MP4 needs the bundled ffmpeg of imageio-ffmpeg)."""
import os
import subprocess
import time

from PIL import Image
from PySide6.QtCore import QObject, QRect, QThread, QTimer, Signal
from PySide6.QtGui import QImage

from . import imaging, recaudio, recinput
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
    stopping = Signal()            # recording stopped, the file is being finished
    finished = Signal(str, str)    # path or "", message

    def __init__(self, rect: QRect, path: str, fmt="gif", fps=10, max_seconds=60, gif_width=800, parent=None, opts=None):
        super().__init__(parent)
        self.opts = dict(opts or {})
        self.rect, self.path, self.fmt = QRect(rect), path, fmt
        self.video_path = path
        self.tracker = None
        self.sources = []
        self.audio_note = ""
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
            if self.opts.get("audio_mic") or self.opts.get("audio_sys"):
                self.video_path = self.path + ".video.mp4"
            cmd = [exe, "-y", "-loglevel", "error", "-use_wallclock_as_timestamps", "1", "-f", "rawvideo",
                   "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-i", "-", "-vf", f"fps={self.fps}", "-c:v", "libx264",
                   "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", self.video_path]
            flags = 0x08000000 if os.name == "nt" else 0
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
        self.t0 = time.time()
        o = self.opts
        if o.get("clicks") or o.get("keys") or o.get("cursor") or o.get("autozoom_log", True):
            self.tracker = recinput.InputTracker(self.t0, bool(o.get("clicks")), bool(o.get("keys")),
                                                 bool(o.get("keys_all")), bool(o.get("cursor")),
                                                 log=bool(o.get("autozoom_log", True)))
            self.tracker.start()
        if self.fmt == "mp4" and (o.get("audio_mic") or o.get("audio_sys")):
            if not recaudio.available():
                self.audio_note = ("The sound module could not be loaded - recorded without sound. "
                                   "Details: %APPDATA%\\SnapStudio\\audio.log")
            else:
                base = self.path + ".audio"
                if o.get("audio_sys"):
                    self.sources.append(recaudio.system_source(base + "_sys.wav", self.t0, o.get("sys_device", "")))
                if o.get("audio_mic"):
                    self.sources.append(recaudio.mic_source(base + "_mic.wav", self.t0, o.get("mic_device", "")))
                for src in self.sources:
                    src.start()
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
            if self.tracker is not None:
                ev, pos = self.tracker.snapshot()
                recinput.draw_overlay(img, self.rect, t, ev, pos, cursor=bool(self.opts.get("cursor")))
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
        if self.max_seconds and t >= self.max_seconds:
            self.stop("Time limit reached.")

    def stop(self, msg="Recording stopped."):
        if not self.active:
            return
        self.active = False
        self.timer.stop()
        total = time.time() - self.t0
        try:
            if self.tracker is not None:
                self.tracker.stop()
                self._write_events(total)
        except Exception:
            pass
        if self.fmt == "mp4":
            # Finishing (ffmpeg, sound, mux) can take a while: do it off the GUI thread and ALWAYS report back,
            # so the stop bar can never get stuck.
            self.stopping.emit()
            import threading
            threading.Thread(target=self._finalize_mp4, args=(total, msg), daemon=True).start()
        else:
            if not self.frames:
                self.finished.emit("", "No frames captured.")
                return
            self._enc = _GifEncoder(self.frames, self.times, self.path, self)
            self._enc.done.connect(lambda p: self.finished.emit(p, msg + f" {len(self.frames)} frames."))
            self._enc.error.connect(lambda e: self.finished.emit("", f"GIF encoding failed: {e}"))
            self._enc.start()

    def _finalize_mp4(self, total: float, msg: str):
        err = ""
        try:
            try:
                self.proc.stdin.close()
            except Exception:
                pass
            try:
                self.proc.wait(timeout=60)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            try:
                err = self.proc.stderr.read().decode("utf-8", "replace")
            except Exception:
                pass
            ok = os.path.exists(self.video_path) and os.path.getsize(self.video_path) > 0
            if ok and self.sources:
                try:
                    ok, msg = self._add_sound(total, msg)
                except Exception as e:  # noqa - keep the picture even if the sound step fails
                    if os.path.exists(self.video_path) and not os.path.exists(self.path):
                        try:
                            os.replace(self.video_path, self.path)
                        except Exception:
                            pass
                    ok = os.path.exists(self.path)
                    msg += f" No sound: {e}"
            elif ok and self.audio_note:
                msg += " " + self.audio_note
            if ok and not os.path.exists(self.path) and os.path.exists(self.video_path):
                os.replace(self.video_path, self.path)
            self.finished.emit(self.path if ok else "", msg if ok else f"ffmpeg failed: {err[-300:]}")
        except Exception as e:  # noqa
            self.finished.emit(self.path if os.path.exists(self.path) else "", f"Recording finish failed: {e}")

    def _write_events(self, total: float):
        """Pointer track and clicks next to the video (used by Auto-zoom in the video editor)."""
        tr = self.tracker
        if tr is None or not tr.log or not (tr.clicklog or tr.track):
            return
        try:
            import json
            r = self.rect
            rel = lambda x, y: (int(x - r.x()), int(y - r.y()))
            data = {"version": 1, "size": [r.width(), r.height()], "duration": round(total, 3),
                    "clicks": [[c[0], *rel(c[1], c[2]), c[3]] for c in tr.clicklog],
                    "cursor": [[c[0], *rel(c[1], c[2])] for c in tr.track]}
            with open(self.path + ".snapevents.json", "w", encoding="utf-8") as f:
                json.dump(data, f)
        except Exception:
            pass

    def _add_sound(self, total: float, msg: str):
        wavs, errs = [], []
        for src in self.sources:
            path = src.finish(total)
            if path:
                wavs.append((path, src.first_t or 0.0))
            elif src.error:
                errs.append(src.error)
        ok, note = True, ""
        if wavs:
            good, text = recaudio.mux(ffmpeg_exe(), self.video_path, wavs, self.path)
            if good:
                msg += " With sound."
                if all(s.peak < 1e-4 for s in self.sources if s.chunks):
                    msg += " (Only silence was picked up - check the sound device and Windows' microphone privacy setting.)"
            else:
                errs.append(text)
                os.replace(self.video_path, self.path)
        else:
            os.replace(self.video_path, self.path)
        if errs:
            msg += " No sound: " + errs[0][:120]
        for f in [w for w, _ in wavs] + ([self.video_path] if os.path.exists(self.video_path) else []):
            try:
                os.remove(f)
            except OSError:
                pass
        return os.path.exists(self.path), msg

    def first_frame(self) -> QImage:
        return grab_rect_fast(self.rect)


def Qt_Precise():
    from PySide6.QtCore import Qt
    return Qt.PreciseTimer
