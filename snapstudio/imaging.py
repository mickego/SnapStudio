"""Image helpers: QImage <-> PIL/numpy, filters, export to many formats, scroll stitching."""
import io
import os

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps
from PySide6.QtGui import QImage

# (label, extension, pillow format)
FORMATS = [
    ("PNG", "png", "PNG"),
    ("JPEG", "jpg", "JPEG"),
    ("WebP", "webp", "WEBP"),
    ("BMP", "bmp", "BMP"),
    ("GIF", "gif", "GIF"),
    ("TIFF", "tif", "TIFF"),
    ("PDF", "pdf", "PDF"),
    ("Icon (ICO)", "ico", "ICO"),
]
EXT_TO_FMT = {e: f for _, e, f in FORMATS}
EXT_TO_FMT.update({"jpeg": "JPEG", "tiff": "TIFF", "jpe": "JPEG"})
LOSSY = {"JPEG", "WEBP"}
OPEN_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp *.ico *.ppm *.pgm);;All files (*)"


def save_filter() -> str:
    return ";;".join(f"{lbl} (*.{ext})" for lbl, ext, _ in FORMATS)


# --------------------------------------------------------------------------- conversions
def qimage_to_pil(img: QImage) -> Image.Image:
    q = img.convertToFormat(QImage.Format_RGBA8888)
    w, h = q.width(), q.height()
    buf = bytes(q.constBits())
    return Image.frombuffer("RGBA", (w, h), buf, "raw", "RGBA", q.bytesPerLine(), 1).copy()


def pil_to_qimage(im: Image.Image) -> QImage:
    im = im.convert("RGBA")
    w, h = im.size
    data = im.tobytes("raw", "RGBA")
    return QImage(data, w, h, w * 4, QImage.Format_RGBA8888).copy()


def qimage_to_np(img: QImage) -> np.ndarray:
    q = img.convertToFormat(QImage.Format_RGB888)
    w, h, bpl = q.width(), q.height(), q.bytesPerLine()
    arr = np.frombuffer(bytes(q.constBits()), dtype=np.uint8).reshape(h, bpl)
    return arr[:, : w * 3].reshape(h, w, 3).copy()


def np_to_qimage(arr: np.ndarray) -> QImage:
    arr = np.ascontiguousarray(arr)
    h, w, _ = arr.shape
    return QImage(arr.data, w, h, w * 3, QImage.Format_RGB888).copy()


def has_alpha(im: Image.Image) -> bool:
    if im.mode != "RGBA":
        return False
    return im.getchannel("A").getextrema()[0] < 255


# --------------------------------------------------------------------------- saving
def encode(img, fmt: str, quality: int = 90) -> bytes:
    """Encode a QImage/PIL image to bytes in the given Pillow format."""
    buf = io.BytesIO()
    _save_pil(img, buf, fmt, quality)
    return buf.getvalue()


def _save_pil(img, target, fmt: str, quality: int = 90):
    im = qimage_to_pil(img) if isinstance(img, QImage) else img
    fmt = fmt.upper()
    if fmt in ("JPEG", "BMP", "PDF"):
        if im.mode == "RGBA":
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.getchannel("A"))
            im = bg
        else:
            im = im.convert("RGB")
    if fmt == "JPEG":
        im.save(target, "JPEG", quality=int(quality), optimize=True, subsampling=0 if quality >= 90 else 2)
    elif fmt == "WEBP":
        im.save(target, "WEBP", quality=int(quality), method=4)
    elif fmt == "PNG":
        im.save(target, "PNG", optimize=True)
    elif fmt == "GIF":
        if im.mode == "RGBA":
            alpha = im.getchannel("A")
            p = im.convert("RGB").quantize(255, dither=Image.FLOYDSTEINBERG)
            mask = alpha.point(lambda a: 255 if a < 128 else 0)
            p.paste(255, mask)
            p.save(target, "GIF", transparency=255)
        else:
            im.convert("P", palette=Image.ADAPTIVE).save(target, "GIF")
    elif fmt == "TIFF":
        im.save(target, "TIFF", compression="tiff_lzw")
    elif fmt == "PDF":
        im.save(target, "PDF", resolution=100.0)
    elif fmt == "ICO":
        im = im.copy()
        im.thumbnail((256, 256), Image.LANCZOS)
        sizes = [s for s in (16, 24, 32, 48, 64, 128, 256) if s <= max(im.size)] or [16]
        im.save(target, "ICO", sizes=[(s, s) for s in sizes])
    else:
        im.save(target, fmt)


def save_image(img, path: str, fmt: str | None = None, quality: int = 90):
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    fmt = fmt or EXT_TO_FMT.get(ext, "PNG")
    _save_pil(img, path, fmt, quality)


# --------------------------------------------------------------------------- operations (PIL)
def flatten_on(im: Image.Image, color=(255, 255, 255)) -> Image.Image:
    if im.mode != "RGBA":
        return im.convert("RGB")
    bg = Image.new("RGB", im.size, color)
    bg.paste(im, mask=im.getchannel("A"))
    return bg


def adjust(im: Image.Image, brightness=1.0, contrast=1.0, saturation=1.0, sharpness=1.0, gamma=1.0):
    alpha = im.getchannel("A") if im.mode == "RGBA" else None
    rgb = im.convert("RGB")
    if gamma != 1.0:
        lut = [int(255 * ((i / 255.0) ** (1.0 / gamma)) + 0.5) for i in range(256)]
        rgb = rgb.point(lut * 3)
    rgb = ImageEnhance.Brightness(rgb).enhance(brightness)
    rgb = ImageEnhance.Contrast(rgb).enhance(contrast)
    rgb = ImageEnhance.Color(rgb).enhance(saturation)
    rgb = ImageEnhance.Sharpness(rgb).enhance(sharpness)
    if alpha is not None:
        rgb.putalpha(alpha)
    return rgb


def grayscale(im):
    a = im.getchannel("A") if im.mode == "RGBA" else None
    g = ImageOps.grayscale(im.convert("RGB")).convert("RGB")
    if a is not None:
        g.putalpha(a)
    return g


def invert(im):
    a = im.getchannel("A") if im.mode == "RGBA" else None
    r = ImageOps.invert(im.convert("RGB"))
    if a is not None:
        r.putalpha(a)
    return r


def sepia(im):
    a = im.getchannel("A") if im.mode == "RGBA" else None
    g = ImageOps.grayscale(im.convert("RGB"))
    r = ImageOps.colorize(g, "#2b1a08", "#f5e4c3", mid="#a98458")
    if a is not None:
        r.putalpha(a)
    return r


def gaussian(im, radius):
    return im.filter(ImageFilter.GaussianBlur(radius))


def sharpen(im):
    return im.filter(ImageFilter.UnsharpMask(radius=2, percent=160, threshold=2))


def add_border(im, width, color):
    im = im.convert("RGBA")
    out = Image.new("RGBA", (im.width + 2 * width, im.height + 2 * width), color)
    out.paste(im, (width, width))
    return out


def drop_shadow(im, offset=(8, 8), blur=12, color=(0, 0, 0, 150), margin=None, bg=(255, 255, 255, 0)):
    im = im.convert("RGBA")
    m = margin if margin is not None else blur * 2 + max(abs(offset[0]), abs(offset[1]))
    size = (im.width + 2 * m, im.height + 2 * m)
    out = Image.new("RGBA", size, bg)
    shadow = Image.new("RGBA", size, (0, 0, 0, 0))
    sh = Image.new("RGBA", im.size, color[:3] + (255,))
    mask = im.getchannel("A").point(lambda a: a * color[3] // 255)
    shadow.paste(sh, (m + offset[0], m + offset[1]), mask)
    shadow = shadow.filter(ImageFilter.GaussianBlur(blur))
    out = Image.alpha_composite(out, shadow)
    out.alpha_composite(im, (m, m))
    return out


def round_corners(im, radius):
    im = im.convert("RGBA")
    scale = 4
    mask = Image.new("L", (im.width * scale, im.height * scale), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width * scale - 1, im.height * scale - 1),
                                           radius=radius * scale, fill=255)
    mask = mask.resize(im.size, Image.LANCZOS)
    a = ImageChops.multiply(im.getchannel("A"), mask)
    im.putalpha(a)
    return im


def autocrop(im, tolerance=12):
    """Trim uniform borders (colour of the top-left pixel)."""
    rgb = im.convert("RGB")
    bg = Image.new("RGB", rgb.size, rgb.getpixel((0, 0)))
    diff = ImageChops.difference(rgb, bg).convert("L").point(lambda v: 255 if v > tolerance else 0)
    box = diff.getbbox()
    return im.crop(box) if box else im


def rotate_any(im, angle, fill=(0, 0, 0, 0)):
    return im.convert("RGBA").rotate(-angle, resample=Image.BICUBIC, expand=True, fillcolor=fill)


def resize(im, w, h, method="lanczos"):
    m = {"lanczos": Image.LANCZOS, "bicubic": Image.BICUBIC, "bilinear": Image.BILINEAR,
         "nearest": Image.NEAREST}[method]
    return im.resize((max(1, int(w)), max(1, int(h))), m)


def canvas_resize(im, w, h, anchor=(0.5, 0.5), color=(0, 0, 0, 0)):
    im = im.convert("RGBA")
    out = Image.new("RGBA", (w, h), color)
    x = int((w - im.width) * anchor[0])
    y = int((h - im.height) * anchor[1])
    out.paste(im, (x, y))
    return out


# --------------------------------------------------------------------------- scroll stitching
def find_shift(prev: np.ndarray, curr: np.ndarray, max_err: float = 6.0):
    """How many pixels did the content move up between two frames?
    Returns 0 if identical, a positive int, or None if no alignment was found."""
    h = prev.shape[0]
    if curr.shape != prev.shape:
        return None
    gp = prev[:, ::4, :].mean(axis=2).astype(np.float32)
    gc = curr[:, ::4, :].mean(axis=2).astype(np.float32)
    if np.abs(gp - gc).mean() < 0.4:
        return 0
    band = max(8, min(120, h // 4))
    top = h // 2 - band // 2
    template = gc[top: top + band]
    best, best_err = None, 1e9
    # content moved up by d: curr[top] == prev[top + d]
    for d in range(1, h - top - band + 1):
        err = np.abs(gp[top + d: top + d + band] - template).mean()
        if err < best_err:
            best, best_err = d, err
    if best is not None and best_err <= max_err:
        return best
    return None


def stitch_append(acc: np.ndarray, frame: np.ndarray, shift: int) -> np.ndarray:
    return np.concatenate([acc, frame[frame.shape[0] - shift:]], axis=0)
