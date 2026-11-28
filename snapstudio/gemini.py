"""Google Gemini (Generative Language API) client - pure standard library (urllib), no extra packages.

Covers: model listing, text/vision questions, image generation and editing, video upload (Files API),
and structured "edit plans" (JSON) that the editor turns into annotations on the image or video timeline.
"""
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

BASE_URL = "https://generativelanguage.googleapis.com"
KEY_URL = "https://aistudio.google.com/apikey"
DOCS_URL = "https://ai.google.dev/gemini-api/docs"
PRICING_URL = "https://ai.google.dev/gemini-api/docs/pricing"

# Suggestions only - the real list is fetched from the API ("Refresh models" in Settings).
DEFAULT_TEXT_MODEL = "gemini-3.8-flash"
DEFAULT_IMAGE_MODEL = "gemini-3.1-flash-image"
SUGGESTED_TEXT = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-4-argon",
                  "gemini-3.1-pro-preview", "gemini-2.5-flash", "gemini-2.5-pro"]
SUGGESTED_IMAGE = ["gemini-3.1-flash-image", "gemini-3.1-flash-lite-image", "gemini-3-pro-image",
                   "gemini-2.5-flash-image"]


class GeminiError(Exception):
    pass


# ------------------------------------------------------------------------------ key storage
def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    src = Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out))
    if not ok:
        raise OSError("DPAPI failed")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def encode_key(key: str) -> str:
    """Store the API key encrypted for this Windows user (DPAPI); elsewhere only base64-obfuscated."""
    key = (key or "").strip()
    if not key:
        return ""
    if sys.platform == "win32":
        try:
            return "dpapi:" + base64.b64encode(_dpapi(key.encode("utf-8"), True)).decode()
        except Exception:
            pass
    return "b64:" + base64.b64encode(key.encode("utf-8")).decode()


def decode_key(stored: str) -> str:
    if not stored:
        return ""
    try:
        if stored.startswith("dpapi:"):
            return _dpapi(base64.b64decode(stored[6:]), False).decode("utf-8")
        if stored.startswith("b64:"):
            return base64.b64decode(stored[4:]).decode("utf-8")
    except Exception:
        return ""
    return stored      # plain text typed straight into config.json


def get_key(cfg) -> str:
    return decode_key(cfg.get("gemini.key", "")) or os.environ.get("GEMINI_API_KEY", "")


def set_key(cfg, key: str):
    cfg.set("gemini.key", encode_key(key))


def mask_key(key: str) -> str:
    return "" if not key else (key[:4] + "..." + key[-4:] if len(key) > 10 else "****")


# ------------------------------------------------------------------------------ parts
def text_part(t: str) -> dict:
    return {"text": t}


def image_part(data: bytes, mime="image/png") -> dict:
    return {"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}}


def file_part(uri: str, mime: str) -> dict:
    return {"file_data": {"mime_type": mime, "file_uri": uri}}


@dataclass
class GenResult:
    text: str = ""
    images: list = field(default_factory=list)      # list[bytes]
    raw: dict = field(default_factory=dict)


def _first(d: dict, *names):
    for n in names:
        if n in d:
            return d[n]
    return None


def parse_json_loose(text: str):
    """JSON from a model answer that may be wrapped in ``` fences or have text around it."""
    t = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    try:
        return json.loads(t)
    except Exception:
        pass
    a, b = t.find("{"), t.rfind("}")
    if a >= 0 and b > a:
        try:
            return json.loads(t[a:b + 1])
        except Exception:
            pass
    raise GeminiError("The answer was not valid JSON.")


# ------------------------------------------------------------------------------ client
class GeminiClient:
    def __init__(self, key: str, base: str = "", timeout: float = 180.0):
        self.key = (key or "").strip()
        self.base = (base or BASE_URL).rstrip("/")
        self.timeout = timeout

    # ---- low level
    def _open(self, url, data=None, headers=None, method=None, timeout=None):
        if not self.key:
            raise GeminiError("NO_KEY")
        h = {"x-goog-api-key": self.key}
        h.update(headers or {})
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            return urllib.request.urlopen(req, timeout=timeout or self.timeout)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            try:
                msg = json.loads(body)["error"]["message"]
            except Exception:
                msg = body[:300]
            raise GeminiError(f"HTTP {e.code}: {msg}") from None
        except urllib.error.URLError as e:
            raise GeminiError(f"Network error: {e.reason}") from None
        except TimeoutError:
            raise GeminiError("The request timed out.") from None

    def _json(self, path, body=None, method=None, timeout=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        hdr = {"Content-Type": "application/json"} if data is not None else {}
        with self._open(self.base + path, data, hdr, method or ("POST" if data is not None else "GET"), timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    # ---- models
    def list_models(self) -> list:
        out, token = [], ""
        for _ in range(10):
            q = "?pageSize=1000" + (f"&pageToken={urllib.parse.quote(token)}" if token else "")
            d = self._json("/v1beta/models" + q, timeout=30)
            for m in d.get("models", []):
                name = m.get("name", "").split("/", 1)[-1]
                out.append({"name": name, "display": m.get("displayName", name),
                            "methods": m.get("supportedGenerationMethods", []) or []})
            token = d.get("nextPageToken", "")
            if not token:
                break
        return out

    @staticmethod
    def split_models(models: list):
        """-> (text_models, image_models) names, newest-looking first."""
        gen = [m for m in models if "generateContent" in m["methods"]]
        names = [m["name"] for m in gen]
        image = [n for n in names if "image" in n and "imagen" not in n]
        text = [n for n in names if n not in image and not re.search(r"embed|tts|audio|live|robotics|veo|imagen|aqa|omni", n)]
        key = lambda n: ("preview" in n or "exp" in n, n)  # noqa: E731  stable before preview
        return sorted(text, key=key), sorted(image, key=key)

    def check(self) -> int:
        """Validates the key; returns the number of models available."""
        return len(self.list_models())

    # ---- generate
    def generate(self, model: str, contents, system: str = "", json_mode=False, image_out=False,
                 aspect: str = "", temperature: float | None = None, timeout=None) -> GenResult:
        if isinstance(contents, list) and contents and "parts" not in contents[0]:
            contents = [{"role": "user", "parts": contents}]
        body = {"contents": contents}
        gc = {}
        if json_mode:
            gc["responseMimeType"] = "application/json"
        if image_out:
            gc["responseModalities"] = ["TEXT", "IMAGE"]
            if aspect and aspect != "auto":
                gc["imageConfig"] = {"aspectRatio": aspect}
        if temperature is not None:
            gc["temperature"] = temperature
        if gc:
            body["generationConfig"] = gc
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        d = self._json(f"/v1beta/models/{urllib.parse.quote(model)}:generateContent", body, timeout=timeout)
        return self._parse(d)

    @staticmethod
    def _parse(d: dict) -> GenResult:
        res = GenResult(raw=d)
        pf = d.get("promptFeedback") or {}
        if pf.get("blockReason") and not d.get("candidates"):
            raise GeminiError(f"The request was blocked by Google's safety filter ({pf['blockReason']}).")
        cands = d.get("candidates") or []
        if not cands:
            raise GeminiError("Gemini returned no answer.")
        c = cands[0]
        for p in (c.get("content") or {}).get("parts", []):
            if p.get("thought"):
                continue
            if "text" in p:
                res.text += p["text"]
            inl = _first(p, "inlineData", "inline_data")
            if inl and inl.get("data"):
                res.images.append(base64.b64decode(inl["data"]))
        fr = c.get("finishReason", "")
        if not res.text and not res.images:
            raise GeminiError(f"Gemini returned an empty answer (finish reason: {fr or 'unknown'}).")
        return res

    # ---- files (video)
    def upload_file(self, path: str, mime: str, progress=None) -> dict:
        size = os.path.getsize(path)
        meta = json.dumps({"file": {"display_name": os.path.basename(path)[:100]}}).encode()
        hdr = {"X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
               "X-Goog-Upload-Header-Content-Length": str(size), "X-Goog-Upload-Header-Content-Type": mime,
               "Content-Type": "application/json"}
        with self._open(self.base + "/upload/v1beta/files", meta, hdr, "POST", 60) as r:
            url = r.headers.get("x-goog-upload-url") or r.headers.get("X-Goog-Upload-URL")
        if not url:
            raise GeminiError("The upload service did not return an upload address.")
        with open(path, "rb") as f:
            data = f.read()
        hdr = {"Content-Length": str(size), "X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize"}
        if progress:
            progress(0.2)
        with self._open(url, data, hdr, "POST", max(120, size / 200_000)) as r:
            info = json.loads(r.read().decode("utf-8"))
        f = info.get("file", info)
        deadline = time.time() + 300
        while f.get("state", "ACTIVE") == "PROCESSING" and time.time() < deadline:
            time.sleep(2)
            f = self._json("/v1beta/" + f["name"], timeout=30)
        if f.get("state") == "FAILED":
            raise GeminiError("Google could not process the uploaded video.")
        if progress:
            progress(1.0)
        return {"uri": f["uri"], "name": f.get("name", ""), "mime": mime}

    def delete_file(self, name: str):
        try:
            self._json("/v1beta/" + name, method="DELETE", timeout=20)
        except Exception:
            pass


# ------------------------------------------------------------------------------ edit plans
PLAN_SYSTEM = """You are the editing assistant inside a screenshot / video annotation program.
Return ONLY a JSON object: {"summary": "<one or two sentences in the user's language>", "ops": [ ... ]}.
All coordinates are fractions of the picture: x and y from 0 (left/top) to 1 (right/bottom); w and h are fractions
of the width/height; (x, y) is the top-left corner of boxes. Colors are hex like "#ff0000".
Allowed ops:
  {"type":"text","text":"...","x":0.1,"y":0.8,"size":0.06,"color":"#ffffff","start":0,"end":3}
  {"type":"box","shape":"rect|ellipse|highlight|blur|redact","x":..,"y":..,"w":..,"h":..,"color":"#ff0000","fill":false,"start":0,"end":3}
  {"type":"arrow","x1":..,"y1":..,"x2":..,"y2":..,"color":"#ff0000","start":0,"end":3}
  {"type":"bubble","text":"...","x":..,"y":..,"w":..,"h":..,"tail_x":..,"tail_y":..,"start":0,"end":3}
  {"type":"step","number":1,"x":..,"y":..,"color":"#e53935","start":0,"end":3}
text size is the text height as a fraction of the picture height (typically 0.04-0.10).
"start"/"end" are seconds and only used for video; omit them for still images.
Optional on every op: "fade": seconds of fade in and out, "opacity": 5-100.
{video_ops}Be precise about positions: look at where things really are in the picture. Do not invent ops the user did not ask for.
Write all visible text in the language the user wrote their request in."""

VIDEO_OPS = """Video only:
  {"type":"speed","start":5,"end":8,"speed":0.33}   (speed 0.33 = slow motion, 2 = twice as fast)
  {"type":"trim","start":2,"end":40}                (only keep this part of the film)
"""


def plan_system(video: bool) -> str:
    return PLAN_SYSTEM.replace("{video_ops}", VIDEO_OPS if video else "")


def clean_plan(plan, duration: float | None = None) -> tuple[str, list]:
    """Validates a model plan; returns (summary, ops) with sane numbers."""
    if isinstance(plan, list):
        plan = {"ops": plan}
    if not isinstance(plan, dict):
        raise GeminiError("The plan has the wrong format.")
    ops_in = plan.get("ops")
    if not isinstance(ops_in, list):
        raise GeminiError("The plan contains no list of operations.")
    num = lambda v, d=0.0: float(v) if isinstance(v, (int, float)) else d  # noqa: E731
    clamp = lambda v: min(max(num(v), 0.0), 1.0)  # noqa: E731
    out = []
    for o in ops_in:
        if not isinstance(o, dict):
            continue
        t = str(o.get("type", "")).lower()
        n = {"type": t}
        if t in ("text", "bubble"):
            n["text"] = str(o.get("text", ""))[:500]
            if not n["text"]:
                continue
        if t in ("text", "box", "bubble", "step"):
            n["x"], n["y"] = clamp(o.get("x", 0.1)), clamp(o.get("y", 0.1))
        if t in ("box", "bubble"):
            n["w"], n["h"] = min(max(num(o.get("w", 0.2)), 0.01), 1.0), min(max(num(o.get("h", 0.1)), 0.01), 1.0)
        if t == "box":
            n["shape"] = o.get("shape", "rect") if o.get("shape") in ("rect", "ellipse", "highlight", "blur", "redact") else "rect"
            n["fill"] = bool(o.get("fill", False))
        if t == "bubble":
            if "tail_x" in o and "tail_y" in o:
                n["tail_x"], n["tail_y"] = clamp(o["tail_x"]), clamp(o["tail_y"])
        if t == "text":
            n["size"] = min(max(num(o.get("size", 0.06)), 0.01), 0.5)
        if t == "step":
            n["number"] = int(num(o.get("number", 1), 1))
        if t == "arrow":
            n["x1"], n["y1"], n["x2"], n["y2"] = (clamp(o.get(k, 0.5)) for k in ("x1", "y1", "x2", "y2"))
        if t in ("speed", "trim"):
            if duration is None:
                continue          # not for images
            n["speed"] = min(max(num(o.get("speed", 1.0), 1.0), 0.05), 20.0)
        elif t not in ("text", "box", "arrow", "bubble", "step"):
            continue
        if o.get("color"):
            n["color"] = str(o["color"])
        if "opacity" in o:
            n["opacity"] = int(min(max(num(o["opacity"], 100), 5), 100))
        if "fade" in o:
            n["fade"] = min(max(num(o["fade"]), 0.0), 10.0)
        if duration is not None:
            s, e = num(o.get("start", 0.0)), num(o.get("end", duration))
            s = min(max(s, 0.0), duration)
            e = min(max(e, s + 0.05), duration)
            n["start"], n["end"] = round(s, 3), round(e, 3)
        out.append(n)
    return str(plan.get("summary", "")), out


def describe_op(o: dict) -> str:
    """Short human readable line for the review list."""
    t = o["type"]
    span = f"  [{o['start']:.1f}-{o['end']:.1f} s]" if "start" in o else ""
    if t in ("text", "bubble"):
        return f"{t}: \"{o['text'][:40]}\"{span}"
    if t == "box":
        return f"{o.get('shape', 'rect')}{span}"
    if t == "speed":
        return f"speed {o['speed']:g}x{span}"
    if t == "trim":
        return f"trim{span}"
    return f"{t}{span}"
