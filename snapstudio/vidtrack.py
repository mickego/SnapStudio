"""Object tracking and text scanning for the video editor (numpy only - no OpenCV needed)."""
import subprocess

import numpy as np

from . import videoengine as ve
from .items import LineItem, PathItem, PolyItem, TextItem

_NOWIN = ve._NOWIN if hasattr(ve, "_NOWIN") else 0


# ------------------------------------------------------------------------------ helpers
def item_rect(it):
    """Scene rectangle (x, y, w, h) covered by an annotation, without selection handles."""
    from PySide6.QtCore import QRectF
    if hasattr(it, "rect") and it.kind != "spotlight":
        r = it.mapRectToScene(it.rect)
    elif isinstance(it, (PathItem, PolyItem)):
        r = it.mapRectToScene(it._path.boundingRect())
    elif isinstance(it, LineItem):
        r = it.mapRectToScene(QRectF(it.p1, it.p2).normalized())
    elif isinstance(it, TextItem):
        r = it.sceneBoundingRect()
    else:
        r = it.sceneBoundingRect()
    return r.x(), r.y(), r.width(), r.height()


def track_offset(track, t: float) -> tuple:
    """Linear interpolation of [[t, dx, dy], ...] (clamped at both ends)."""
    if not track:
        return 0.0, 0.0
    if t <= track[0][0]:
        return float(track[0][1]), float(track[0][2])
    if t >= track[-1][0]:
        return float(track[-1][1]), float(track[-1][2])
    lo, hi = 0, len(track) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if track[mid][0] <= t:
            lo = mid
        else:
            hi = mid
    a, b = track[lo], track[hi]
    k = (t - a[0]) / max(1e-6, b[0] - a[0])
    return a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k


# ------------------------------------------------------------------------------ frames
def small_size(info, width=480):
    sw = max(32, min(width, info.w) // 2 * 2)
    sh = max(32, int(round(info.h * sw / info.w / 2)) * 2)
    return sw, sh


def read_gray(info, t0: float, t1: float, fps: float, width=480):
    """Returns (times, frames[n,h,w] uint8, scale) for the span, decoded at low resolution."""
    sw, sh = small_size(info, width)
    cmd = [ve.ffmpeg_exe(), "-loglevel", "error", "-ss", f"{max(0.0, t0):.3f}", "-i", info.path, "-t",
           f"{max(0.05, t1 - t0):.3f}", "-an", "-vf", f"fps={fps:g},scale={sw}:{sh},format=gray", "-f", "rawvideo",
           "-pix_fmt", "gray", "-"]
    p = subprocess.run(cmd, capture_output=True, creationflags=_NOWIN)
    raw = np.frombuffer(p.stdout, np.uint8)
    n = len(raw) // (sw * sh)
    frames = raw[: n * sw * sh].reshape(n, sh, sw)
    times = [t0 + i / fps for i in range(n)]
    return times, frames, info.w / sw


# ------------------------------------------------------------------------------ matching
def _integral(a):
    s = np.zeros((a.shape[0] + 1, a.shape[1] + 1), np.float64)
    s[1:, 1:] = a.cumsum(0).cumsum(1)
    return s


def match(window: np.ndarray, tmpl: np.ndarray):
    """Normalised cross-correlation of tmpl inside window. Returns (dy, dx, score) of the best top-left offset."""
    wh, ww = window.shape
    th, tw = tmpl.shape
    if wh < th or ww < tw or th < 4 or tw < 4:
        return 0, 0, 0.0
    w = window.astype(np.float64)
    t0 = tmpl.astype(np.float64)
    t0 = t0 - t0.mean()
    tn = np.sqrt((t0 ** 2).sum())
    if tn < 1e-6:
        return 0, 0, 0.0
    F = np.fft.rfft2(w)
    G = np.fft.rfft2(t0, s=(wh, ww))
    corr = np.fft.irfft2(F * np.conj(G), s=(wh, ww))[: wh - th + 1, : ww - tw + 1]
    S, S2 = _integral(w), _integral(w * w)
    n = th * tw

    def box(I):
        return I[th:, tw:] - I[:-th, tw:] - I[th:, :-tw] + I[:-th, :-tw]
    var = np.maximum(box(S2) - box(S) ** 2 / n, 1e-3)
    ncc = corr / (np.sqrt(var) * tn)
    iy, ix = np.unravel_index(int(np.argmax(ncc)), ncc.shape)
    return int(iy), int(ix), float(ncc[iy, ix])


def _follow(frames, i0, step, rect, search):
    """Tracks rect (x,y,w,h in small-frame px) from frame i0 in direction step. Returns {index: (x, y, score)}."""
    H, W = frames[0].shape
    x, y, w, h = [float(v) for v in rect]
    x0, y0 = int(round(x)), int(round(y))
    w, h = int(round(w)), int(round(h))
    out = {i0: (x, y, 1.0)}
    cx0, cy0 = max(0, min(x0, W - w)), max(0, min(y0, H - h))
    tmpl = frames[i0][cy0:cy0 + h, cx0:cx0 + w].astype(np.float32)
    vx = vy = 0.0
    i = i0 + step
    while 0 <= i < len(frames):
        px, py = x + vx, y + vy
        sx0 = int(max(0, round(px) - search))
        sy0 = int(max(0, round(py) - search))
        sx1 = int(min(W, round(px) + w + search))
        sy1 = int(min(H, round(py) + h + search))
        win = frames[i][sy0:sy1, sx0:sx1]
        dy, dx, score = match(win, tmpl)
        if score >= 0.45:
            nx, ny = sx0 + dx, sy0 + dy
            vx, vy = 0.6 * vx + 0.4 * (nx - x), 0.6 * vy + 0.4 * (ny - y)
            x, y = float(nx), float(ny)
            patch = frames[i][int(ny):int(ny) + h, int(nx):int(nx) + w]
            if patch.shape == tmpl.shape and score > 0.7:
                tmpl = 0.85 * tmpl + 0.15 * patch.astype(np.float32)
        else:                                       # lost: coast along the last motion
            x, y = px, py
            vx, vy = vx * 0.8, vy * 0.8
        x = min(max(-w * 0.5, x), W - w * 0.5)
        y = min(max(-h * 0.5, y), H - h * 0.5)
        out[i] = (x, y, score)
        i += step
    return out


def track(info, rect, t_ref: float, t_start: float, t_end: float, max_frames=900):
    """Follows the picture content inside rect (scene px at time t_ref) over [t_start, t_end].

    Returns (track, quality): track = [[t, dx, dy], ...] in full-resolution px relative to t_ref,
    quality = share of frames that were matched with confidence (0..1)."""
    span = max(0.1, t_end - t_start)
    fps = min(info.fps, 15.0, max_frames / span)
    times, frames, k = read_gray(info, t_start, t_end, fps)
    if len(frames) < 2:
        return [[t_ref, 0.0, 0.0]], 0.0
    i0 = int(min(len(frames) - 1, max(0, round((t_ref - t_start) * fps))))
    x, y, w, h = rect
    srect = (x / k, y / k, max(8.0, w / k), max(8.0, h / k))
    search = max(14, int(0.35 * max(srect[2], srect[3])) + 8)
    res = _follow(frames, i0, +1, srect, search)
    res.update({i: v for i, v in _follow(frames, i0, -1, srect, search).items() if i != i0})
    good = sum(1 for v in res.values() if v[2] >= 0.45)
    bx, by = res[i0][0], res[i0][1]
    pts = [[round(times[i], 3), round((res[i][0] - bx) * k, 1), round((res[i][1] - by) * k, 1)] for i in sorted(res)]
    return pts, good / max(1, len(res))


# ------------------------------------------------------------------------------ OCR scan
def _iou(a, b):
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    ix = max(0.0, min(ax0 + aw, bx0 + bw) - max(ax0, bx0))
    iy = max(0.0, min(ay0 + ah, by0 + bh) - max(ay0, by0))
    inter = ix * iy
    return inter / max(1e-6, aw * ah + bw * bh - inter)


def scan_text(info, t0, t1, interval, kinds, custom, ocr_cfg, ocr_mod, mask_mod, progress=None):
    """OCR every `interval` seconds, find sensitive text, merge repeats into [(t_start, t_end, rect)]."""
    from . import imaging
    boxes = []          # dict(rect, t0, t1)
    t = t0
    n = max(1, int((t1 - t0) / interval) + 1)
    i = 0
    while t <= t1 + 1e-6:
        img = ve.read_frame(info, t)
        if img is not None:
            res = ocr_mod.recognize(img, ocr_cfg.get("engine", "auto"), ocr_cfg.get("lang", ""),
                                    ocr_cfg.get("tesseract_path", ""), ocr_cfg.get("upscale", True))
            for kind, r in mask_mod.find_sensitive(res, kinds, custom):
                for b in boxes:
                    if t - b["t1"] <= interval * 1.6 and _iou(b["rect"], r) > 0.45:
                        b["t1"] = t
                        b["rect"] = tuple((p + q) / 2 for p, q in zip(b["rect"], r))
                        break
                else:
                    boxes.append({"rect": tuple(r), "t0": t, "t1": t})
        i += 1
        if progress:
            progress(i / n)
        t += interval
    half = interval / 2
    return [(max(0.0, b["t0"] - half), min(info.duration, b["t1"] + half), b["rect"]) for b in boxes]
