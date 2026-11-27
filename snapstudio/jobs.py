"""Small background-job helper so the UI never blocks."""
from PySide6.QtCore import QThread, Signal


class Job(QThread):
    done = Signal(object)
    error = Signal(str)

    def __init__(self, fn, *args, parent=None):
        super().__init__(parent)
        self.fn, self.args = fn, args

    def run(self):
        try:
            self.done.emit(self.fn(*self.args))
        except Exception as e:  # noqa
            self.error.emit(str(e))
