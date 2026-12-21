APP_NAME = "SnapStudio"
VERSION = "1.0.0"


def _preload_runtime():
    """PySide6 brings its own, sometimes older, copy of the Visual C++ runtime. If that one is loaded first the AI
    engine (onnxruntime) may refuse to start, so the copy that belongs to Windows is loaded before Qt."""
    import ctypes
    import os
    import sys
    if sys.platform != "win32":
        return
    folder = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    for name in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "msvcp140_1.dll"):
        try:
            ctypes.WinDLL(os.path.join(folder, name))
        except OSError:
            pass


_preload_runtime()
