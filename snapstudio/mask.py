"""Find sensitive text (personnummer, e-mail, IPs, cards ...) in OCR results."""
import re

KINDS = {
    "personnummer": "Personal ID numbers (personnummer)",
    "email": "E-mail addresses",
    "ip": "IP addresses",
    "phone": "Phone numbers",
    "card": "Card numbers",
    "iban": "IBAN / account numbers",
    "url": "Web addresses",
}
PATTERNS = {
    "personnummer": r"(?<!\d)(?:19|20)?\d{6}[-+]?\d{4}(?!\d)",
    "email": r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
    "ip": r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)",
    "phone": r"(?:\+|00)\d{1,3}[\d\s\-]{7,14}\d|(?<!\d)0\d{1,3}[-\s]?\d{2,3}[\s-]?\d{2}[\s-]?\d{2,3}(?!\d)",
    "card": r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)",
    "iban": r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,4})?\b",
    "url": r"(?:https?://|www\.)\S+",
}


def luhn(digits: str) -> bool:
    ds = [int(c) for c in digits if c.isdigit()]
    if len(ds) < 10:
        return False
    s = 0
    for i, d in enumerate(reversed(ds)):
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        s += d
    return s % 10 == 0


def _valid(kind: str, text: str) -> bool:
    digits = re.sub(r"\D", "", text)
    if kind == "personnummer":
        d = digits[-10:]
        if len(digits) not in (10, 12):
            return False
        mm, dd = int(d[2:4]), int(d[4:6])
        return 1 <= mm <= 12 and 1 <= dd <= 91 and luhn(d)
    if kind == "card":
        return 13 <= len(digits) <= 19 and luhn(digits)
    if kind == "ip":
        return all(int(p) <= 255 for p in text.split("."))
    if kind == "phone":
        return 8 <= len(digits) <= 15
    return True


def find_sensitive(result, kinds=None, custom=None) -> list:
    """Returns [(kind, (x, y, w, h))] in image pixels. `custom`: list of words or 're:pattern'."""
    kinds = list(kinds) if kinds is not None else list(KINDS)
    pats = [(k, re.compile(PATTERNS[k], re.I if k in ("email", "url") else 0)) for k in kinds if k in PATTERNS]
    for c in custom or []:
        c = c.strip()
        if not c:
            continue
        try:
            pats.append(("custom", re.compile(c[3:] if c.lower().startswith("re:") else re.escape(c), re.I)))
        except re.error:
            pass
    by_line = {}
    for w in result.words:
        by_line.setdefault(w.line, []).append(w)
    hits = []
    for ln, ws in by_line.items():
        text, spans = "", []
        for w in ws:
            if text:
                text += " "
            spans.append((len(text), len(text) + len(w.text), w))
            text += w.text
        taken = set()
        for kind, rx in pats:
            for m in rx.finditer(text):
                if not _valid(kind, m.group(0)):
                    continue
                sel = [w for a, b, w in spans if a < m.end() and b > m.start()]
                if not sel or any(id(w) in taken for w in sel):
                    continue
                taken.update(id(w) for w in sel)
                x0 = min(w.x for w in sel); y0 = min(w.y for w in sel)
                x1 = max(w.x + w.w for w in sel); y1 = max(w.y + w.h for w in sel)
                hits.append((kind, (x0, y0, x1 - x0, y1 - y0)))
    return hits
