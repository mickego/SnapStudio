"""Audio for screen recordings: microphone and/or system sound (WASAPI loopback) via the optional 'soundcard' package.

Each source is written to its own WAV file by a background thread; mux() joins video + audio with ffmpeg.
Silence gaps (loopback delivers nothing while nothing plays) are padded so the sound stays in sync with the video."""
import os
import subprocess
import threading
import time
import wave

import numpy as np

SR = 48000
CH = 2


def _patch_numpy():
    """soundcard <= 0.4.3 calls numpy.fromstring in binary mode, which numpy 2 removed -> every read fails."""
    try:
        np.fromstring(b"\x00\x00\x00\x00", dtype=np.float32)
        return
    except Exception:
        pass
    orig = np.fromstring

    def fromstring(s, dtype=float, count=-1, sep="", **kw):
        if sep == "" and isinstance(s, (bytes, bytearray, memoryview)):
            return np.frombuffer(s, dtype=dtype, count=count).copy()
        return orig(s, dtype=dtype, count=count, sep=sep, **kw)
    np.fromstring = fromstring


def log(text: str):
    """Small diagnostic file (%APPDATA%\\SnapStudio\\audio.log) so a silent recording can be explained."""
    try:
        base = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "SnapStudio")
        os.makedirs(base, exist_ok=True)
        path = os.path.join(base, "audio.log")
        if os.path.exists(path) and os.path.getsize(path) > 200_000:
            os.remove(path)
        with open(path, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except Exception:
        pass


def available() -> bool:
    try:
        _patch_numpy()
        import soundcard  # noqa: F401
        return True
    except Exception as e:
        log(f"soundcard import failed: {e!r}")
        return False


def list_devices() -> dict:
    """{'mics': [name...], 'speakers': [name...]} - empty lists when soundcard is missing."""
    out = {"mics": [], "speakers": []}
    try:
        import soundcard as sc
        out["mics"] = [m.name for m in sc.all_microphones(include_loopback=False)]
        out["speakers"] = [s.name for s in sc.all_speakers()]
    except Exception:
        pass
    return out


class AudioSource(threading.Thread):
    """Records one device to a WAV file. `open_recorder` returns an object with .record(numframes) -> float array."""

    def __init__(self, path: str, open_recorder, t0: float):
        super().__init__(daemon=True)
        self.path, self.open_recorder, self.t0 = path, open_recorder, t0
        self.stop_flag = threading.Event()
        self.chunks: list = []
        self.error = ""
        self.first_t = None          # wall time of the first sample (relative to t0)
        self.written = 0
        self.peak = 0.0
        self.paused = False
        self.pause_acc = 0.0          # seconds of pause so far (cut out of the sound)
        self._pause_t = 0.0

    def pause(self):
        self._pause_t = time.time()
        self.paused = True

    def resume(self):
        if self.paused:
            self.pause_acc += time.time() - self._pause_t
            self.paused = False

    def run(self):
        com = False
        try:
            if os.name == "nt":                       # keep the reader ahead of the video capture on a busy PC
                import ctypes
                k = ctypes.windll.kernel32
                k.SetThreadPriority(k.GetCurrentThread(), 2)
                try:                                  # WASAPI needs COM in every thread that uses it
                    com = ctypes.windll.ole32.CoInitializeEx(None, 0) in (0, 1)
                except Exception:
                    com = False
            _patch_numpy()
            rec_cm = self.open_recorder()
            with rec_cm as rec:
                n = SR // 4
                got = 0
                while not self.stop_flag.is_set():
                    data = rec.record(numframes=n)
                    if self.paused:                   # keep reading (so the device buffer stays empty) but drop the sound
                        continue
                    now = time.time() - self.t0 - self.pause_acc
                    data = np.asarray(data, dtype=np.float32)
                    if data.ndim == 1:
                        data = np.repeat(data[:, None], CH, axis=1)
                    if data.shape[1] != CH:
                        data = np.repeat(data[:, :1], CH, axis=1)
                    if self.first_t is None:
                        self.first_t = max(0.0, now - len(data) / SR)
                    start_pos = now - len(data) / SR - self.first_t
                    gap = int(start_pos * SR) - got
                    # Only a long hole (loopback delivers nothing while nothing plays) is padded with silence.
                    # A chunk that merely arrived late still continues the sound - padding there made it choppy.
                    if gap > int(SR * 0.6):
                        self.chunks.append(np.zeros((gap, CH), np.float32))
                        got += gap
                    self.chunks.append(data)
                    got += len(data)
                    self.peak = max(self.peak, float(np.abs(data).max()) if len(data) else 0.0)
        except Exception as e:  # noqa
            self.error = f"{type(e).__name__}: {e}"
            log(f"{os.path.basename(self.path)}: recording failed: {self.error}")
        finally:
            if com:
                try:
                    import ctypes
                    ctypes.windll.ole32.CoUninitialize()
                except Exception:
                    pass

    def finish(self, total_seconds: float) -> str:
        """Stops the thread (never hangs) and writes the WAV. Returns the path or ''."""
        self.stop_flag.set()
        self.join(1.5)
        log(f"{os.path.basename(self.path)}: {len(self.chunks)} chunks, peak {self.peak:.4f}, error '{self.error}'")
        if not self.chunks:
            if not self.error:
                self.error = "no audio data was delivered by the device"
            return ""
        data = np.concatenate(list(self.chunks), axis=0)
        want = int((total_seconds - (self.first_t or 0.0)) * SR)
        if want > len(data):
            data = np.concatenate([data, np.zeros((want - len(data), CH), np.float32)])
        pcm = (np.clip(data, -1, 1) * 32767).astype("<i2")
        with wave.open(self.path, "wb") as w:
            w.setnchannels(CH)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm.tobytes())
        return self.path


def mic_source(path: str, t0: float, device: str = "") -> AudioSource:
    def op():
        import soundcard as sc
        mic = sc.get_microphone(device, include_loopback=False) if device else sc.default_microphone()
        return mic.recorder(samplerate=SR, channels=CH)
    return AudioSource(path, op, t0)


ALL = "*all*"          # device value: listen to every output at once (silent ones simply add nothing)


def system_source(path: str, t0: float, device: str = "") -> AudioSource:
    def op():
        import soundcard as sc
        spk = sc.get_speaker(device) if device else sc.default_speaker()
        try:
            loop = sc.get_microphone(spk.id, include_loopback=True)
        except Exception:
            loop = sc.get_microphone(spk.name, include_loopback=True)
        return loop.recorder(samplerate=SR, channels=CH)
    return AudioSource(path, op, t0)


def system_sources(base: str, t0: float, device: str = "") -> list:
    """One source for the chosen output, or one per output when device == ALL."""
    if device != ALL:
        return [system_source(base + "_sys.wav", t0, device)]
    names = list_devices()["speakers"] or [""]
    return [system_source(f"{base}_sys{i}.wav", t0, n) for i, n in enumerate(names)]


def test_devices(seconds: float = 3.0, wait=time.sleep) -> list:
    """Listens to every output (loopback) and microphone for a few seconds. Returns [(label, peak, error)]."""
    import tempfile
    d = list_devices()
    tmp = tempfile.mkdtemp(prefix="snaptest")
    t0 = time.time()
    srcs = []
    for i, n in enumerate(d["speakers"]):
        srcs.append((f"Output: {n}", system_source(os.path.join(tmp, f"s{i}.wav"), t0, n)))
    for i, n in enumerate(d["mics"]):
        srcs.append((f"Microphone: {n}", mic_source(os.path.join(tmp, f"m{i}.wav"), t0, n)))
    for _, s in srcs:
        s.start()
    wait(seconds)
    out = []
    for lab, s in srcs:
        s.finish(seconds)
        out.append((lab, s.peak, s.error))
    return out


def mux(ffmpeg: str, video: str, audios: list, out: str, video_t0: float = 0.0) -> tuple:
    """audios = [(wav_path, offset_seconds)].  Returns (ok, error text)."""
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", video]
    for path, off in audios:
        cmd += ["-itsoffset", f"{max(0.0, off - video_t0):.3f}", "-i", path]
    n = len(audios)
    if n == 1:
        cmd += ["-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k"]
    else:
        ins = "".join(f"[{i + 1}:a]" for i in range(n))
        cmd += ["-filter_complex", f"{ins}amix=inputs={n}:duration=longest:normalize=0[a]", "-map", "0:v", "-map", "[a]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "160k"]
    cmd += ["-shortest", "-movflags", "+faststart", out]
    r = subprocess.run(cmd, capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0)
    ok = r.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 0
    return ok, r.stderr.decode("utf-8", "replace")[-300:]
