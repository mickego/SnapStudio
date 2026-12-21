"""Image Studio functions without AI (numpy / Pillow only, no Qt): noise reduction, one colour at a time,
a mask for local adjustments, and the healing brush."""
import math

import numpy as np
from PIL import Image, ImageFilter

STRIP = 512


class Mask:
    """Where local adjustments apply: 0..255, possibly smaller than the picture. Never changed in place (undo keeps old ones)."""
    MAX = 2400

    def __init__(self, a: np.ndarray):
        self.a = a

    @classmethod
    def size_for(cls, w, h) -> tuple:
        k = min(1.0, cls.MAX / max(w, h))
        return max(1, round(w * k)), max(1, round(h * k))

    def at(self, w, h) -> np.ndarray:
        if self.a.shape == (h, w):
            return self.a
        return np.asarray(Image.fromarray(self.a).resize((w, h), Image.BILINEAR))

    def painted(self, stroke: np.ndarray, erase=False) -> "Mask":
        if erase:
            return Mask((self.a.astype(np.uint16) * (255 - stroke) // 255).astype(np.uint8))
        return Mask(np.maximum(self.a, stroke))

    def inverted(self) -> "Mask":
        return Mask(255 - self.a)

    def empty(self) -> bool:
        return not bool((self.a > 3).any())


# ------------------------------------------------------------------------------------------------ noise reduction
def _box(a: np.ndarray, r: int) -> np.ndarray:
    """Mean over a (2r+1)^2 window, edges mirrored."""
    n = 2 * r + 1
    p = np.pad(a, r, mode="symmetric" if min(a.shape) >= r else "edge").astype(np.float64)
    c = np.cumsum(p, axis=0)
    c[n:] -= c[:-n].copy()
    c = np.cumsum(c[n - 1:], axis=1)
    c[:, n:] -= c[:, :-n].copy()
    return (c[:, n - 1:] / (n * n)).astype(np.float32)


def _guided(a: np.ndarray, r: int, eps: float) -> np.ndarray:
    """Smooths a, but keeps everything that varies clearly more than eps (edges and details)."""
    m = _box(a, r)
    v = np.maximum(0, _box(a * a, r) - m * m)
    k = np.maximum(0, v - eps * .5) / (v + eps * .5 + 1e-6)
    return _box(k, r) * a + _box(m * (1 - k), r)


def noise_level(l0: np.ndarray) -> float:
    """Standard deviation of the noise, judged from the flattest fine structure (Immerkaer's mask, robust version)."""
    a = l0.astype(np.float32)
    if a.shape[0] < 5 or a.shape[1] < 5:
        return 0.0
    d = (a[:-2, :-2] + a[:-2, 2:] + a[2:, :-2] + a[2:, 2:] + 4 * a[1:-1, 1:-1]
         - 2 * (a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:]))
    d = np.abs(d[::max(1, d.shape[0] // 700), ::max(1, d.shape[1] // 700)])
    return float(np.median(d)) / .6745 / 6


def denoise(rgb: np.ndarray, amount: float) -> np.ndarray:
    """amount 0..100. Colour specks are smoothed harder than brightness, which carries the details."""
    if amount <= 0 or min(rgb.shape[:2]) < 8:
        return rgb
    k = amount / 100 * .8
    ycc = np.asarray(Image.fromarray(rgb).convert("YCbCr"))
    sy = min(40.0, max(1.5, noise_level(ycc[..., 0])))
    sc = min(40.0, max(1.5, noise_level(ycc[..., 1]), noise_level(ycc[..., 2])))
    out = np.empty_like(rgb)
    h, pad = rgb.shape[0], 20
    for y in range(0, h, STRIP):
        y0, y1 = max(0, y - pad), min(h, y + STRIP + pad)
        s = ycc[y0:y1].astype(np.float32)
        lum = _guided(s[..., 0], 2, (2.0 * k * sy) ** 2)
        lum = _guided(lum, 4, (.8 * k * sy) ** 2)
        ch = [_guided(s[..., i], 6, (4.0 * k * sc) ** 2) for i in (1, 2)]
        part = np.stack([lum] + ch, axis=-1)[y - y0:y - y0 + min(STRIP, h - y)]
        out[y:y + STRIP] = np.asarray(Image.fromarray(np.clip(part + .5, 0, 255).astype(np.uint8), "YCbCr").convert("RGB"))
    return out


# ------------------------------------------------------------------------------------------------ one colour at a time
HUES = {"red": 0, "orange": 30, "yellow": 58, "green": 120, "aqua": 180, "blue": 225, "purple": 270, "magenta": 315}


def _hue_table(hsl: dict) -> np.ndarray:
    """361 x 3: hue shift, saturation and lightness for every hue; neighbouring colours fade into each other."""
    x = np.array([v - 360 for v in list(HUES.values())[-1:]] + list(HUES.values()) + [360])
    vals = [hsl[k] for k in HUES]
    y = np.array([vals[-1]] + vals + [vals[0]], dtype=np.float32)
    t = np.arange(361)
    return np.stack([np.interp(t, x, y[:, i]) for i in range(3)], axis=-1).astype(np.float32)


def hue_sat(d: np.ndarray) -> tuple:
    """(hue 0..360, saturation 0..1, max, min) of an RGB float array."""
    mx, mn = d.max(axis=-1), d.min(axis=-1)
    c = mx - mn
    s = np.where(c > 0, c, 1)
    r, g, b = d[..., 0], d[..., 1], d[..., 2]
    h = np.where(mx == r, ((g - b) / s) % 6, np.where(mx == g, (b - r) / s + 2, (r - g) / s + 4)) * 60
    return h, c / np.maximum(mx, 1), mx, mn


def nearest_hue(rgb) -> str | None:
    h, s, mx, _mn = hue_sat(np.array(rgb, dtype=np.float32))
    if s < .12 or mx < 20:
        return None
    return min(HUES, key=lambda k: abs((float(h) - HUES[k] + 180) % 360 - 180))


def apply_hsl(rgb: np.ndarray, hsl: dict) -> np.ndarray:
    """uint8 in and out. Greys are left alone; the effect grows with how strong the colour is.
    Which colour a pixel has is judged from slightly smoothed colours, otherwise noise gives speckles."""
    y, cb, cr = Image.fromarray(rgb).convert("YCbCr").split()
    smooth = Image.merge("YCbCr", (y, cb.filter(ImageFilter.GaussianBlur(2.5)), cr.filter(ImageFilter.GaussianBlur(2.5)))).convert("RGB")
    smooth = np.asarray(smooth)
    table, out = _hue_table(hsl), np.empty_like(rgb)
    for a in range(0, rgb.shape[0], STRIP):
        out[a:a + STRIP] = np.clip(_hsl_strip(rgb[a:a + STRIP].astype(np.float32), smooth[a:a + STRIP].astype(np.float32), table) + .5, 0, 255)
    return out


def _hsl_strip(d, smooth, table):
    h, s, _a, _b = hue_sat(smooth)
    t = table[np.clip(np.rint(h), 0, 360).astype(np.int32)]
    w = np.clip((s - .07) / .23, 0, 1)
    w = w * w * (3 - 2 * w)
    h, _s, mx, mn = hue_sat(d)
    dh = t[..., 0] * .4 * w                                        # +-100 on the slider = 40 degrees
    if np.any(dh):
        hh = ((h + dh) / 60) % 6
        c = mx - mn
        out = np.empty_like(d)
        for i, n in enumerate((5, 3, 1)):
            k = (n + hh) % 6
            out[..., i] = mx - c * np.clip(np.minimum(k, 4 - k), 0, 1)
    else:
        out = d
    lum = (out @ np.array([.299, .587, .114], np.float32))[..., None]
    out = lum + (out - lum) * (1 + t[..., 1] / 100 * w)[..., None]
    li = (t[..., 2] / 100 * w)[..., None]
    return np.where(li < 0, out * (1 + .6 * li), out + (255 - out) * .55 * li)


# ------------------------------------------------------------------------------------------------ healing brush
def _dilate(m: np.ndarray, r: int) -> np.ndarray:
    im = Image.fromarray((m * 255).astype(np.uint8))
    while r > 0:
        k = min(r, 7)
        im = im.filter(ImageFilter.MaxFilter(2 * k + 1))
        r -= k
    return np.asarray(im) > 0


def _membrane(diff, ring, shape):
    """Spreads the colour difference along the rim smoothly over the whole area (inverse distance)."""
    ys, xs = np.nonzero(ring)
    if len(ys) == 0:
        return np.zeros(shape + (3,), np.float32)
    pick = np.linspace(0, len(ys) - 1, min(240, len(ys))).astype(int)
    ys, xs = ys[pick].astype(np.float32), xs[pick].astype(np.float32)
    vals = diff[ys.astype(int), xs.astype(int)]
    gh, gw = min(48, shape[0]), min(48, shape[1])
    gy = (np.arange(gh) + .5) * shape[0] / gh - .5
    gx = (np.arange(gw) + .5) * shape[1] / gw - .5
    yy, xx = np.meshgrid(gy, gx, indexing="ij")
    w = 1 / (((yy.reshape(-1, 1) - ys) ** 2 + (xx.reshape(-1, 1) - xs) ** 2) + 1) ** 1.5
    g = ((w @ vals) / w.sum(axis=1, keepdims=True)).reshape(gh, gw, 3).astype(np.float32)
    return np.stack([np.asarray(Image.fromarray(g[..., i]).resize((shape[1], shape[0]), Image.BILINEAR)) for i in range(3)], axis=-1)


def _best_offset(rgb, part, bad, box, rng):
    """Where the surroundings look most like the rim of the damaged part. part / bad: masks in the full picture."""
    H, W = bad.shape
    x0, y0, x1, y1 = box
    size = max(x1 - x0, y1 - y0)
    f = max(1, size // 22)
    tgt = rgb[y0:y1:f, x0:x1:f].astype(np.float32)
    inner = part[y0:y1:f, x0:x1:f]
    ring = ~bad[y0:y1:f, x0:x1:f]
    if ring.sum() < 4:
        return None
    reach = int(3.2 * size) + 12
    step = max(1, size // 7)
    cand = [(dx, dy) for dy in range(-reach, reach + 1, step) for dx in range(-reach, reach + 1, step)
            if max(abs(dx), abs(dy)) >= size // 3 and x0 + dx >= 0 and y0 + dy >= 0 and x1 + dx <= W and y1 + dy <= H]
    if len(cand) > 1400:
        cand = [cand[i] for i in rng.choice(len(cand), 1400, replace=False)]

    def score(dx, dy):
        sb = bad[y0 + dy:y1 + dy:f, x0 + dx:x1 + dx:f]
        if (sb & (inner | ring)).any():
            return None
        src = rgb[y0 + dy:y1 + dy:f, x0 + dx:x1 + dx:f].astype(np.float32)
        e = float(((src - tgt)[ring] ** 2).mean())
        a, b = src[inner], src[ring]
        # another spot inside the source would only move the problem
        e += 1.0 * float(((a.mean(axis=0) - b.mean(axis=0)) ** 2).mean()) + .3 * float(((a.std(axis=0) - b.std(axis=0)) ** 2).mean())
        return e * (1 + .15 * math.hypot(dx, dy) / reach) + .5 * math.hypot(dx, dy) / reach

    best = None
    for dx, dy in cand:
        s = score(dx, dy)
        if s is not None and (best is None or s < best[0]):
            best = (s, dx, dy)
    if best is None:
        return None
    r = step
    while r > 1:                                                   # fine-tune
        r = max(1, r // 2)
        _s, bx, by = best
        for dy in (-r, 0, r):
            for dx in (-r, 0, r):
                x, y = bx + dx, by + dy
                if (dx or dy) and x0 + x >= 0 and y0 + y >= 0 and x1 + x <= W and y1 + y <= H:
                    s = score(x, y)
                    if s is not None and s < best[0]:
                        best = (s, x, y)
    return best[1], best[2]


def heal(rgb: np.ndarray, mask: np.ndarray, radius: float, offset=None) -> tuple:
    """Replaces the masked pixels with texture from nearby, adapted to the colours around the edge.
    offset = (dx, dy) to a source chosen by the user, else it is searched for. Returns (picture, everything filled?)."""
    out = rgb.copy()
    bad = mask > 100
    H, W = bad.shape
    rng = np.random.default_rng(1)
    ys, xs = np.nonzero(bad)
    if len(ys) == 0:
        return out, True
    tile = int(max(24, radius * 3.2))                              # long scratches are done piece by piece
    ty, tx = (ys - ys.min()) // tile, (xs - xs.min()) // tile
    ok = True
    left = bad.copy()
    for k in np.unique(ty * 100000 + tx):
        sel = (ty * 100000 + tx) == k
        yy, xx = ys[sel], xs[sel]
        part = np.zeros_like(bad)
        part[yy, xx] = True
        rim = max(3, int(min(radius, 60) * .35))
        x0, x1 = max(0, xx.min() - rim), min(W, xx.max() + rim + 1)
        y0, y1 = max(0, yy.min() - rim), min(H, yy.max() + rim + 1)
        off = offset or _best_offset(out, part, left, (x0, y0, x1, y1), rng)
        if off is None:
            ok = False
            continue
        dx, dy = off
        gy, gx = np.clip(np.arange(y0, y1) + dy, 0, H - 1), np.clip(np.arange(x0, x1) + dx, 0, W - 1)
        src = out[np.ix_(gy, gx)].astype(np.float32)
        box = (slice(y0, y1), slice(x0, x1))
        near = _dilate(part[box], rim) & ~left[box]
        tgt = out[box].astype(np.float32)
        fixed = src + _membrane(tgt - src, near, src.shape[:2])
        soft = np.asarray(Image.fromarray((_dilate(part[box], 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.0))).astype(np.float32) / 255
        soft = np.where(part[box], 1.0, np.where(left[box], 0.0, soft))[..., None]
        out[box] = np.clip(tgt + (fixed - tgt) * soft + .5, 0, 255).astype(np.uint8)
        left[yy, xx] = False
    return out, ok


def heal_picture(rgb: np.ndarray, stroke: np.ndarray, at: tuple, radius: float, offset=None) -> tuple:
    """Like heal(), but only touches the neighbourhood of the stroke. stroke: mask of its own size with its top left at `at`."""
    H, W = rgb.shape[:2]
    x, y = at
    h, w = stroke.shape
    pad = int(3.4 * max(24, radius * 3.2)) + int(radius) * 2 + 40
    if offset:
        pad = max(pad, abs(offset[0]) + 8, abs(offset[1]) + 8)
    x0, y0, x1, y1 = max(0, x - pad), max(0, y - pad), min(W, x + w + pad), min(H, y + h + pad)
    m = np.zeros((y1 - y0, x1 - x0), np.uint8)
    sx0, sy0, sx1, sy1 = max(x, 0), max(y, 0), min(x + w, W), min(y + h, H)
    if sx1 <= sx0 or sy1 <= sy0:
        return rgb, True
    m[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = stroke[sy0 - y:sy1 - y, sx0 - x:sx1 - x]
    part, ok = heal(rgb[y0:y1, x0:x1], m, radius, offset)
    out = rgb.copy()
    out[y0:y1, x0:x1] = part
    return out, ok
