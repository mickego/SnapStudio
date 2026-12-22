"""Video engine: probing, frame access (seek / streaming) and exporting with ffmpeg (imageio-ffmpeg binary).

No Qt widgets here - only QImage and threads, so it can be tested headless.
"""
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

VIDEO_EXTS = ("mp4", "m4v", "mov", "mkv", "avi", "webm", "wmv", "gif")
VIDEO_FILTER = "Video (" + " ".join(f"*.{e}" for e in VIDEO_EXTS) + ")"
_NOWIN = 0x08000000 if os.name == "nt" else 0


def ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def is_video(path: str) -> bool:
    return os.path.splitext(path)[1].lower().lstrip(".") in VIDEO_EXTS


@dataclass
class VideoInfo:
    path: str
    w: int
    h: int
    fps: float
    duration: float
    has_audio: bool

    @property
    def frames(self) -> int:
        return max(1, int(round(self.duration * self.fps)))

    @property
    def frame_bytes(self) -> int:
        return self.w * self.h * 4


def _run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, creationflags=_NOWIN, **kw)


def probe(path: str) -> VideoInfo:
    exe = ffmpeg_exe()
    if not exe:
        raise RuntimeError("Video editing needs the 'imageio-ffmpeg' package (pip install imageio-ffmpeg).")
    err = _run([exe, "-hide_banner", "-i", path]).stderr.decode("utf-8", "replace")
    vline = next((ln for ln in err.splitlines() if "Video:" in ln and "Stream #" in ln), None)
    if not vline:
        raise RuntimeError("No video stream found in the file.")
    m = re.search(r"[ ,](\d{2,5})x(\d{2,5})[ ,\[]", vline.split("Video:", 1)[1] + " ")
    if not m:
        raise RuntimeError("Could not read the video size.")
    w, h = int(m.group(1)), int(m.group(2))
    mf = re.search(r"([\d.]+) fps", vline) or re.search(r"([\d.]+) tbr", vline)
    fps = float(mf.group(1)) if mf else 25.0
    if fps <= 0 or fps > 240:
        fps = 25.0
    rot = re.search(r"rotation of (-?[\d.]+) degrees", err) or re.search(r"rotate\s*:\s*(-?\d+)", err)
    if rot and abs(int(float(rot.group(1)))) % 180 == 90:
        w, h = h, w
    md = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    dur = int(md.group(1)) * 3600 + int(md.group(2)) * 60 + float(md.group(3)) if md else 0.0
    if dur <= 0:   # e.g. some GIFs: decode once to measure
        scan = _run([exe, "-hide_banner", "-i", path, "-f", "null", "-"]).stderr.decode("utf-8", "replace")
        ts = re.findall(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", scan)
        if ts:
            a = ts[-1]
            dur = int(a[0]) * 3600 + int(a[1]) * 60 + float(a[2])
    if dur <= 0:
        raise RuntimeError("Could not read the video length.")
    return VideoInfo(path, w, h, fps, dur, "Audio:" in err)


def _read_cmd(info: VideoInfo, start=0.0, duration=None, frames=None):
    cmd = [ffmpeg_exe(), "-loglevel", "error", "-ss", f"{max(0.0, start):.3f}", "-i", info.path]
    if duration:
        cmd += ["-t", f"{duration:.3f}"]
    if frames:
        cmd += ["-frames:v", str(frames)]
    cmd += ["-an", "-vf", f"fps={info.fps:g}", "-f", "rawvideo", "-pix_fmt", "bgra", "-"]
    return cmd


def read_exact(stream, buf: bytearray) -> bool:
    mv = memoryview(buf)
    got, n = 0, len(buf)
    while got < n:
        r = stream.readinto(mv[got:])
        if not r:
            return False
        got += r
    return True


def frame_stream(stream, info: VideoInfo, start: float, grade=None, skip=None):
    """Yields (number, time, frame). grade(t, buf) -> buf changes the frames on several threads, in order.
    Frames for which skip(number, time) is true come as None."""
    def read(i):
        buf = bytearray(info.frame_bytes)
        if not read_exact(stream, buf):
            return None
        t = start + i / info.fps
        return i, t, None if skip and skip(i, t) else buf
    i = 0
    if grade is None:
        while (x := read(i)) is not None:
            yield x
            i += 1
        return
    workers = max(1, min(8, os.cpu_count() or 1))
    if info.frame_bytes > 20_000_000:                    # 4K: each frame needs a lot of memory
        workers = min(workers, 4)
    with ThreadPoolExecutor(workers) as pool:
        waiting, more = deque(), True
        try:
            while more or waiting:
                while more and len(waiting) < workers + 1:
                    x = read(i)
                    if x is None:
                        more = False
                        break
                    waiting.append((x[0], x[1], pool.submit(grade, x[1], x[2]) if x[2] is not None else None))
                    i += 1
                if waiting:
                    n, t, f = waiting.popleft()
                    yield n, t, f.result() if f else None
        finally:
            for _n, _t, f in waiting:
                if f:
                    f.cancel()


def image_from_buf(buf: bytearray, w: int, h: int) -> QImage:
    return QImage(buf, w, h, w * 4, QImage.Format_ARGB32)


def read_frame(info: VideoInfo, t: float) -> QImage | None:
    """One frame at time t (blocking, ~0.1-0.3 s)."""
    t = min(max(0.0, t), max(0.0, info.duration - 0.5 / info.fps))
    p = subprocess.Popen(_read_cmd(info, t, frames=1), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         creationflags=_NOWIN)
    buf = bytearray(info.frame_bytes)
    ok = read_exact(p.stdout, buf)
    try:
        p.stdout.close()
        p.kill()
    except Exception:
        pass
    p.wait()
    if not ok:
        return None
    return image_from_buf(buf, info.w, info.h).copy()


class SeekWorker(QThread):
    """Latest-request-wins frame fetching for scrubbing."""
    frame = Signal(float, QImage)

    def __init__(self, info: VideoInfo, parent=None):
        super().__init__(parent)
        self.info = info
        self._req = None
        self._lock = threading.Lock()
        self._ev = threading.Event()
        self._quit = False

    def request(self, t: float):
        with self._lock:
            self._req = t
        self._ev.set()

    def stop(self):
        self._quit = True
        self._ev.set()
        self.wait(3000)

    def run(self):
        while not self._quit:
            self._ev.wait()
            self._ev.clear()
            if self._quit:
                break
            with self._lock:
                t, self._req = self._req, None
            if t is None:
                continue
            try:
                img = read_frame(self.info, t)
            except Exception:
                img = None
            if img is not None and not self._quit:
                self.frame.emit(t, img)


class PlayThread(QThread):
    """Streams decoded frames from `start` into a small queue (the GUI picks frames by wall clock)."""

    def __init__(self, info: VideoInfo, start: float, end: float, parent=None, grade=None):
        super().__init__(parent)
        self.grade = grade
        self.info, self.start_t, self.end_t = info, start, end
        self.q: queue.Queue = queue.Queue(maxsize=4)
        self._stop = False
        self.proc = None

    def stop(self):
        self._stop = True
        try:
            if self.proc:
                self.proc.kill()
        except Exception:
            pass
        self.wait(3000)

    def run(self):
        info = self.info
        try:
            self.proc = subprocess.Popen(_read_cmd(info, self.start_t, max(0.05, self.end_t - self.start_t)),
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_NOWIN)
            t0 = None

            def late(i, t):                              # the computer can't keep up: leave out frames, stay in time
                return t0 is not None and i / info.fps < time.monotonic() - t0 - 0.1 and i % 6 != 0
            for i, _t, buf in frame_stream(self.proc.stdout, info, self.start_t, self.grade, late if self.grade else None):
                if self._stop:
                    break
                if buf is None:
                    continue
                t0 = t0 or time.monotonic()
                while not self._stop:
                    try:
                        self.q.put((i, buf), timeout=0.05)
                        break
                    except queue.Full:
                        continue
        except Exception:
            pass
        finally:
            while not self._stop:
                try:
                    self.q.put(None, timeout=0.05)
                    break
                except queue.Full:
                    continue
            try:
                self.proc.kill()
            except Exception:
                pass


# ------------------------------------------------------------------------------ time model
def item_alpha(props: dict, t: float, duration: float) -> float:
    """Visibility/opacity (0..1) of an annotation at time t: window, base opacity and fade in/out."""
    ts = float(props.get("t_start", 0.0))
    te = float(props.get("t_end", duration))
    if t < ts - 1e-6 or t > te + 1e-6:
        return 0.0
    a = max(0.0, min(1.0, props.get("opacity", 100) / 100.0))
    fi, fo = float(props.get("fade_in", 0.0)), float(props.get("fade_out", 0.0))
    if fi > 0:
        a *= min(1.0, max(0.0, (t - ts) / fi))
    if fo > 0:
        a *= min(1.0, max(0.0, (te - t) / fo))
    return a


# ------------------------------------------------------------------------------ export
@dataclass
class ExportOptions:
    fmt: str = "mp4"          # mp4 | webm | gif
    crf: int = 20
    audio: bool = True
    gif_fps: int = 15
    gif_width: int = 800
    t_in: float = 0.0
    t_out: float = 0.0
    speed: float = 1.0        # 0.33 = three times slower, 2 = twice as fast
    smooth: bool = False      # interpolate frames when slowing down (slower to export)
    segments: tuple = ()      # ((from, to, speed), ...) in source seconds; override `speed` inside their range
    join: str = "none"        # what happens where a cut is closed: none | dissolve | flash | black
    join_dur: float = 0.4     # length of that transition in seconds


def atempo_chain(sp: float) -> str:
    parts = []
    while sp > 2.0:
        parts.append(2.0); sp /= 2.0
    while sp < 0.5:
        parts.append(0.5); sp /= 0.5
    parts.append(sp)
    return ",".join(f"atempo={p:.5f}" for p in parts)


def build_speed_map(t_in: float, t_out: float, base: float, segs) -> list:
    """Cover [t_in, t_out] with (from, to, speed) pieces in source seconds; gaps get the base speed."""
    base = min(max(base, 0.05), 20.0)
    clean = []
    for a, b, sp in sorted(segs or ()):
        a, b = max(a, t_in), min(b, t_out)
        if b - a > 0.02:
            clean.append((a, b, 0.0 if sp <= 0.0 else min(max(sp, 0.05), 20.0)))   # speed 0 = cut this part out
    out, cur = [], t_in
    for a, b, sp in clean:
        a = max(a, cur)
        if b <= a:
            continue
        if a > cur + 1e-6:
            out.append((cur, a, base))
        out.append((a, b, sp))
        cur = b
    if cur < t_out - 1e-6:
        out.append((cur, t_out, base))
    return out or [(t_in, t_out, base)]


def blend_join(buf, base, a: float):
    """Mix a frame (BGRA bytearray) towards `base` (previous frame bytes, "flash" = white, "black"); a = weight of buf."""
    import numpy as np
    cur = np.frombuffer(buf, dtype=np.uint8)
    ai = int(min(max(a, 0.0), 1.0) * 256)
    if isinstance(base, str):
        v = 255 if base == "flash" else 0
        b = np.full(cur.shape, v, dtype=np.uint16)
        b[3::4] = 255
    else:
        b = np.frombuffer(base, dtype=np.uint8).astype(np.uint16)
    out = (b * (256 - ai) + cur.astype(np.uint16) * ai) >> 8
    buf[:] = out.astype(np.uint8).tobytes()


def out_length(speed_map) -> float:
    return sum((b - a) / s for a, b, s in speed_map if s > 0)


def cut_ranges(speed_map) -> list:
    return [(a, b) for a, b, s in speed_map if s <= 0]


def write_cmd(info: VideoInfo, out: str, o: ExportOptions):
    exe = ffmpeg_exe()
    full = build_speed_map(o.t_in, o.t_out, o.speed, o.segments)
    smap = [x for x in full if x[2] > 0]                  # parts that are kept (source seconds)
    retime = not (len(full) == 1 and abs(full[0][2] - 1.0) < 1e-3)
    out_fps = info.fps if o.fmt != "gif" else min(info.fps, o.gif_fps)
    cmd = [exe, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{info.w}x{info.h}",
           "-r", f"{info.fps:g}", "-i", "-"]
    use_audio = o.audio and info.has_audio and o.fmt != "gif"
    if use_audio:
        cmd += ["-i", info.path]
    cmd += ["-map", "0:v"]
    if use_audio:
        n = len(smap)
        parts = [f"[1:a:0]asplit={n}" + "".join(f"[s{k}]" for k in range(n))] if n > 1 else []
        flags, prev_cut = [], False                      # tiny fades next to a cut remove clicks
        for i, (a, b, sp) in enumerate(full):
            if sp <= 0:
                prev_cut = True
                continue
            nxt = full[i + 1][2] <= 0 if i + 1 < len(full) else False
            flags.append((prev_cut, nxt))
            prev_cut = False
        for k, (a, b, sp) in enumerate(smap):
            src = f"[s{k}]" if n > 1 else "[1:a:0]"
            tempo = "" if abs(sp - 1.0) < 1e-3 else "," + atempo_chain(sp)
            ln = (b - a) / sp
            fi, fo = flags[k]
            if fi and ln > 0.1:
                tempo += ",afade=t=in:d=0.03"
            if fo and ln > 0.1:
                tempo += f",afade=t=out:st={ln - 0.03:.4f}:d=0.03"
            lab = f"[a{k}]" if n > 1 else "[aout]"
            parts.append(f"{src}atrim=start={a:.4f}:end={b:.4f},asetpts=PTS-STARTPTS{tempo}{lab}")
        if n > 1:
            parts.append("".join(f"[a{k}]" for k in range(n)) + f"concat=n={n}:v=0:a=1[aout]")
        cmd += ["-filter_complex", ";".join(parts), "-map", "[aout]"]
    vf = []
    if retime:
        cum, pieces, cutacc = 0.0, [], 0.0
        for a, b, sp in full:                             # cut parts are dropped before ffmpeg: use "closed up" time
            if sp <= 0:
                cutacc += b - a
                continue
            pieces.append((a - o.t_in - cutacc, b - o.t_in - cutacc, sp, cum))
            cum += (b - a) / sp
        a, b, sp, c0 = pieces[-1]
        e = f"{c0:.6f}+(T-{a:.6f})/{sp:.6f}"
        for a, b, sp, c0 in reversed(pieces[:-1]):
            e = f"if(lt(T,{b:.6f}),{c0:.6f}+(T-{a:.6f})/{sp:.6f},{e})"
        vf.append(f"setpts='({e})/TB'")
        if o.smooth and any(sp < 0.99 for _, _, sp in smap):
            vf.append(f"minterpolate=fps={out_fps:g}:mi_mode=mci:mc_mode=aobmc:vsbmc=1")
    vf.append(f"fps={out_fps:g}")
    if o.fmt == "gif":
        w = min(o.gif_width, info.w)
        vf.append(f"scale={w}:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=192[p];"
                  f"[b][p]paletteuse=dither=bayer:bayer_scale=4")
        cmd += ["-vf", ",".join(vf), "-loop", "0"]
    elif o.fmt == "webm":
        vf.append("pad=ceil(iw/2)*2:ceil(ih/2)*2")
        cmd += ["-vf", ",".join(vf), "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", str(o.crf + 10),
                "-row-mt", "1", "-deadline", "good", "-cpu-used", "4"]
        if use_audio:
            cmd += ["-c:a", "libopus", "-b:a", "128k"]
    else:
        vf.append("pad=ceil(iw/2)*2:ceil(ih/2)*2")
        cmd += ["-vf", ",".join(vf), "-c:v", "libx264", "-preset", "veryfast", "-crf", str(o.crf),
                "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
        if use_audio:
            cmd += ["-c:a", "aac", "-b:a", "160k"]
    if retime or use_audio:
        cmd += ["-t", f"{out_length(smap) + 0.02:.3f}"]
    cmd += [out]
    return cmd


class Exporter:
    """Reads source frames, lets `compose(t, image) -> None` paint overlays into them, writes the result.

    compose runs in the calling thread (Qt scene rendering must stay on the GUI thread);
    `tick(i, n)` may return False to cancel. `grade(t, buf) -> buf` changes the picture before the overlays are painted;
    it runs on other threads.
    """

    def __init__(self, info: VideoInfo, out: str, o: ExportOptions, compose, tick=None, grade=None):
        self.info, self.out, self.o, self.compose, self.tick, self.grade = info, out, o, compose, tick, grade

    def run(self) -> tuple[bool, str]:
        info, o = self.info, self.o
        dur = max(0.05, o.t_out - o.t_in)
        n = max(1, int(round(dur * info.fps)))
        errf = tempfile.TemporaryFile()
        reader = subprocess.Popen(_read_cmd(info, o.t_in, dur), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  creationflags=_NOWIN)
        writer = subprocess.Popen(write_cmd(info, self.out, o), stdin=subprocess.PIPE, stderr=errf,
                                  creationflags=_NOWIN)
        cancelled, problem, frames = False, "", None
        try:
            cuts = cut_ranges(build_speed_map(o.t_in, o.t_out, o.speed, o.segments))
            jn = o.join if cuts else "none"
            k = max(1, int(round(o.join_dur * info.fps)))
            prev_cut, left, base, last = False, 0, None, None
            frames = frame_stream(reader.stdout, info, o.t_in, self.grade,
                                  lambda i, t: any(a - 1e-6 <= t < b - 1e-6 for a, b in cuts))
            for i, t, buf in frames:
                if i >= n:
                    break
                if buf is None:                          # this frame is cut out
                    prev_cut = True
                    if self.tick and self.tick(i + 1, n) is False:
                        cancelled = True
                        break
                    continue
                self.compose(t, buf)
                if prev_cut and jn != "none":
                    left = k
                    base = last if jn == "dissolve" else jn          # frozen last frame, or "flash"/"black"
                prev_cut = False
                if left > 0 and base is not None:
                    j = k - left
                    a = (j + 1) / (k + 1)
                    blend_join(buf, base, a * a if base == "flash" else a)
                    left -= 1
                writer.stdin.write(buf)
                last = buf
                if self.tick and self.tick(i + 1, n) is False:
                    cancelled = True
                    break
        except (BrokenPipeError, OSError):
            pass
        except Exception as e:  # noqa - never leave half a film behind as if it were finished
            cancelled, problem = True, f"{type(e).__name__}: {e}"
        finally:
            if frames is not None:
                frames.close()
            try:
                reader.kill()
            except Exception:
                pass
            reader.wait()
            try:
                writer.stdin.close()
            except Exception:
                pass
            if cancelled:
                writer.kill()
            writer.wait()
        errf.seek(0)
        err = errf.read().decode("utf-8", "replace")
        errf.close()
        if cancelled:
            try:
                os.remove(self.out)
            except OSError:
                pass
            return False, problem or "Cancelled."
        ok = writer.returncode == 0 and os.path.exists(self.out) and os.path.getsize(self.out) > 0
        return ok, "" if ok else ("ffmpeg failed: " + err[-400:])
