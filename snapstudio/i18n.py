"""Language support.

* Source strings in the code are English.  `tr("text")` translates one string.
* Translation files live in snapstudio/lang/<code>.json:  {"_name": "Svenska", "English text": "Svensk text", ...}.
  Keys may contain {placeholders}; they then also match dynamic messages ("Saved {path}").
* `retranslate(widget)` walks a widget tree (labels, buttons, menus, actions, tooltips, tab titles ...) and
  translates it, remembering the English original so the language can be switched at any time.
* A global event filter translates every window when it is shown, so dialogs need no special handling.
To add a language: copy lang/sv.json to lang/<code>.json and translate the values.
"""
import json
import locale
import os
import re

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QDockWidget, QDoubleSpinBox, QGroupBox, QLabel,
                               QLineEdit, QMessageBox, QPlainTextEdit, QProgressDialog, QSpinBox, QStatusBar,
                               QSystemTrayIcon, QTabWidget, QTableWidget, QTextEdit, QWidget)
from PySide6.QtGui import QAction

LANG_DIR = os.path.join(os.path.dirname(__file__), "lang")
_cur = "en"
_exact: dict = {}
_rev: dict = {}
_patterns: list = []
_filter = None


# ------------------------------------------------------------------------------ loading
def _load_file(code: str) -> dict:
    try:
        with open(os.path.join(LANG_DIR, code + ".json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def system_language() -> str:
    try:
        loc = (locale.getdefaultlocale()[0] or "").lower()
    except Exception:
        loc = ""
    code = loc.split("_")[0]
    return code if code in {c for c, _ in available()} else "en"


def available() -> list:
    """[(code, native name)] - English plus every lang/<code>.json file."""
    out = [("en", "English")]
    try:
        for fn in sorted(os.listdir(LANG_DIR)):
            if fn.endswith(".json") and fn != "en.json":
                out.append((fn[:-5], _load_file(fn[:-5]).get("_name", fn[:-5])))
    except OSError:
        pass
    return out


def set_language(code: str):
    global _cur
    code = code or "en"
    data = dict(_load_file("en"))                 # long texts that exist in every language
    if code != "en":
        data.update(_load_file(code))
    _exact.clear(); _rev.clear(); _patterns.clear()
    for k, v in data.items():
        if k.startswith("_") or not isinstance(v, str):
            continue
        if "{" in k and re.search(r"\{\w+\}", k):
            names, rx = [], ""
            for p in re.split(r"(\{\w+\})", k):
                if re.fullmatch(r"\{\w+\}", p):
                    rx += f"(?P<g{len(names)}>.*?)"
                    names.append(p[1:-1])
                else:
                    rx += re.escape(p)
            _patterns.append((re.compile(rx, re.S), v, names))
        else:
            _exact[k] = v
            _rev.setdefault(v, k)
    _patterns.sort(key=lambda x: -len(re.sub(r"\{\w+\}", "", x[1] and x[0].pattern)))
    _cur = code


def language() -> str:
    return _cur


def init(cfg):
    set_language(cfg.get("language") or system_language())


# ------------------------------------------------------------------------------ translating strings
def tr_text(text: str) -> str:
    """Translate without formatting (exact match, then {placeholder} patterns)."""
    if not text or _cur == "en" and not _exact:
        return text
    v = _exact.get(text)
    if v is not None:
        return v
    core = text.strip()
    if core != text and core in _exact:             # same text with leading / trailing spaces
        i = text.index(core)
        return text[:i] + _exact[core] + text[i + len(core):]
    for rx, target, names in _patterns:
        m = rx.fullmatch(text)
        if m:
            used, out = {}, []
            for part in re.split(r"(\{\w+\})", target):
                if re.fullmatch(r"\{\w+\}", part):
                    nm = part[1:-1]
                    idx = [i for i, n in enumerate(names) if n == nm]
                    k = used.get(nm, 0)
                    used[nm] = k + 1
                    out.append(m.group(f"g{idx[min(k, len(idx) - 1)]}") if idx else part)
                else:
                    out.append(part)
            return "".join(out)
    return text


def tr(text: str, **kw) -> str:
    s = tr_text(text)
    if kw:
        try:
            return s.format(**kw)
        except Exception:
            return text.format(**kw) if "{" in text else text
    return s


def source_of(text: str) -> str:
    """English original of an already translated string (so the language can be switched back)."""
    return _rev.get(text, text)


# ------------------------------------------------------------------------------ translating widgets
def _tx(obj, key: str, cur: str, setter):
    if not cur:
        return
    st, last = obj.property("_s_" + key), obj.property("_l_" + key)
    src = st if (st is not None and cur == last) else source_of(cur)
    new = tr_text(src)
    obj.setProperty("_s_" + key, src)
    if new != cur:
        setter(new)
    obj.setProperty("_l_" + key, new)


def _widget(w: QWidget):
    tip = w.toolTip()
    if tip:
        _tx(w, "tip", tip, w.setToolTip)
    if isinstance(w, QAbstractButton):
        _tx(w, "text", w.text(), w.setText)
    elif isinstance(w, QLabel):
        if w.text() and not w.pixmap():
            _tx(w, "text", w.text(), w.setText)
    elif isinstance(w, QGroupBox):
        _tx(w, "title", w.title(), w.setTitle)
    elif isinstance(w, (QLineEdit, QPlainTextEdit, QTextEdit)):
        _tx(w, "ph", w.placeholderText(), w.setPlaceholderText)
    elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
        if w.prefix():
            _tx(w, "pre", w.prefix(), w.setPrefix)
        if w.suffix():
            _tx(w, "suf", w.suffix(), w.setSuffix)
    elif isinstance(w, QTabWidget):
        for i in range(w.count()):
            bar = w.tabBar()
            t = w.tabText(i)
            _tx(bar, f"tab{i}", t, lambda v, i=i, w=w: w.setTabText(i, v))
    elif isinstance(w, QTableWidget):
        for i in range(w.columnCount()):
            it = w.horizontalHeaderItem(i)
            if it is not None:
                _tx(w, f"col{i}", it.text(), it.setText)
    elif isinstance(w, QProgressDialog):
        _tx(w, "plabel", w.labelText(), w.setLabelText)
    elif isinstance(w, QComboBox) and w.property("i18n_items"):
        for i in range(w.count()):
            _tx(w, f"it{i}", w.itemText(i), lambda v, i=i, w=w: w.setItemText(i, v))
    if w.isWindow() or isinstance(w, QDockWidget):
        t = w.windowTitle()
        if t:
            _tx(w, "wt", t, w.setWindowTitle)


def _action(a: QAction):
    auto_tip = a.toolTip() == a.text().replace("&", "")
    _tx(a, "text", a.text(), a.setText)
    if not auto_tip and a.toolTip():
        _tx(a, "tip", a.toolTip(), a.setToolTip)


def retranslate(root: QWidget):
    if root is None:
        return
    for w in [root] + root.findChildren(QWidget):
        try:
            _widget(w)
        except RuntimeError:
            pass
    for a in root.findChildren(QAction):
        try:
            _action(a)
        except RuntimeError:
            pass


def retranslate_all():
    app = QApplication.instance()
    for w in app.topLevelWidgets():
        retranslate(w)


class _ShowFilter(QObject):
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Show and isinstance(obj, QWidget) and obj.isWindow():
            retranslate(obj)
        return False


# ------------------------------------------------------------------------------ static dialogs / messages
def _wrap_static(cls, name, idxs):
    orig = getattr(cls, name)

    def wrapper(*args, **kw):
        a = list(args)
        for i in idxs:
            if len(a) > i and isinstance(a[i], str):
                a[i] = tr_text(a[i])
        return orig(*a, **kw)
    try:
        setattr(cls, name, staticmethod(wrapper))
    except Exception:
        pass


def install(app: QApplication):
    """Call once after creating the QApplication."""
    global _filter
    if _filter is None:
        _filter = _ShowFilter()
        app.installEventFilter(_filter)
        for n in ("question", "warning", "information", "critical"):
            _wrap_static(QMessageBox, n, (1, 2))
        _wrap_static(QMessageBox, "about", (1, 2))
        from PySide6.QtWidgets import QFileDialog, QInputDialog
        for n in ("getOpenFileName", "getOpenFileNames", "getSaveFileName", "getExistingDirectory"):
            _wrap_static(QFileDialog, n, (1,))
        for n in ("getText", "getMultiLineText", "getInt", "getDouble", "getItem"):
            _wrap_static(QInputDialog, n, (1, 2))
        orig = QStatusBar.showMessage
        QStatusBar.showMessage = lambda self, text, *a, **k: orig(self, tr_text(text), *a, **k)
        orig_tray = QSystemTrayIcon.showMessage
        QSystemTrayIcon.showMessage = lambda self, title, msg, *a, **k: orig_tray(self, tr_text(title), tr_text(msg), *a, **k)
