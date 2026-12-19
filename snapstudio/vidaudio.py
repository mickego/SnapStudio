"""Sound while playing in the video editor (QtMultimedia). Silent fallback when it is unavailable."""
from PySide6.QtCore import QUrl


class QtAudioPreview:
    def __init__(self, path: str):
        self.ok = False
        self.enabled = True
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
            self.player = QMediaPlayer()
            self.out = QAudioOutput()
            self.out.setVolume(1.0)
            self.player.setAudioOutput(self.out)
            self.player.setSource(QUrl.fromLocalFile(path))
            self.ok = True
        except Exception:
            self.ok = False

    def play(self, t: float):
        if self.ok and self.enabled:
            try:
                self.player.setPosition(int(t * 1000))
                self.player.play()
            except Exception:
                pass

    def stop(self):
        if self.ok:
            try:
                self.player.pause()
            except Exception:
                pass

    def sync(self, t: float):
        """Keep the sound within a quarter second of the picture."""
        if self.ok and self.enabled:
            try:
                if abs(self.player.position() / 1000.0 - t) > 0.25:
                    self.player.setPosition(int(t * 1000))
            except Exception:
                pass

    def set_enabled(self, on: bool):
        self.enabled = bool(on)
        if not on:
            self.stop()

    def close(self):
        if self.ok:
            try:
                self.player.stop()
                self.player.setSource(QUrl())
            except Exception:
                pass


class SoundcardPreview:
    """Plays the film's sound through the 'soundcard' package (the one that already records sound).
    The audio is decoded once by ffmpeg in the background; a thread then streams it to the default speaker."""
    SR = 44100

    def __init__(self, path: str):
        import threading
        self.ok = False
        self.enabled = True
        self.path = path
        self.data = None                 # int16 array (frames, 2)
        self.pos = 0                     # next frame to play
        self.run = False
        self.thread = None
        self._lock = threading.Lock()
        from . import recaudio
        if not recaudio.available():
            return
        self.ok = True
        threading.Thread(target=self._decode, daemon=True).start()

    def _decode(self):
        try:
            import subprocess
            import numpy as np
            from .videoengine import ffmpeg_exe
            cmd = [ffmpeg_exe(), "-v", "error", "-i", self.path, "-vn", "-ac", "2", "-ar", str(self.SR),
                   "-f", "s16le", "-"]
            r = subprocess.run(cmd, capture_output=True, creationflags=0x08000000 if __import__("os").name == "nt" else 0)
            self.data = np.frombuffer(r.stdout, dtype="<i2").reshape(-1, 2)
        except Exception as e:  # noqa
            from . import recaudio
            recaudio.log(f"preview sound decode failed: {e!r}")
            self.data = None

    def _loop(self):
        import numpy as np
        from . import recaudio
        try:
            recaudio._patch_numpy()
            com = False
            if __import__("os").name == "nt":
                import ctypes
                try:
                    com = ctypes.windll.ole32.CoInitializeEx(None, 0) in (0, 1)
                except Exception:
                    pass
            import soundcard as sc
            spk = sc.default_speaker()
            n = self.SR // 10
            with spk.player(samplerate=self.SR, channels=2, blocksize=n) as pl:
                while self.run:
                    d = self.data
                    if d is None:
                        import time
                        time.sleep(0.05)
                        continue
                    with self._lock:
                        a = self.pos
                        self.pos = a + n
                    chunk = d[a:a + n]
                    if len(chunk) == 0:
                        break
                    pl.play(chunk.astype(np.float32) / 32768.0)
            if com:
                ctypes.windll.ole32.CoUninitialize()
        except Exception as e:  # noqa
            recaudio.log(f"preview sound failed: {e!r}")
        self.run = False

    def play(self, t: float):
        if not (self.ok and self.enabled):
            return
        self.stop()
        import threading
        with self._lock:
            self.pos = int(t * self.SR)
        self.run = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.run = False
        th, self.thread = self.thread, None
        if th and th.is_alive():
            th.join(0.5)

    def sync(self, t: float):
        """The reader runs ~0.1 s ahead of what is heard; re-aim only when the drift is clearly audible."""
        if self.ok and self.enabled and self.run:
            with self._lock:
                if abs(self.pos / self.SR - 0.1 - t) > 0.3:
                    self.pos = int(t * self.SR)

    def set_enabled(self, on: bool):
        self.enabled = bool(on)
        if not on:
            self.stop()

    def close(self):
        self.stop()
        self.data = None


def AudioPreview(path: str):
    """Prefer soundcard (known to work on this machine for recording), fall back to QtMultimedia."""
    sp = SoundcardPreview(path)
    if sp.ok:
        return sp
    return QtAudioPreview(path)
