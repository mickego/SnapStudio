"""Thin Win32 helpers (ctypes). Everything degrades gracefully on non-Windows so the
app can be imported and unit-tested elsewhere."""
import os
import sys
from dataclasses import dataclass

from PySide6.QtCore import QThread, Signal, Qt, QKeyCombination

IS_WIN = sys.platform == "win32"

if IS_WIN:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    dwmapi = ctypes.windll.dwmapi
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.IsIconic.argtypes = [wintypes.HWND]
    dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]


@dataclass
class WinInfo:
    hwnd: int
    rect: tuple  # left, top, right, bottom (physical pixels)
    title: str = ""
    cls: str = ""


# --------------------------------------------------------------------------- monitors
def monitors() -> dict:
    """{device name: (left, top, right, bottom)} in physical pixels."""
    result = {}
    if not IS_WIN:
        return result

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
                    ("szDevice", wintypes.WCHAR * 32)]

    PROC = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                              ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def cb(hmon, hdc, lprc, lparam):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            r = info.rcMonitor
            result[info.szDevice] = (r.left, r.top, r.right, r.bottom)
        return 1

    user32.EnumDisplayMonitors(None, None, PROC(cb), 0)
    return result


# --------------------------------------------------------------------------- windows
def _window_rect(hwnd) -> tuple | None:
    r = wintypes.RECT()
    ok = dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)) == 0  # EXTENDED_FRAME_BOUNDS
    if not ok and not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return (r.left, r.top, r.right, r.bottom)


def _text(fn, hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    fn(hwnd, buf, 256)
    return buf.value


def list_windows() -> list:
    """Visible top-level windows in z-order (topmost first), excluding our own."""
    out = []
    if not IS_WIN:
        return out
    my_pid = os.getpid()
    PROC = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, lparam):
        try:
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return 1
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == my_pid:
                return 1
            cloaked = wintypes.DWORD()
            dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
            if cloaked.value:
                return 1
            ex = user32.GetWindowLongW(hwnd, -20)
            if ex & 0x80 and not ex & 0x40000:  # WS_EX_TOOLWINDOW without APPWINDOW
                return 1
            cls = _text(user32.GetClassNameW, hwnd)
            if cls in ("Progman", "WorkerW", "Shell_TrayWnd") and False:
                return 1
            rect = _window_rect(hwnd)
            if not rect or rect[2] - rect[0] < 8 or rect[3] - rect[1] < 8:
                return 1
            out.append(WinInfo(int(hwnd), rect, _text(user32.GetWindowTextW, hwnd), cls))
        except Exception:
            pass
        return 1

    user32.EnumWindows(PROC(cb), 0)
    return out


def child_windows(hwnd: int) -> list:
    out = []
    if not IS_WIN:
        return out
    PROC = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.LPARAM)

    def cb(h, lparam):
        if user32.IsWindowVisible(h):
            r = wintypes.RECT()
            if user32.GetWindowRect(h, ctypes.byref(r)) and r.right - r.left > 4 and r.bottom - r.top > 4:
                out.append(WinInfo(int(h), (r.left, r.top, r.right, r.bottom),
                                   _text(user32.GetWindowTextW, h), _text(user32.GetClassNameW, h)))
        return 1

    user32.EnumChildWindows(hwnd, PROC(cb), 0)
    return out


def foreground_rect() -> tuple | None:
    if not IS_WIN:
        return None
    hwnd = user32.GetForegroundWindow()
    return _window_rect(hwnd) if hwnd else None


def foreground_info() -> tuple:
    """(window title, program name without .exe) of the window in front - ('', '') when unknown."""
    if not IS_WIN:
        return ("", "")
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ("", "")
        title = _text(user32.GetWindowTextW, hwnd)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = kernel32.OpenProcess(0x1000, False, pid.value)       # PROCESS_QUERY_LIMITED_INFORMATION
        app = ""
        if h:
            buf = ctypes.create_unicode_buffer(520)
            n = wintypes.DWORD(520)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                app = os.path.splitext(os.path.basename(buf.value))[0]
            kernel32.CloseHandle(h)
        return (title, app)
    except Exception:
        return ("", "")


def force_foreground(hwnd: int):
    """Make our overlay take keyboard focus even though we were triggered by a global hotkey."""
    if not IS_WIN:
        return
    try:
        user32.keybd_event(0x12, 0, 0, 0)       # ALT down/up unlocks SetForegroundWindow
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def cursor_pos() -> tuple:
    if not IS_WIN:
        return (0, 0)
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return (pt.x, pt.y)


def move_cursor(x: int, y: int):
    if IS_WIN:
        user32.SetCursorPos(int(x), int(y))


def wheel_scroll(x: int, y: int, notches: int):
    """Move the cursor to (x, y) and scroll the wheel. notches > 0 scrolls DOWN."""
    if not IS_WIN:
        return
    user32.SetCursorPos(int(x), int(y))
    delta = -120 * int(notches)
    user32.mouse_event(0x0800, 0, 0, wintypes.DWORD(delta & 0xFFFFFFFF), 0)


# --------------------------------------------------------------------------- autostart
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def set_autostart(enabled: bool, app_name: str, command: str):
    if not IS_WIN:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, app_name, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(k, app_name)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


# --------------------------------------------------------------------------- hotkeys
_VK_SPECIAL = {
    Qt.Key_Print: 0x2C, Qt.Key_Pause: 0x13, Qt.Key_Insert: 0x2D, Qt.Key_Delete: 0x2E,
    Qt.Key_Home: 0x24, Qt.Key_End: 0x23, Qt.Key_PageUp: 0x21, Qt.Key_PageDown: 0x22,
    Qt.Key_Space: 0x20, Qt.Key_Tab: 0x09, Qt.Key_ScrollLock: 0x91,
}


def parse_hotkey(seq: str):
    """'Ctrl+Shift+Print' -> (modifiers, vk) for RegisterHotKey, or None."""
    from PySide6.QtGui import QKeySequence
    if not seq:
        return None
    ks = QKeySequence(seq)
    if ks.count() == 0:
        return None
    combo: QKeyCombination = ks[0]
    key = combo.key()
    mods = combo.keyboardModifiers()
    m = 0
    if mods & Qt.AltModifier:
        m |= 1
    if mods & Qt.ControlModifier:
        m |= 2
    if mods & Qt.ShiftModifier:
        m |= 4
    if mods & Qt.MetaModifier:
        m |= 8
    k = int(key.value) if hasattr(key, "value") else int(key)
    if key in _VK_SPECIAL:
        vk = _VK_SPECIAL[key]
    elif int(Qt.Key_F1) <= k <= int(Qt.Key_F24):
        vk = 0x70 + (k - int(Qt.Key_F1))
    elif 0x30 <= k <= 0x39 or 0x41 <= k <= 0x5A:
        vk = k
    else:
        return None
    return m, vk


class HotkeyThread(QThread):
    triggered = Signal(str)
    failed = Signal(str)

    def __init__(self, mapping: dict, parent=None):
        super().__init__(parent)
        self.mapping = dict(mapping)
        self._tid = 0

    def run(self):
        if not IS_WIN:
            return
        self._tid = kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # create the thread's message queue
        ids = {}
        for i, (name, seq) in enumerate(self.mapping.items(), 1):
            parsed = parse_hotkey(seq)
            if not parsed:
                continue
            mods, vk = parsed
            if user32.RegisterHotKey(None, i, mods | 0x4000, vk):
                ids[i] = name
            else:
                self.failed.emit(name)
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312 and msg.wParam in ids:  # WM_HOTKEY
                self.triggered.emit(ids[msg.wParam])
        for i in ids:
            user32.UnregisterHotKey(None, i)

    def stop(self):
        if IS_WIN and self._tid:
            user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)  # WM_QUIT
        self.wait(2000)


def key_down(vk: int) -> bool:
    """True while the virtual key (or mouse button: 1 left, 2 right, 4 middle) is held."""
    if not IS_WIN:
        return False
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)
