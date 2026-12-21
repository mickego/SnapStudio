"""Offline AI enlarging and sharpening (Real-ESRGAN 'general x4 v3', run with ONNX Runtime) plus a classic
non-AI method that always works. No picture ever leaves the computer.

The model enlarges 4 times and rebuilds edges and texture on the way. For 2x / 3x the result is reduced again, and for
sharpening it is reduced all the way back to the original size. Pictures are processed in overlapping tiles, so the
memory use stays the same for any picture size."""
import os
import threading

import numpy as np
from PIL import Image, ImageFilter

MODEL_DIR = os.path.join(os.path.dirname(__file__), "models")
MODEL = os.path.join(MODEL_DIR, "realesr-general-x4v3.onnx")
WEIGHTS = os.path.join(MODEL_DIR, "realesr-general-x4v3.npz")
TILE, PAD = 320, 24                 # every tile has the same size: graphics drivers prepare the model only once
MAX_PIXELS = 100_000_000            # largest result (about 400 MB in memory)


class Cancelled(Exception):
    pass


# ------------------------------------------------------------------------------------------------ AI engine
class Engine:
    """Loads the model on first use; graphics card (DirectML) when possible, else the processor."""

    def __init__(self):
        self.lock = threading.Lock()
        self.sess = None
        self.key = None
        self.cpu_only = False
        self.error = ""

    def available(self) -> bool:
        if not (os.path.exists(MODEL) and os.path.exists(WEIGHTS)):
            self.error = "model files missing"
            return False
        try:
            import onnxruntime  # noqa: F401
            return True
        except Exception as e:  # noqa - ImportError, or a DLL that could not be loaded
            self.error = str(e)
            return False

    def device(self) -> str:
        """'gpu', 'cpu' or '' (not loaded yet)."""
        if self.sess is None:
            return ""
        return "gpu" if "DmlExecutionProvider" in self.sess.get_providers() else "cpu"

    def _load(self, denoise: float):
        import onnxruntime as ort
        key = (round(denoise, 2), self.cpu_only)
        if self.sess is not None and key == self.key:
            return
        so = ort.SessionOptions()
        so.log_severity_level = 3
        dml = not self.cpu_only and "DmlExecutionProvider" in ort.get_available_providers()
        if dml:                     # required by DirectML
            so.enable_mem_pattern = False
            so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        else:                       # leave one core for the rest of the computer
            so.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1)
        names, values = [], []
        for name, arr in self._weights(key[0]).items():
            names.append(name)
            values.append(ort.OrtValue.ortvalue_from_numpy(arr))
        so.add_external_initializers(names, values)
        prov = (["DmlExecutionProvider"] if dml else []) + ["CPUExecutionProvider"]
        try:
            self.sess = ort.InferenceSession(MODEL, so, providers=prov)
        except Exception:
            if not dml:
                raise
            self.cpu_only = True
            return self._load(denoise)
        self._keep = values         # the session uses this memory directly
        self.key = key

    @staticmethod
    def _weights(denoise: float) -> dict:
        """The model comes in two trainings, 'strong' removes noise and 'weak' keeps it. Mixing their weights
        gives everything in between (the method recommended by the makers of the model)."""
        out = {}
        with np.load(WEIGHTS) as z:
            for name in z.files:
                kind, n = name.split("/", 1)
                if kind == "strong":
                    out[n] = (z[name].astype(np.float32) * denoise + z["weak/" + n].astype(np.float32) * (1 - denoise)).astype(np.float32)
        return out

    def run(self, x: np.ndarray, denoise: float) -> np.ndarray:
        with self.lock:
            self._load(denoise)
            try:
                y = self.sess.run(None, {"x": x})[0]
                if self.device() == "gpu" and not np.isfinite(y).all():
                    raise RuntimeError("bad result from the graphics driver")
                return y
            except Exception:
                if self.device() != "gpu":
                    raise
                self.cpu_only = True          # driver trouble: go on with the processor
                self._load(denoise)
                return self.sess.run(None, {"x": x})[0]


ENGINE = Engine()


# ------------------------------------------------------------------------------------------------ tiles
def _tiles(n: int):
    core = TILE - 2 * PAD
    return [(a, min(n, a + core)) for a in range(0, n, core)]


def _mirror(first: int, n: int) -> np.ndarray:
    """TILE positions from 'first'; positions outside 0..n-1 are mirrored back into the picture."""
    if n == 1:
        return np.zeros(TILE, int)
    i = np.abs(np.arange(first, first + TILE)) % (2 * n - 2)
    return np.minimum(i, 2 * n - 2 - i)


def _padded(rgb: np.ndarray, x0, y0) -> np.ndarray:
    """TILE x TILE pixels starting PAD before (x0, y0); outside, the picture is mirrored (repeated
    edge pixels make the AI draw false lines along the border)."""
    h, w = rgb.shape[:2]
    return rgb[_mirror(y0 - PAD, h)[:, None], _mirror(x0 - PAD, w)[None, :]]


def ai_scale(rgb: np.ndarray, scale: int, strength=1.0, denoise=0.5, progress=None, cancel=None, engine=None) -> np.ndarray:
    """rgb HxWx3 uint8 -> (H*scale)x(W*scale)x3 uint8, scale 1-4. strength mixes with the plain enlarged picture."""
    engine = engine or ENGINE
    h, w = rgb.shape[:2]
    out = np.empty((h * scale, w * scale, 3), np.uint8)
    rows, cols = _tiles(h), _tiles(w)
    done = 0
    for y0, y1 in rows:
        for x0, x1 in cols:
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            t = _padded(rgb, x0, y0)
            y = engine.run((t.astype(np.float32) / 255).transpose(2, 0, 1)[None], denoise)[0]
            big = (np.clip(y, 0, 1) * 255 + .5).astype(np.uint8).transpose(1, 2, 0)
            size = (TILE * scale, TILE * scale)
            if scale != 4:
                big = np.asarray(Image.fromarray(big).resize(size, Image.LANCZOS))
            if strength != 1.0:
                base = np.asarray(Image.fromarray(t).resize(size, Image.LANCZOS)).astype(np.float32)
                big = (np.clip(base + strength * (big - base), 0, 255) + .5).astype(np.uint8)
            a, b = PAD * scale, PAD * scale
            ch, cw = (y1 - y0) * scale, (x1 - x0) * scale
            out[y0 * scale:y1 * scale, x0 * scale:x1 * scale] = big[a:a + ch, b:b + cw]
            done += 1
            if progress:
                progress(done / (len(rows) * len(cols)))
    return out


# ------------------------------------------------------------------------------------------------ classic
def smart_sharpen(rgb: np.ndarray, strength=1.0, denoise=0.5, radius=1.2) -> np.ndarray:
    """Sharpens brightness only, leaves weak differences (noise) alone and limits the light and dark halos that a
    normal unsharp mask draws along edges."""
    if strength <= 0:
        return rgb
    im = Image.fromarray(rgb)
    lum = im.convert("L")
    k = max(3, int(radius * 2) | 1)
    lo, hi = np.asarray(lum.filter(ImageFilter.MinFilter(k))), np.asarray(lum.filter(ImageFilter.MaxFilter(k)))
    fine, wide = np.asarray(lum.filter(ImageFilter.GaussianBlur(radius))), np.asarray(lum.filter(ImageFilter.GaussianBlur(radius * 2.5)))
    lum = np.asarray(lum)
    out = np.empty_like(rgb)
    step = max(1, 1_500_000 // max(1, rgb.shape[1]))
    core, over = 1 + 7 * denoise, 6.0
    for y in range(0, rgb.shape[0], step):
        s = slice(y, y + step)
        l0 = lum[s].astype(np.float32)
        d = 1.6 * (l0 - fine[s]) + .5 * (l0 - wide[s])
        d *= d * d / (d * d + core * core)                       # soft threshold for noise
        new = np.clip(l0 + strength * d, lo[s] - over * strength, hi[s] + over * strength)
        out[s] = np.clip(rgb[s] + (new - l0)[..., None] + .5, 0, 255).astype(np.uint8)
    return out


# ------------------------------------------------------------------------------------------------ whole pictures
def target_size(w, h, factor=1.0, width=0):
    if width:
        return int(width), max(1, round(width * h / w))
    return max(1, round(w * factor)), max(1, round(h * factor))


def enhance(im: Image.Image, size=None, method="ai", strength=1.0, denoise=0.5, progress=None, cancel=None) -> Image.Image:
    """Sharpens (size None or the same) or enlarges a picture. method: 'ai' or 'classic'. Transparency is kept."""
    im = im.convert("RGBA")
    size = tuple(size or im.size)
    if size[0] * size[1] > MAX_PIXELS:
        raise ValueError("The result would be too large.")
    arr = np.asarray(im)
    rgb = np.ascontiguousarray(arr[..., :3])
    factor = max(size[0] / im.width, size[1] / im.height)
    if method == "ai":
        scale = min(4, max(1, int(np.ceil(factor - 1e-6))))
        while scale > 1 and im.width * im.height * scale * scale > MAX_PIXELS:
            scale -= 1
        out = Image.fromarray(ai_scale(rgb, scale, strength, denoise, progress, cancel))
        if out.size != size:
            out = out.resize(size, Image.LANCZOS)
    else:
        big = Image.fromarray(rgb)
        if size != im.size:
            big = big.resize(size, Image.LANCZOS)
        out = Image.fromarray(smart_sharpen(np.asarray(big), strength, denoise, 1.2 * max(1.0, factor * .8)))
        if progress:
            progress(1.0)
    out = out.convert("RGBA")
    a = im.getchannel("A")
    if a.getextrema()[0] < 255:
        out.putalpha(a if size == im.size else a.resize(size, Image.LANCZOS))
    return out


def selftest() -> str:
    """Used by the build: loads the model and enlarges a small picture. Returns 'gpu' or 'cpu'."""
    if not ENGINE.available():
        raise RuntimeError("AI engine not available: " + ENGINE.error)
    im = Image.new("RGB", (40, 30), (200, 40, 40))
    out = enhance(im, (160, 120))
    if out.size != (160, 120) or abs(out.getpixel((80, 60))[0] - 200) > 12:
        raise RuntimeError("AI engine gives a wrong result")
    return ENGINE.device()
