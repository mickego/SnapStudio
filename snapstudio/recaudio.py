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


def available() -> bool:
    try:
        import soundcard  # noqa: F401
        return True
    except Exception:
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

    def run(self):
        try:
            if os.name == "nt":                       # keep the reader ahead of the video capture on a busy PC
                import ctypes
                k = ctypes.windll.kernel32
                k.SetThreadPriority(k.GetCurrentThread(), 2)
            rec_cm = self.open_recorder()
            with rec_cm as rec:
                n = SR // 4
                got = 0
                while not self.stop_flag.is_set():
                    data = rec.record(numframes=n)
                    now = time.time() - self.t0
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
        except Exception as e:  # noqa
            self.error = str(e)

    def finish(self, total_seconds: float) -> str:
        """Stops the thread (never hangs) and writes the WAV. Returns the path or ''."""
        self.stop_flag.set()
        self.join(1.5)
        if not self.chunks:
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


def system_source(path: str, t0: float, device: str = "") -> AudioSource:
    def op():
        import soundcard as sc
        spk = sc.get_speaker(device) if device else sc.default_speaker()
        loop = sc.get_microphone(spk.name, include_loopback=True)
        return loop.recorder(samplerate=SR, channels=CH)
    return AudioSource(path, op, t0)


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
