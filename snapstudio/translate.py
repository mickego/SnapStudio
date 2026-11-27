"""Text translation through a free web service (MyMemory) or a LibreTranslate server."""
import html
import json
import urllib.parse
import urllib.request

from PySide6.QtCore import QThread, Signal

LANGS = [("sv", "Svenska"), ("en", "English"), ("de", "Deutsch"), ("fr", "Français"), ("es", "Español"),
         ("fi", "Suomi"), ("da", "Dansk"), ("no", "Norsk"), ("it", "Italiano"), ("nl", "Nederlands"),
         ("pl", "Polski"), ("pt", "Português"), ("ru", "Русский")]


class TranslateError(Exception):
    pass


def _http(url, data=None, headers=None, timeout=20):
    req = urllib.request.Request(url, data=data, headers=headers or {"User-Agent": "SnapStudio"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def translate_one(text: str, target: str, source="auto", provider="mymemory", url="", key="") -> str:
    text = text.strip()
    if not text:
        return ""
    if provider == "libre":
        body = json.dumps({"q": text, "source": source, "target": target, "api_key": key}).encode()
        d = _http(url.rstrip("/") + "/translate", body, {"Content-Type": "application/json"})
        if "translatedText" not in d:
            raise TranslateError(str(d.get("error", d)))
        return d["translatedText"]
    pair = ("Autodetect" if source == "auto" else source) + "|" + target
    q = urllib.parse.urlencode({"q": text[:480], "langpair": pair})
    d = _http("https://api.mymemory.translated.net/get?" + q)
    if str(d.get("responseStatus")) != "200":
        raise TranslateError(str(d.get("responseDetails") or d))
    return html.unescape(d["responseData"]["translatedText"])


def translate_many(texts, target, source="auto", provider="mymemory", url="", key=""):
    out = []
    for t in texts:
        out.append(translate_one(t, target, source, provider, url, key) if t.strip() else "")
    return out


class TranslateWorker(QThread):
    done = Signal(list)
    error = Signal(str)

    def __init__(self, texts, target, source, provider, url, key, parent=None):
        super().__init__(parent)
        self.a = (texts, target, source, provider, url, key)

    def run(self):
        try:
            self.done.emit(translate_many(*self.a))
        except Exception as e:  # noqa
            self.error.emit(f"Translation failed: {e}")
