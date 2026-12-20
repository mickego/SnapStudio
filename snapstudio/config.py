"""Persistent settings stored as JSON in %APPDATA%\\SnapStudio\\config.json."""
import copy
import json
import os
from pathlib import Path

from . import APP_NAME


def data_dir() -> Path:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    p = Path(base) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def default_save_dir() -> str:
    return str(Path.home() / "Pictures" / APP_NAME)


HOTKEY_LABELS = {
    "table": "Region -> table (paste as real table)",
    "list": "Region -> bullet list",
    "quick_region": "Quick region (no editor: clipboard + file)",
    "repeat": "Repeat last region (same area & size)",
    "quick_repeat": "Quick repeat last region (no editor)",
    "fixed": "Fixed-size area (click to place)",
    "record": "Start / stop screen recording",
    "record_pause": "Pause / resume the recording",
    "clip": "Quick video clip (no editor)",
    "series": "Start / stop automatic series",
    "region": "Capture region",
    "fullscreen": "Capture full screen (all monitors)",
    "active_window": "Capture active window",
    "window": "Capture window (pick)",
    "colorpick": "Pick a colour from the screen",
    "ruler": "Measure on the screen (ruler)",
    "element": "Capture element (button, menu, panel)",
    "pin": "Capture region and pin it to the screen",
    "freehand": "Capture freehand region",
    "scroll": "Scrolling capture",
    "repeat": "Repeat last region",
    "ocr": "Region -> text (OCR)",
}

DEFAULTS = {
    "hotkeys": {
        "region": "Print",
        "fullscreen": "Ctrl+Print",
        "active_window": "Alt+Print",
        "window": "Shift+Print",
        "colorpick": "Ctrl+Alt+C",
        "ruler": "Ctrl+Alt+M",
        "element": "Ctrl+Alt+E",
        "pin": "Ctrl+Alt+P",
        "freehand": "Ctrl+Alt+Print",
        "scroll": "Ctrl+Alt+S",
        "repeat": "Ctrl+Shift+R",
        "quick_repeat": "Ctrl+Alt+R",
        "quick_region": "Ctrl+Shift+Q",
        "fixed": "",
        "table": "Ctrl+Alt+T",
        "list": "Ctrl+Alt+L",
        "ocr": "Ctrl+Shift+Print",
        "record": "Ctrl+Shift+F9",
        "record_pause": "Ctrl+Shift+F10",
        "clip": "Ctrl+Shift+F7",
        "series": "Ctrl+Shift+F8",
    },
    "history": {"keep": True, "max": 200, "index_text": True},
    "quick": {"clipboard": True, "save": True, "toast": True},
    "fixed_size": [1280, 720],
    "regions": [],
    "last_rect": None,
    "series": {"source": "last", "interval": 5, "on_change": False, "threshold": 2.0, "max": 0, "folder": "",
               "region_name": "", "mode": "images", "clip_seconds": 5},
    "record": {"format": "gif", "fps": 10, "max_seconds": 60, "max_seconds_mp4": 0, "gif_width": 800, "audio_mic": False, "audio_sys": False, "clip_seconds": 10,
               "mic_device": "", "sys_device": "", "clicks": False, "cursor": False, "show_frame": True, "frame_adjust": False, "keys": False, "keys_all": False, "autozoom_log": True},
    "effects": {"enabled": False, "border_on": False, "border_width": 4, "border_color": "#000000",
                "round_on": False, "round_radius": 12, "shadow_on": False, "shadow_offset": 8, "shadow_blur": 12,
                "wm_on": False, "wm_text": "", "wm_image": "", "wm_pos": "br", "wm_opacity": 60, "wm_size": 4,
                "wm_color": "#ffffff"},
    "mask": {"kinds": ["personnummer", "email", "ip", "phone", "card", "iban"], "custom": "", "mode": "pixelate",
             "auto": False},
    "translate": {"provider": "mymemory", "target": "sv", "url": "", "key": ""},
    "share": {"upload_url": "", "upload_field": "file", "upload_headers": "", "response_key": ""},
    "styles": {
        "Red box / arrow": {"color": "#e53935", "width": 4, "shadow": False, "fill_on": False},
        "Yellow highlight": {"fill": "#ffeb3b", "color": "#ffeb3b", "opacity": 100},
        "Blue callout": {"color": "#1e88e5", "width": 3, "shadow": True},
        "Thick black": {"color": "#000000", "width": 7},
        "White text on red": {"color": "#ffffff", "fill": "#e53935", "fill_on": True, "font_size": 32, "bold": True},
    },
    "save_dir": default_save_dir(),
    "filename": "Screenshot_{date}_{time}",
    "format": "png",
    "jpeg_quality": 90,
    "webp_quality": 90,
    "after_capture": {"editor": True, "clipboard": False, "autosave": False, "notify": True},
    "delay": 0,
    "capture_cursor": False,
    "snap_shapes": True,
    "save_subfolder": "",
    "counter": 0,
    "adjust_selection": False,
    "magnifier": True,
    "minimize_to_tray": True,
    "start_minimized": False,
    "autostart": False,
    "sticky_tools": False,
    "ocr": {"engine": "auto", "lang": "", "tesseract_path": "", "copy_result": True,
            "show_dialog": True, "upscale": True},
    "theme": "dark",
    "language": "",
    "gemini": {"key": "", "model": "gemini-3.8-flash", "image_model": "gemini-3.1-flash-image", "base_url": ""},
    "accent": "Blue",
    "recent_files": [],
    "last_dir": "",
    "tool": {"color": "#e53935", "fill": "#ffeb3b", "fill_on": False, "width": 4,
             "font_size": 28, "bold": True, "shadow": False, "opacity": 100,
             "blur_mode": "pixelate", "blur_strength": 12,
             "brush_pen": "pen", "brush_marker": "chisel"},
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


class Config:
    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "config.json")
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                self.data = _merge(DEFAULTS, json.load(f))
        except Exception:
            self.data = copy.deepcopy(DEFAULTS)

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def get(self, key: str, default=None):
        cur = self.data
        for part in key.split("."):
            if isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
                cur = cur[int(part)]
            elif isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return default
        return cur

    def set(self, key: str, value):
        parts = key.split(".")
        cur = self.data
        for part in parts[:-1]:
            cur = cur[int(part)] if isinstance(cur, list) else cur.setdefault(part, {})
        if isinstance(cur, list):
            cur[int(parts[-1])] = value
        else:
            cur[parts[-1]] = value

    def add_recent(self, path: str):
        r = [p for p in self.data.get("recent_files", []) if p != path]
        r.insert(0, path)
        self.data["recent_files"] = r[:12]
