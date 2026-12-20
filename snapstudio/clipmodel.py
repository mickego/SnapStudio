"""Markers on the video timeline split the film into clips; every clip has a speed (0 = cut out).

The speed ranges used by the exporter (`speed_segments`, a list of (from, to, speed)) stay the single source of truth for
speed and cuts. Markers (`markers`, a list of times) only add extra boundaries. Pure functions - no Qt - so they can be tested."""

EPS = 1e-6
SPEEDS = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0, 8.0)


def normalize(segs):
    """Sorted, speed-1 ranges dropped, neighbours with the same speed merged."""
    out = []
    for a, b, s in sorted((round(a, 3), round(b, 3), round(s, 4)) for a, b, s in segs):
        if b - a < 0.02 or abs(s - 1.0) < 1e-4:
            continue
        if out and abs(out[-1][1] - a) < 1e-3 and abs(out[-1][2] - s) < 1e-4:
            out[-1] = (out[-1][0], b, s)
        else:
            out.append((a, b, s))
    return out


def speed_at(segs, t):
    for a, b, s in segs:
        if a - EPS <= t < b - EPS:
            return s
    return 1.0


def boundaries(segs, markers, dur):
    pts = {0.0, round(dur, 3)}
    for m in markers:
        if 0.02 < m < dur - 0.02:
            pts.add(round(m, 3))
    for a, b, _ in segs:
        pts.add(round(max(0.0, a), 3)); pts.add(round(min(dur, b), 3))
    out = sorted(pts)
    clean = [out[0]]
    for p in out[1:]:                      # drop boundaries closer than 20 ms to the previous one
        if p - clean[-1] >= 0.02:
            clean.append(p)
    if clean[-1] < dur - 0.02:
        clean.append(round(dur, 3))
    elif clean[-1] != round(dur, 3):
        clean[-1] = round(dur, 3)
    return clean


def clips(segs, markers, dur):
    """[(a, b, speed)] covering the whole film."""
    pts = boundaries(segs, markers, dur)
    return [(a, b, speed_at(segs, (a + b) / 2)) for a, b in zip(pts, pts[1:])]


def set_speed(segs, a, b, speed):
    """Give [a, b] this speed (0 = cut, 1 = normal); everything else keeps its speed."""
    out = []
    for x, y, s in segs:
        if y <= a + EPS or x >= b - EPS:
            out.append((x, y, s))
            continue
        if x < a - EPS:
            out.append((x, a, s))
        if y > b + EPS:
            out.append((b, y, s))
    out.append((a, b, speed))
    return normalize(out)


def add_marker(markers, t, dur):
    t = round(t, 3)
    if t <= 0.05 or t >= dur - 0.05 or any(abs(m - t) < 0.05 for m in markers):
        return list(markers), False
    return sorted(list(markers) + [t]), True


def nearest_boundary(segs, markers, dur, t, tol):
    pts = boundaries(segs, markers, dur)[1:-1]
    if not pts:
        return None
    p = min(pts, key=lambda x: abs(x - t))
    return p if abs(p - t) <= tol else None


def remove_boundary(segs, markers, dur, t):
    """Joins the clip before and after boundary t; the merged clip gets the speed of the clip on the left."""
    cl = clips(segs, markers, dur)
    for i in range(1, len(cl)):
        if abs(cl[i][0] - t) < 1e-3:
            left, right = cl[i - 1], cl[i]
            segs = set_speed(segs, left[0], right[1], left[2])
            markers = [m for m in markers if abs(m - t) > 1e-3]
            return segs, markers
    return segs, markers


def move_boundary(segs, markers, dur, old, new):
    """Moves a boundary between its neighbours; speeds follow the clips."""
    cl = clips(segs, markers, dur)
    for i in range(1, len(cl)):
        if abs(cl[i][0] - old) < 1e-3:
            lo, hi = cl[i - 1][0] + 0.05, cl[i][1] - 0.05
            new = round(min(max(new, lo), hi), 3)
            ls, rs = cl[i - 1][2], cl[i][2]
            rest = [s for s in segs if s[1] <= cl[i - 1][0] + EPS or s[0] >= cl[i][1] - EPS]
            rest += [(cl[i - 1][0], new, ls), (new, cl[i][1], rs)]
            return normalize(rest), sorted([m for m in markers if abs(m - old) > 1e-3] + [new]), new
    return segs, markers, old


def selection_segments(chosen, dur, fps, join):
    """chosen = [(a, b, length, speed)] (length = seconds of the source used, counted from the start of the clip).
    Returns (t_in, t_out, segments): everything outside the chosen clips is cut out, so the exporter joins the clips with
    the transition it already knows. Clips that touch get a one-frame cut between them when a transition is wanted."""
    chosen = sorted(chosen)
    segs = []
    frame = max(0.025, 1.0 / max(1.0, fps))
    prev_end, prev_cut = None, False
    for a, b, length, speed in chosen:
        end = min(b, a + max(0.05, length))
        start = a
        if prev_end is not None:
            if start - prev_end > 1e-3:
                segs.append((prev_end, start, 0.0))
            elif join != "none" and not prev_cut:
                segs.append((start, start + frame, 0.0))
                start += frame
        if end - start >= 0.02:
            segs.append((start, end, speed))
        prev_cut = b - end > 1e-3
        if prev_cut:
            segs.append((end, b, 0.0))
        prev_end = b if prev_cut else end
    return chosen[0][0], chosen[-1][1], normalize(segs)
