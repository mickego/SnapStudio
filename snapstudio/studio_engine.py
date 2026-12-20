"""Image Studio engine: the sliders of the old FotoAssistent 'Bildstudio' (brightness ... grain) in numpy / Pillow,
export with format / DPI / bit depth, and a SAFE set of 'creative' operations that the AI can ask for
(crop, rounded corners, border, text, overlay of a reference picture ...). No code from the AI is ever run."""
import io
import math
import os

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

DEFAULTS = {"brightness": 0, "contrast": 100, "saturation": 100, "highlights": 0, "shadows": 0, "whitebalance": 0,
            "tint": 0, "sharpness": 0, "clarity": 0, "dehaze": 0, "vignette": 0, "sepia": 0, "grain": 0,
            "colortint": "#ffffff"}
# key: (label, min, max)
SLIDERS = {"brightness": ("Brightness", -100, 100), "contrast": ("Contrast", 0, 200), "saturation": ("Saturation", 0, 200),
           "highlights": ("Highlights", -100, 100), "shadows": ("Shadows", -100, 100),
           "whitebalance": ("White balance (temp)", -100, 100), "tint": ("Tint (green - magenta)", -100, 100),
           "sharpness": ("Sharpness (USM)", 0, 100), "clarity": ("Clarity", 0, 100), "dehaze": ("Dehaze", 0, 100),
           "vignette": ("Vignette", 0, 100), "sepia": ("Sepia", 0, 100), "grain": ("Grain / film", 0, 100)}
# the names the AI answers with -> our keys
AI_KEYS = {"brightness": "brightness", "contrast": "contrast", "saturation": "saturation", "highlights": "highlights",
           "shadows": "shadows", "whitebalance": "whitebalance", "tint": "tint", "sharpness": "sharpness",
           "clarity": "clarity", "dehaze": "dehaze", "vignette": "vignette", "sepia": "sepia", "grain": "grain"}


def is_default(p: dict) -> bool:
    return all(str(p.get(k, v)).lower() == str(v).lower() for k, v in DEFAULTS.items())


def _hex_rgb(h: str):
    h = (h or "#ffffff").lstrip("#")
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except Exception:
        return 255, 255, 255


def _clip8(a):
    return np.clip(a, 0, 255).astype(np.uint8)


def _pointwise(strip: np.ndarray, p: dict) -> np.ndarray:
    d = strip.astype(np.float32)
    r, g, b = d[..., 0], d[..., 1], d[..., 2]
    br, cof, saf = float(p["brightness"]), p["contrast"] / 100.0, p["saturation"] / 100.0
    hi, sh, wb, ti, dh, sep = p["highlights"], p["shadows"], p["whitebalance"], p["tint"], p["dehaze"], p["sepia"] / 100.0
    if cof != 1.0 or br:
        r = ((r / 255 - .5) * cof + .5) * 255 + br
        g = ((g / 255 - .5) * cof + .5) * 255 + br
        b = ((b / 255 - .5) * cof + .5) * 255 + br
    if hi or sh:
        lum = (r * .299 + g * .587 + b * .114) / 255
        f = np.zeros_like(lum)
        if hi:
            f += np.where(lum > .5, hi / 200 * (lum - .5) * 2, 0)
        if sh:
            f += np.where(lum < .5, sh / 200 * (.5 - lum) * 2, 0)
        r, g, b = r + f * 255, g + f * 255, b + f * 255
    if saf != 1.0:
        gray = .299 * r + .587 * g + .114 * b
        r, g, b = gray + saf * (r - gray), gray + saf * (g - gray), gray + saf * (b - gray)
    if wb:
        f = wb / 100
        r, b = r + f * 35, b - f * 35
    if ti:
        f = ti / 100
        g, r, b = g + f * 25, r - f * 12, b - f * 12
    if dh > 0:
        df = dh / 100
        r, g, b = r * (1 + df * .3) - df * 20, g * (1 + df * .3) - df * 20, b * (1 + df * .3) - df * 20
    if sep > 0:
        tr_, tg, tb = r, g, b
        r = tr_ * (1 - sep) + (.393 * tr_ + .769 * tg + .189 * tb) * sep
        g = tg * (1 - sep) + (.349 * tr_ + .686 * tg + .168 * tb) * sep
        b = tb * (1 - sep) + (.272 * tr_ + .534 * tg + .131 * tb) * sep
    tc = _hex_rgb(p.get("colortint"))
    if tc != (255, 255, 255):
        r, g, b = r * .65 + tc[0] * .35, g * .65 + tc[1] * .35, b * .65 + tc[2] * .35
    out = np.stack([r, g, b], axis=-1)
    return _clip8(out)


def _add_diff(arr: np.ndarray, blur: np.ndarray, sf: float) -> np.ndarray:
    """arr + sf * (arr - blur), in strips so a big picture does not need gigabytes."""
    out = np.empty_like(arr)
    step = max(1, 1_500_000 // max(1, arr.shape[1]))
    for y in range(0, arr.shape[0], step):
        a = arr[y:y + step].astype(np.float32)
        out[y:y + step] = _clip8(a + sf * (a - blur[y:y + step].astype(np.float32)))
    return out


def clarity(rgb: np.ndarray, amount: float) -> np.ndarray:
    h, w = rgb.shape[:2]
    im = Image.fromarray(rgb)
    step = 4
    r = max(2, round(min(w, h) / 120))
    small = im.resize((max(1, math.ceil(w / step)), max(1, math.ceil(h / step))), Image.BOX).filter(ImageFilter.BoxBlur(r))
    blur = np.asarray(small.resize((w, h), Image.BILINEAR))
    return _add_diff(rgb, blur, amount / 60.0)


def usm(rgb: np.ndarray, amount: float) -> np.ndarray:
    blur = np.asarray(Image.fromarray(rgb).filter(ImageFilter.GaussianBlur(1.2)))
    return _add_diff(rgb, blur, amount / 30.0)


def vignette(rgb: np.ndarray, amount: float) -> np.ndarray:
    h, w = rgb.shape[:2]
    cx, cy = w / 2, h / 2
    mr = math.hypot(cx, cy)
    out = np.empty_like(rgb)
    step = max(1, 1_500_000 // max(1, w))
    xs = (np.arange(w, dtype=np.float32) - cx) ** 2
    for y in range(0, h, step):
        ys = ((np.arange(y, min(h, y + step), dtype=np.float32) - cy) ** 2)[:, None]
        f = np.clip(1 - (np.sqrt(ys + xs[None, :]) / mr) * (amount / 100), .2, 1)[..., None]
        out[y:y + step] = _clip8(rgb[y:y + step].astype(np.float32) * f)
    return out


def grain(rgb: np.ndarray, amount: float, seed=None) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h, w = rgb.shape[:2]
    gs = amount / 100 * 40
    out = np.empty_like(rgb)
    step = max(1, 1_500_000 // max(1, w))
    for y in range(0, h, step):
        n = (rng.random((min(step, h - y), w), dtype=np.float32) - .5) * gs
        out[y:y + step] = _clip8(rgb[y:y + step].astype(np.float32) + n[..., None])
    return out


def process(rgb: np.ndarray, params: dict, seed=None) -> np.ndarray:
    """rgb: HxWx3 uint8 -> processed HxWx3 uint8. Same order as the original studio:
    tone / colour -> clarity -> sharpness -> vignette -> grain."""
    p = dict(DEFAULTS)
    p.update(params or {})
    if is_default(p):
        return rgb
    h, w = rgb.shape[:2]
    out = np.empty_like(rgb)
    step = max(1, 1_500_000 // max(1, w))
    for y in range(0, h, step):
        out[y:y + step] = _pointwise(rgb[y:y + step], p)
    if p["clarity"] > 0:
        out = clarity(out, p["clarity"])
    if p["sharpness"] > 0:
        out = usm(out, p["sharpness"])
    if p["vignette"] > 0:
        out = vignette(out, p["vignette"])
    if p["grain"] > 0:
        out = grain(out, p["grain"], seed)
    return out


def process_pil(im: Image.Image, params: dict, seed=None) -> Image.Image:
    """RGBA/RGB PIL image in, same mode out (alpha is kept)."""
    rgba = im.convert("RGBA")
    arr = np.asarray(rgba)
    rgb = process(np.ascontiguousarray(arr[..., :3]), params, seed)
    out = np.dstack([rgb, arr[..., 3]])
    return Image.fromarray(out, "RGBA")


# ------------------------------------------------------------------------------------------------ export
EXPORT_FORMATS = (("PNG (lossless)", "png"), ("JPEG (compressed)", "jpg"), ("WebP (modern)", "webp"),
                  ("BMP (uncompressed)", "bmp"), ("TIFF (professional)", "tiff"))
QUALITIES = ((100, "100% (max)"), (98, "98% (excellent)"), (95, "95% (very good)"), (92, "92% (high)"),
             (85, "85% (good)"), (75, "75% (balanced)"), (60, "60% (compact)"))
DPIS = (72, 96, 150, 300, 600)


def export_dims(w, h, scale=1.0, custom_w=0):
    if custom_w and custom_w > 0:
        return int(custom_w), max(1, round(custom_w * h / w))
    return max(1, round(w * scale)), max(1, round(h * scale))


def save_export(im: Image.Image, path: str, fmt: str, quality=95, dpi=300, bits=8, size=None) -> str:
    """Writes the picture. fmt: png / jpg / webp / bmp / tiff. bits=16 gives a 16-bit-per-channel PNG / TIFF
    (the picture itself still only has 8 bits of information per channel). Returns the real path."""
    if size and tuple(size) != im.size:
        im = im.resize(tuple(size), Image.LANCZOS)
    fmt = fmt.lower()
    root, ext = os.path.splitext(path)
    want = {"jpg": ".jpg", "jpeg": ".jpg", "png": ".png", "webp": ".webp", "bmp": ".bmp", "tiff": ".tif", "tif": ".tif"}[fmt]
    if ext.lower() not in (want, ".jpeg" if want == ".jpg" else want, ".tiff" if want == ".tif" else want):
        path = root + want
    has_alpha = im.mode == "RGBA" and im.getchannel("A").getextrema()[0] < 255
    if fmt in ("jpg", "jpeg"):
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im.convert("RGBA"), mask=im.convert("RGBA").getchannel("A"))
        bg.save(path, "JPEG", quality=int(quality), dpi=(dpi, dpi), subsampling=0 if quality >= 95 else 2, optimize=True)
    elif fmt == "webp":
        im.convert("RGBA" if has_alpha else "RGB").save(path, "WEBP", quality=int(quality), method=4)
    elif fmt == "bmp":
        im.convert("RGB").save(path, "BMP", dpi=(dpi, dpi))
    elif fmt in ("tiff", "tif"):
        if bits == 16:
            _save_tiff16(im, path, dpi)
        else:
            im.convert("RGBA" if has_alpha else "RGB").save(path, "TIFF", dpi=(dpi, dpi), compression="tiff_lzw")
    else:
        if bits == 16:
            _save_png16(im, path, dpi)
        else:
            im.convert("RGBA" if has_alpha else "RGB").save(path, "PNG", dpi=(dpi, dpi))
    return path


def _save_tiff16(im: Image.Image, path: str, dpi: int):
    """Uncompressed little-endian TIFF, 16 bits per channel, written by hand (no extra package needed)."""
    import struct
    a = (np.asarray(im.convert("RGB")).astype(np.uint16) * 257).astype("<u2")
    h, w, _ = a.shape
    data = a.tobytes()
    n = 12
    ifd_off = 8 + len(data) + (len(data) & 1)
    extra = ifd_off + 2 + n * 12 + 4                      # where the out-of-line values start
    bps_off, res_off = extra, extra + 6
    ent = lambda tag, typ, cnt, val: struct.pack("<HHII", tag, typ, cnt, val)  # noqa: E731
    tags = [ent(256, 4, 1, w), ent(257, 4, 1, h), ent(258, 3, 3, bps_off), ent(259, 3, 1, 1), ent(262, 3, 1, 2),
            ent(273, 4, 1, 8), ent(277, 3, 1, 3), ent(278, 4, 1, h), ent(279, 4, 1, len(data)),
            ent(282, 5, 1, res_off), ent(283, 5, 1, res_off + 8), ent(296, 3, 1, 2)]
    with open(path, "wb") as f:
        f.write(b"II*\x00" + struct.pack("<I", ifd_off))
        f.write(data)
        if len(data) & 1:
            f.write(b"\x00")
        f.write(struct.pack("<H", n) + b"".join(tags) + struct.pack("<I", 0))
        f.write(struct.pack("<HHH", 16, 16, 16) + struct.pack("<II", int(dpi), 1) + struct.pack("<II", int(dpi), 1))


def _save_png16(im: Image.Image, path: str, dpi: int):
    """16-bit RGB PNG written by hand (zlib + chunks), with the DPI in a pHYs chunk."""
    import struct
    import zlib
    a = (np.asarray(im.convert("RGB")).astype(np.uint16) * 257).astype(">u2")
    h, w, _ = a.shape
    raw = np.zeros((h, 1 + w * 6), dtype=np.uint8)
    raw[:, 1:] = a.reshape(h, w * 3).view(np.uint8).reshape(h, w * 6)

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    ppm = int(round(dpi / 0.0254))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, 2, 0, 0, 0)))
        f.write(chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1)))
        f.write(chunk(b"IDAT", zlib.compress(raw.tobytes(), 6)))
        f.write(chunk(b"IEND", b""))


# ------------------------------------------------------------------------------------------------ safe creative ops
def _font(size: int, bold=False):
    names = (["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"] if bold else ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"])
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default()


def _num(v, d=0.0):
    try:
        return float(v)
    except Exception:
        return d


def _aspect(s):
    try:
        a, b = str(s).replace("/", ":").split(":")
        return float(a) / float(b)
    except Exception:
        return None


def run_ops(im: Image.Image, ops: list, ref: Image.Image | None = None) -> tuple:
    """Applies the list of operations the AI asked for. Returns (picture, [notes about skipped operations])."""
    im = im.convert("RGBA")
    notes = []
    for o in ops or []:
        if not isinstance(o, dict):
            continue
        name = str(o.get("op", "")).lower()
        try:
            W, H = im.size
            if name == "crop":
                asp = _aspect(o.get("aspect")) if o.get("aspect") else None
                if asp:
                    nw, nh = (W, round(W / asp)) if W / H > asp is False else (min(W, round(H * asp)), min(H, round(W / asp)))
                    if W / H > asp:
                        nw, nh = round(H * asp), H
                    else:
                        nw, nh = W, round(W / asp)
                    x, y = (W - nw) // 2, (H - nh) // 2
                    fx, fy = _num(o.get("x"), -1), _num(o.get("y"), -1)
                    if 0 <= fx <= 1:
                        x = int(round((W - nw) * fx))
                    if 0 <= fy <= 1:
                        y = int(round((H - nh) * fy))
                else:
                    x, y = int(_num(o.get("x")) * W), int(_num(o.get("y")) * H)
                    nw, nh = int(_num(o.get("w"), 1) * W), int(_num(o.get("h"), 1) * H)
                nw, nh = max(1, min(nw, W - x)), max(1, min(nh, H - y))
                im = im.crop((x, y, x + nw, y + nh))
            elif name == "resize":
                w, h = int(_num(o.get("width"))), int(_num(o.get("height")))
                if w <= 0 and h <= 0:
                    continue
                if w <= 0:
                    w = round(W * h / H)
                if h <= 0:
                    h = round(H * w / W)
                im = im.resize((max(1, min(w, 12000)), max(1, min(h, 12000))), Image.LANCZOS)
            elif name == "rotate":
                im = im.rotate(-_num(o.get("angle")), expand=True, resample=Image.BICUBIC, fillcolor=(0, 0, 0, 0))
            elif name == "flip":
                im = ImageOps.mirror(im) if str(o.get("dir", "h")).lower().startswith("h") else ImageOps.flip(im)
            elif name in ("rounded", "round_corners"):
                rad = int(min(W, H) * max(0, min(50, _num(o.get("radius_pct"), 8))) / 100)
                m = Image.new("L", im.size, 0)
                ImageDraw.Draw(m).rounded_rectangle((0, 0, W - 1, H - 1), rad, fill=255)
                im.putalpha(ImageChops.multiply(im.getchannel("A"), m))
            elif name == "border":
                bw = max(1, int(min(W, H) * max(0, min(30, _num(o.get("width_pct"), 3))) / 100))
                col = _hex_rgb(o.get("color", "#ffffff"))
                bg = Image.new("RGBA", (W + 2 * bw, H + 2 * bw), col + (255,))
                bg.alpha_composite(im, (bw, bw))
                im = bg
            elif name == "pad":
                asp = _aspect(o.get("aspect")) or W / H
                nw, nh = (W, round(W / asp)) if W / H > asp else (round(H * asp), H)
                bg = Image.new("RGBA", (nw, nh), _hex_rgb(o.get("color", "#000000")) + (255,))
                bg.alpha_composite(im, ((nw - W) // 2, (nh - H) // 2))
                im = bg
            elif name == "text":
                txt = str(o.get("text", ""))[:300]
                size = max(8, int(W * max(1, min(40, _num(o.get("size_pct"), 5))) / 100))
                f = _font(size, bool(o.get("bold")))
                lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
                d = ImageDraw.Draw(lay)
                col = _hex_rgb(o.get("color", "#ffffff")) + (int(255 * max(0, min(1, _num(o.get("opacity"), 1)))),)
                bb = d.textbbox((0, 0), txt, font=f)
                tw, th = bb[2] - bb[0], bb[3] - bb[1]
                ax, ay = _num(o.get("x"), .5) * W, _num(o.get("y"), .5) * H
                anc = str(o.get("anchor", "center")).lower()
                x = ax - (tw / 2 if "center" in anc or anc in ("t", "b", "top", "bottom") else tw if anc.endswith("r") or anc == "right" else 0)
                y = ay - (th / 2 if "center" in anc or anc in ("l", "r", "left", "right") else th if anc.startswith("b") else 0)
                if o.get("shadow", False):
                    d.text((x - bb[0] + size * .04, y - bb[1] + size * .04), txt, font=f, fill=(0, 0, 0, col[3] // 2))
                d.text((x - bb[0], y - bb[1]), txt, font=f, fill=col)
                im = Image.alpha_composite(im, lay)
            elif name == "overlay":
                if ref is None:
                    notes.append("overlay: no reference picture attached")
                    continue
                rr = ref.convert("RGBA")
                tw = max(1, int(W * max(1, min(100, _num(o.get("width_pct"), 15))) / 100))
                th = max(1, round(rr.height * tw / rr.width))
                rr = rr.resize((tw, th), Image.LANCZOS)
                op = max(0, min(1, _num(o.get("opacity"), 1)))
                if op < 1:
                    rr.putalpha(rr.getchannel("A").point(lambda v: int(v * op)))
                ax, ay = _num(o.get("x"), .95) * W, _num(o.get("y"), .95) * H
                anc = str(o.get("anchor", "br")).lower()
                x = ax - (tw if anc.endswith("r") else tw / 2 if "c" in anc else 0)
                y = ay - (th if anc.startswith("b") else th / 2 if anc.startswith("c") or anc == "center" else 0)
                lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
                lay.paste(rr, (int(x), int(y)), rr)
                im = Image.alpha_composite(im, lay)
            elif name == "blur":
                im = im.filter(ImageFilter.GaussianBlur(max(0, min(60, _num(o.get("radius"), 4)))))
            elif name == "grayscale":
                a = im.getchannel("A")
                im = ImageOps.grayscale(im.convert("RGB")).convert("RGBA")
                im.putalpha(a)
            elif name == "invert":
                a = im.getchannel("A")
                im = ImageOps.invert(im.convert("RGB")).convert("RGBA")
                im.putalpha(a)
            else:
                notes.append(f"unknown operation: {name}")
        except Exception as e:  # noqa
            notes.append(f"{name}: {e}")
    return im, notes
