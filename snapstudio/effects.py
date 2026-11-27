"""Automatic effects applied to captures: watermark, border, rounded corners, drop shadow."""
import os

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtGui import QImage

from . import imaging

POSITIONS = [("br", "Bottom right"), ("bl", "Bottom left"), ("tr", "Top right"), ("tl", "Top left"), ("c", "Center")]


def _font(size: int):
    for name in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def _place(base, mark, pos, margin):
    W, H = base
    w, h = mark
    x = {"l": margin, "r": W - w - margin, "c": (W - w) // 2}[pos[-1] if pos != "c" else "c"]
    y = {"t": margin, "b": H - h - margin, "c": (H - h) // 2}[pos[0] if pos != "c" else "c"]
    return x, y


def watermark(im: Image.Image, text="", image_path="", pos="br", opacity=60, size_pct=4, color="#ffffff") -> Image.Image:
    im = im.convert("RGBA")
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    margin = max(6, im.width // 100)
    mark = None
    if image_path and os.path.isfile(image_path):
        try:
            mk = Image.open(image_path).convert("RGBA")
            w = max(16, int(im.width * max(size_pct, 3) / 100 * 4))
            mk = mk.resize((w, max(1, int(mk.height * w / mk.width))), Image.LANCZOS)
            mark = mk
        except Exception:
            mark = None
    if mark is None and text:
        px = max(10, int(im.width * size_pct / 100))
        f = _font(px)
        d = ImageDraw.Draw(layer)
        box = d.textbbox((0, 0), text, font=f)
        tw, th = box[2] - box[0], box[3] - box[1]
        x, y = _place(im.size, (tw, th), pos, margin)
        rgb = tuple(int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
        d.text((x + 1 - box[0], y + 1 - box[1]), text, font=f, fill=(0, 0, 0, 120))
        d.text((x - box[0], y - box[1]), text, font=f, fill=rgb + (255,))
    elif mark is not None:
        x, y = _place(im.size, mark.size, pos, margin)
        layer.alpha_composite(mark, (x, y))
    else:
        return im
    a = layer.getchannel("A").point(lambda v: v * max(0, min(100, opacity)) // 100)
    layer.putalpha(a)
    return Image.alpha_composite(im, layer)


def apply_pil(im: Image.Image, e: dict) -> Image.Image:
    if e.get("wm_on") and (e.get("wm_text") or e.get("wm_image")):
        im = watermark(im, e.get("wm_text", ""), e.get("wm_image", ""), e.get("wm_pos", "br"), e.get("wm_opacity", 60),
                       e.get("wm_size", 4), e.get("wm_color", "#ffffff"))
    if e.get("border_on"):
        c = e.get("border_color", "#000000")
        im = imaging.add_border(im, int(e.get("border_width", 4)), tuple(int(c.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) + (255,))
    if e.get("round_on"):
        im = imaging.round_corners(im, int(e.get("round_radius", 12)))
    if e.get("shadow_on"):
        o = int(e.get("shadow_offset", 8))
        im = imaging.drop_shadow(im, (o, o), int(e.get("shadow_blur", 12)), bg=(255, 255, 255, 0))
    return im


def any_enabled(e: dict) -> bool:
    return bool(e.get("wm_on") or e.get("border_on") or e.get("round_on") or e.get("shadow_on"))


def apply_auto(img: QImage, cfg) -> QImage:
    e = cfg.get("effects") or {}
    if not e.get("enabled") or not any_enabled(e):
        return img
    try:
        return imaging.pil_to_qimage(apply_pil(imaging.qimage_to_pil(img), e))
    except Exception:
        return img
