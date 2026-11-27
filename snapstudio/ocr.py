"""OCR backends: Windows built-in OCR (WinRT, offline, no install) and Tesseract (optional)."""
import asyncio
import io
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field

from PIL import Image
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from .imaging import qimage_to_pil

IS_WIN = sys.platform == "win32"

WIN_HELP = (
    "Windows OCR needs an OCR language pack. Install one in Windows:\n"
    "Settings > Time & language > Language & region > Add a language (e.g. Svenska), "
    "keep 'Optical character recognition' ticked.\n"
    "Or run in an admin PowerShell:  Add-WindowsCapability -Online -Name Language.OCR~~~sv-SE~0.0.1.0"
)


class OcrError(Exception):
    pass


@dataclass
class Word:
    text: str
    x: float
    y: float
    w: float
    h: float
    line: int = 0


@dataclass
class OcrResult:
    text: str
    engine: str
    lang: str
    words: list = field(default_factory=list)   # Word, in original-image pixels
    lines: list = field(default_factory=list)   # (text, (x, y, w, h))

    def rescale(self, k: float):
        for w in self.words:
            w.x, w.y, w.w, w.h = w.x * k, w.y * k, w.w * k, w.h * k
        self.lines = [(t, tuple(v * k for v in r)) for t, r in self.lines]
        return self

    def build_lines(self):
        by = {}
        for w in self.words:
            by.setdefault(w.line, []).append(w)
        out = []
        for ln in sorted(by):
            ws = by[ln]
            x0 = min(w.x for w in ws); y0 = min(w.y for w in ws)
            x1 = max(w.x + w.w for w in ws); y1 = max(w.y + w.h for w in ws)
            out.append((" ".join(w.text for w in ws), (x0, y0, x1 - x0, y1 - y0)))
        self.lines = out
        return self


# --------------------------------------------------------------------------- Windows OCR
def _winrt():
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.graphics.imaging import BitmapDecoder
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream
        return Language, BitmapDecoder, OcrEngine, DataWriter, InMemoryRandomAccessStream
    except Exception as e:  # ImportError or missing DLL
        raise OcrError(f"Windows OCR is not available ({e}).")


def windows_languages() -> list:
    if not IS_WIN:
        return []
    try:
        _, _, OcrEngine, _, _ = _winrt()
        return [(l.language_tag, l.display_name) for l in OcrEngine.available_recognizer_languages]
    except Exception:
        return []


async def _win_recognize(png: bytes, lang: str):
    Language, BitmapDecoder, OcrEngine, DataWriter, Stream = _winrt()
    if lang:
        if not OcrEngine.is_language_supported(Language(lang)):
            raise OcrError(f"OCR language '{lang}' is not installed.\n\n{WIN_HELP}")
        engine = OcrEngine.try_create_from_language(Language(lang))
    else:
        engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise OcrError(f"No OCR engine could be created.\n\n{WIN_HELP}")
    stream = Stream()
    writer = DataWriter(stream)
    writer.write_bytes(png)
    await writer.store_async()
    await writer.flush_async()
    writer.detach_stream()
    stream.seek(0)
    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()
    result = await engine.recognize_async(bitmap)
    words, texts = [], []
    for li, ln in enumerate(result.lines):
        texts.append(ln.text)
        for w in ln.words:
            r = w.bounding_rect
            words.append(Word(w.text, r.x, r.y, r.width, r.height, li))
    return "\n".join(texts), engine.recognizer_language.language_tag, words


def _ocr_windows(im: Image.Image, lang: str) -> OcrResult:
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "PNG")
    text, tag, words = asyncio.run(_win_recognize(buf.getvalue(), lang))
    return OcrResult(text, "Windows OCR", tag, words).build_lines()


def windows_available() -> bool:
    if not IS_WIN:
        return False
    try:
        _winrt()
        return True
    except OcrError:
        return False


# --------------------------------------------------------------------------- Tesseract
def find_tesseract(custom: str = "") -> str | None:
    cands = [custom] if custom else []
    cands += [shutil.which("tesseract") or "",
              r"C:\Program Files\Tesseract-OCR\tesseract.exe",
              r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
              os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe")]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def _run(cmd, **kw):
    flags = 0x08000000 if IS_WIN else 0  # CREATE_NO_WINDOW
    return subprocess.run(cmd, capture_output=True, creationflags=flags, **kw)


def tesseract_languages(custom: str = "") -> list:
    exe = find_tesseract(custom)
    if not exe:
        return []
    try:
        out = _run([exe, "--list-langs"], timeout=15).stdout.decode("utf-8", "replace").splitlines()
        return [(l.strip(), l.strip()) for l in out[1:] if l.strip()]
    except Exception:
        return []


def _ocr_tesseract(im: Image.Image, lang: str, custom: str) -> OcrResult:
    exe = find_tesseract(custom)
    if not exe:
        raise OcrError("Tesseract was not found. Install it (https://github.com/UB-Mannheim/tesseract/wiki) "
                       "or set its path in Settings > OCR.")
    lang = lang or "eng"
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "in.png")
        im.convert("RGB").save(p)
        r = _run([exe, p, "stdout", "-l", lang, "--psm", "3", "tsv"], timeout=120)
    if r.returncode != 0:
        raise OcrError("Tesseract failed:\n" + r.stderr.decode("utf-8", "replace"))
    words, order, key_to_line = [], [], {}
    for row in r.stdout.decode("utf-8", "replace").splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or not c[11].strip() or c[0] != "5":
            continue
        key = (c[2], c[3], c[4])
        if key not in key_to_line:
            key_to_line[key] = len(key_to_line)
            order.append(key)
        words.append(Word(c[11].strip(), float(c[6]), float(c[7]), float(c[8]), float(c[9]), key_to_line[key]))
    res = OcrResult("", "Tesseract", lang, words).build_lines()
    parts, prev = [], None
    for key in order:
        if prev is not None and key[:2] != prev[:2]:
            parts.append("")
        parts.append(res.lines[key_to_line[key]][0])
        prev = key
    res.text = "\n".join(parts)
    return res


# --------------------------------------------------------------------------- public API
def engines(tess_path: str = "") -> list:
    out = [("auto", "Automatic")]
    if IS_WIN:
        out.append(("windows", "Windows OCR (built-in)"))
    out.append(("tesseract", "Tesseract"))
    return out


def languages(engine: str, tess_path: str = "") -> list:
    if engine == "windows":
        return windows_languages()
    if engine == "tesseract":
        return tesseract_languages(tess_path)
    return windows_languages() or tesseract_languages(tess_path)


def prepare(img, upscale: bool):
    """Returns (PIL image for the engine, scale factor applied)."""
    im = qimage_to_pil(img) if isinstance(img, QImage) else img
    im = im.convert("RGBA")
    bg = Image.new("RGB", im.size, (255, 255, 255))
    bg.paste(im, mask=im.getchannel("A"))
    k = 1.0
    if upscale and max(bg.size) < 1600:
        k = 2.0
    if max(bg.size) * k > 9000:
        k = 9000 / max(bg.size)
    if k != 1.0:
        bg = bg.resize((max(1, int(bg.width * k)), max(1, int(bg.height * k))), Image.LANCZOS)
    return bg, k


def recognize(img, engine: str = "auto", lang: str = "", tess_path: str = "", upscale: bool = True) -> OcrResult:
    im, k = prepare(img, upscale)
    errors = []
    order = {"auto": ["windows", "tesseract"], "windows": ["windows"], "tesseract": ["tesseract"]}[engine]
    for eng in order:
        try:
            if eng == "windows":
                if not IS_WIN:
                    raise OcrError("Windows OCR is only available on Windows.")
                return _ocr_windows(im, lang).rescale(1 / k)
            return _ocr_tesseract(im, lang, tess_path).rescale(1 / k)
        except OcrError as e:
            errors.append(str(e))
        except Exception as e:  # noqa
            errors.append(f"{eng}: {e}")
    raise OcrError("\n\n".join(errors))


class OcrWorker(QThread):
    done = Signal(object)
    error = Signal(str)

    def __init__(self, img, engine, lang, tess_path, upscale, parent=None):
        super().__init__(parent)
        self.args = (img, engine, lang, tess_path, upscale)

    def run(self):
        try:
            self.done.emit(recognize(*self.args))
        except Exception as e:
            self.error.emit(str(e))


# --------------------------------------------------------------------------- tables
def words_to_table(words: list) -> list:
    """Group OCR words into rows and columns. Returns list[list[str]]."""
    if not words:
        return []
    import statistics
    hmed = statistics.median(w.h for w in words) or 10
    ws = sorted(words, key=lambda w: w.y + w.h / 2)
    rows, cur, cy = [], [], None
    for w in ws:
        c = w.y + w.h / 2
        if cy is None or abs(c - cy) <= hmed * 0.6:
            cur.append(w)
            cy = c if cy is None else (cy * (len(cur) - 1) + c) / len(cur)
        else:
            rows.append(cur)
            cur, cy = [w], c
    if cur:
        rows.append(cur)
    cells_by_row = []
    for r in rows:
        r = sorted(r, key=lambda w: w.x)
        cells, cell = [], [r[0]]
        for w in r[1:]:
            gap = w.x - (cell[-1].x + cell[-1].w)
            if gap > hmed * 1.5:
                cells.append(cell)
                cell = [w]
            else:
                cell.append(w)
        cells.append(cell)
        cells_by_row.append([(c[0].x, " ".join(x.text for x in c)) for c in cells])
    xs = sorted(x for row in cells_by_row for x, _ in row)
    anchors = []
    for x in xs:
        if not anchors or x - anchors[-1] > hmed * 2:
            anchors.append(x)
    table = []
    for row in cells_by_row:
        out = [""] * len(anchors)
        for x, text in row:
            i = max(j for j, a in enumerate(anchors) if a <= x + hmed * 2) if any(a <= x + hmed * 2 for a in anchors) else 0
            out[i] = (out[i] + " " + text).strip()
        table.append(out)
    return table


def table_to_csv(table: list, sep=";") -> str:
    def q(c):
        return '"' + c.replace('"', '""') + '"' if any(ch in c for ch in (sep, '"', "\n")) else c
    return "\r\n".join(sep.join(q(c) for c in row) for row in table)


def table_to_tsv(table: list) -> str:
    return "\n".join("\t".join(row) for row in table)


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def table_to_html(table: list) -> str:
    rows = "".join("<tr>" + "".join(f'<td style="border:1px solid #999;padding:2px 6px">{_esc(c)}</td>' for c in r) + "</tr>"
                   for r in table)
    return f'<table style="border-collapse:collapse">{rows}</table>'


def list_to_html(lines: list) -> str:
    return "<ul>" + "".join(f"<li>{_esc(l)}</li>" for l in lines if l.strip()) + "</ul>"


def clipboard_mime(kind: str, result):
    """QMimeData with HTML + plain text so Excel / Word / PowerPoint paste a real table or bullet list."""
    from PySide6.QtCore import QMimeData
    md = QMimeData()
    if kind == "table":
        t = words_to_table(result.words)
        md.setHtml(table_to_html(t))
        md.setText(table_to_tsv(t))
    else:
        lines = [l for l, _ in result.lines] or result.text.splitlines()
        md.setHtml(list_to_html(lines))
        md.setText("\n".join("- " + l for l in lines if l.strip()))
    return md
