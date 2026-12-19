"""Sound while playing in the video editor (QtMultimedia). Silent fallback when it is unavailable."""
from PySide6.QtCore import QUrl


class AudioPreview:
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
