"""The adjustments of Image Studio on video: for the whole film, or different for single clips. No Qt.

A state is (film, clips): film = parameters as in studio_engine.DEFAULTS, clips = ((from, to, parameters), ...) in source
seconds; a clip with its own parameters does not use those of the film. States are never changed in place (undo keeps old ones).

Everything that only depends on the colour of a pixel is put in one 3D table, which Pillow applies in a few hundredths of a
second. Noise reduction, clarity, sharpness and grain are slower; they are left out while the film is playing."""
import json
import threading

import numpy as np
from PIL import Image, ImageChops, ImageFilter

from . import studio_engine as E
from . import studio_local as SL

SLOW = ("denoise", "clarity", "sharpness", "grain")
EFFECTS = SLOW + ("vignette",)
COLOR = tuple(k for k in E.DEFAULTS if k not in EFFECTS and k != "mask")
N = 52                      # 255 / 51 = 5: every step of the table is a whole colour value
TOL = 0.002                 # clip limits are rounded to milliseconds, frame times are not
EMPTY = (E.DEFAULTS, ())


# ------------------------------------------------------------------------------------------------ state
def active(state) -> bool:
    return any(not E.is_default(p) for p in (state[0], *(c[2] for c in state[1])))


def at(state, t: float) -> dict:
    for a, b, p in state[1]:
        if a - TOL <= t < b - TOL:
            return p
    return state[0]


def own(state, a: float, b: float) -> bool:
    """True if the clip a..b has adjustments of its own."""
    return any(x - TOL <= (a + b) / 2 < y for x, y, _p in state[1])


def _without(clips, a, b) -> list:
    out = []
    for x, y, p in clips:
        if y <= a + TOL or x >= b - TOL:
            out.append((x, y, p))
            continue
        if x < a - TOL:
            out.append((x, a, p))
        if y > b + TOL:
            out.append((b, y, p))
    return out


def change(state, ranges, values: dict):
    """Changes these values; ranges = [(from, to), ...] or None for the whole film."""
    film, clips = state
    if ranges is None:
        return {**film, **values}, clips
    out = list(clips)
    for a, b in ranges:
        p = {**at(state, (a + b) / 2), **values}
        out = _without(out, a, b) + [(a, b, p)]
    return film, tuple(sorted(out, key=lambda c: c[0]))


def clear(state, ranges):
    """These clips follow the whole film again."""
    out = list(state[1])
    for a, b in ranges:
        out = _without(out, a, b)
    return state[0], tuple(sorted(out, key=lambda c: c[0]))


def edges(state) -> list:
    return [x for a, b, _p in state[1] for x in (a, b)]


def moved(state, old: float, new: float):
    """A marker was dragged from old to new."""
    f = lambda x: new if abs(x - old) < TOL else x  # noqa: E731
    return state[0], tuple((f(a), f(b), p) for a, b, p in state[1] if f(b) - f(a) > .02)


def joined(state, a: float, m: float, b: float):
    """The marker at m, between the clips a..m and m..b, was removed: the left clip decides."""
    if own(state, a, m):
        return change(state, [(a, b)], at(state, (a + m) / 2))
    return clear(state, [(m, b)])


def to_json(state) -> dict:
    return {"film": E.preset_of(state[0]), "clips": [[a, b, E.preset_of(p)] for a, b, p in state[1]]}


def from_json(d, duration: float):
    """Damaged parts are left out."""
    if not isinstance(d, dict):
        return EMPTY
    clips = []
    for c in d.get("clips") or ():
        try:
            a, b = max(0.0, float(c[0])), min(duration, float(c[1]))
            if b - a > .02:
                clips = _without(clips, a, b) + [(a, b, E.clean_params(c[2]))]
        except (TypeError, ValueError, IndexError, KeyError):
            continue
    return E.clean_params(d.get("film")), tuple(sorted(clips, key=lambda c: c[0]))


# ------------------------------------------------------------------------------------------------ pixels
_lock = threading.Lock()
_luts: dict = {}
_vigs: dict = {}


def _remember(cache: dict, key, make):
    with _lock:
        if key in cache:
            return cache[key]
    v = make()
    with _lock:
        while len(cache) >= 24:
            cache.pop(next(iter(cache)))
        cache[key] = v
    return v


def _make_lut(p: dict):
    v = np.arange(N, dtype=np.uint8) * 5
    r, g, b = np.meshgrid(v, v, v, indexing="ij")                # blue varies fastest: the frames are BGRA
    c = np.stack([r, g, b], axis=-1).reshape(1, -1, 3)
    if p["hsl"] != E.DEFAULTS["hsl"]:
        d = c.astype(np.float32)
        c = np.clip(SL._hsl_strip(d, d, SL._hue_table(p["hsl"])) + .5, 0, 255).astype(np.uint8)
    out = E._pointwise(c, p, E.tone_luts(p))[..., ::-1].astype(np.float32) / 255
    return ImageFilter.Color3DLUT(N, out.reshape(-1))


def _lut(p: dict):
    q = {k: p[k] for k in COLOR}
    if all(q[k] == E.DEFAULTS[k] for k in COLOR):
        return None
    return _remember(_luts, json.dumps(q, sort_keys=True), lambda: _make_lut(p))


def _vignette(w, h, amount):
    def make():
        m = Image.fromarray(E.vignette(np.full((h, w, 3), 255, np.uint8), amount)[..., 0])
        return Image.merge("RGBA", (m, m, m, Image.new("L", (w, h), 255)))
    return _remember(_vigs, (w, h, amount), make)


def is_slow(p: dict) -> bool:
    return any(p[k] > 0 for k in SLOW)


def apply(buf, w: int, h: int, p: dict, seed=0, fast=False):
    """buf: one BGRA frame. Returns the adjusted frame as a new bytearray (or buf itself if nothing changes).
    Same order as Image Studio, except that noise reduction comes after the colours. fast: leaves out the slow effects."""
    if E.is_default(p):
        return buf
    im = Image.frombuffer("RGBA", (w, h), buf, "raw", "RGBA", 0, 1)
    lut = _lut(p)
    if lut is not None:
        im = im.filter(lut)
    if fast or not is_slow(p):
        if p["vignette"] > 0:
            im = ImageChops.multiply(im, _vignette(w, h, p["vignette"]))
        return bytearray(im.tobytes())
    a = np.array(im)
    rgb = np.ascontiguousarray(a[..., 2::-1])
    if p["denoise"] > 0:
        rgb = SL.denoise(rgb, p["denoise"])
    if p["clarity"] > 0:
        rgb = E.clarity(rgb, p["clarity"])
    if p["sharpness"] > 0:
        rgb = E.usm(rgb, p["sharpness"])
    if p["vignette"] > 0:
        rgb = E.vignette(rgb, p["vignette"])
    if p["grain"] > 0:
        rgb = E.grain(rgb, p["grain"], seed)
    a[..., 2::-1] = rgb
    return bytearray(a.tobytes())


def grader(state, w, h, fps, fast=False):
    """A function (t, buf) -> buf for the player and the exporter (any thread), or None if there is nothing to do."""
    if not active(state):
        return None
    return lambda t, buf: apply(buf, w, h, at(state, t), int(round(t * fps)), fast)
