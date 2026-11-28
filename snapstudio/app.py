import os
import sys

from PySide6.QtCore import QLockFile, Qt
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from . import APP_NAME
from . import i18n
from .config import Config, data_dir
from .icons import icon
from .mainwindow import MainWindow
from .theme import apply_theme

SERVER = "SnapStudio-single-instance"


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(icon("app"))
    app.setQuitOnLastWindowClosed(False)

    # single instance: a second launch just brings the first one to the front
    sock = QLocalSocket()
    sock.connectToServer(SERVER)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(300)
        return 0
    lock = QLockFile(str(data_dir() / "app.lock"))
    lock.setStaleLockTime(0)
    lock.tryLock(100)

    cfg = Config()
    i18n.init(cfg)
    i18n.install(app)
    apply_theme(app, cfg.get("theme"), cfg.get("accent"))
    win = MainWindow(cfg)
    server = QLocalServer()
    QLocalServer.removeServer(SERVER)
    server.listen(SERVER)

    def _incoming():
        c = server.nextPendingConnection()
        c.readyRead.connect(win.show_front)
    server.newConnection.connect(_incoming)

    files = [a for a in argv[1:] if not a.startswith("--") and os.path.isfile(a)]
    for f in files:
        win.open_path(f)
    if "--tray" in argv or (cfg.get("start_minimized") and not files):
        pass
    else:
        win.show()
    code = app.exec()
    lock.unlock()
    return code
