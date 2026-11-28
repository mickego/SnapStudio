"""Modern theme: design tokens -> QPalette + one generated style sheet.

Themes: dark, light, auto (follows Windows). Accent colour is configurable.
"""
import os
import sys
import tempfile

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication, QWidget

ACCENTS = {
    "Blue": "#6c8cff",
    "Violet": "#a07bff",
    "Teal": "#22c1c3",
    "Green": "#3ecf8e",
    "Orange": "#ff9f43",
    "Pink": "#ff6b9d",
    "Red": "#ff5f5f",
}

DARK = dict(
    bg="#14161b", surface="#1b1e25", surface2="#242834", surface3="#2d3240", border="#2f3442",
    text="#e8eaf0", muted="#8d94a8", canvas="#101216", on_accent="#0d1020", danger="#ff5f6d",
)
LIGHT = dict(
    bg="#f3f4f8", surface="#ffffff", surface2="#eceef4", surface3="#e1e4ec", border="#d9dce6",
    text="#1b2030", muted="#6a7288", canvas="#e6e8ef", on_accent="#ffffff", danger="#e5384a",
)

_current = {}


def current() -> dict:
    """Tokens of the active theme (for widgets that style themselves)."""
    return _current or dict(DARK, accent=ACCENTS["Blue"], dark=True)


def is_dark(name: str) -> bool:
    if name == "auto":
        try:
            return QApplication.styleHints().colorScheme() != Qt.ColorScheme.Light
        except Exception:
            return True
    return name != "light"


def _rgba(c: str, a: float) -> str:
    q = QColor(c)
    return f"rgba({q.red()},{q.green()},{q.blue()},{a})"


def _mix(a: str, b: str, t: float) -> str:
    x, y = QColor(a), QColor(b)
    return QColor(int(x.red() + (y.red() - x.red()) * t), int(x.green() + (y.green() - x.green()) * t),
                  int(x.blue() + (y.blue() - x.blue()) * t)).name()


def _asset_dir() -> str:
    d = os.path.join(tempfile.gettempdir(), "snapstudio_theme")
    os.makedirs(d, exist_ok=True)
    return d


def _glyph(name: str, color: str, kind: str) -> str:
    """Small PNG glyphs used by the style sheet (arrows, check mark)."""
    path = os.path.join(_asset_dir(), f"{name}_{color.lstrip('#')}.png")
    if os.path.exists(path):
        return path.replace("\\", "/")
    s = 36
    pm = QPixmap(s, s)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(color), 4.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if kind == "down":
        p.drawPolyline(QPolygonF([QPointF(9, 14), QPointF(18, 23), QPointF(27, 14)]))
    elif kind == "up":
        p.drawPolyline(QPolygonF([QPointF(9, 23), QPointF(18, 14), QPointF(27, 23)]))
    elif kind == "check":
        p.setPen(QPen(QColor(color), 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(8, 19), QPointF(15, 26), QPointF(28, 10)]))
    elif kind == "dot":
        p.setPen(Qt.NoPen); p.setBrush(QColor(color)); p.drawEllipse(QRectF(10, 10, 16, 16))
    p.end()
    pm.save(path, "PNG")
    return path.replace("\\", "/")


def _palette(t: dict) -> QPalette:
    p = QPalette()
    c = QColor
    p.setColor(QPalette.Window, c(t["bg"])); p.setColor(QPalette.WindowText, c(t["text"]))
    p.setColor(QPalette.Base, c(t["surface"])); p.setColor(QPalette.AlternateBase, c(t["surface2"]))
    p.setColor(QPalette.ToolTipBase, c(t["surface3"])); p.setColor(QPalette.ToolTipText, c(t["text"]))
    p.setColor(QPalette.Text, c(t["text"])); p.setColor(QPalette.Button, c(t["surface2"]))
    p.setColor(QPalette.ButtonText, c(t["text"])); p.setColor(QPalette.BrightText, c(t["danger"]))
    p.setColor(QPalette.Highlight, c(t["accent"])); p.setColor(QPalette.HighlightedText, c(t["on_accent"]))
    p.setColor(QPalette.Link, c(t["accent"])); p.setColor(QPalette.PlaceholderText, c(t["muted"]))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        p.setColor(QPalette.Disabled, role, c(t["muted"]))
    return p


def build_qss(t: dict) -> str:
    a = t["accent"]
    a_soft = _rgba(a, 0.18)
    a_hover = _rgba(a, 0.28)
    a_hi = _mix(a, "#ffffff", 0.18)
    a_lo = _mix(a, "#000000", 0.18)
    down = _glyph("down", t["muted"], "down")
    up = _glyph("up", t["muted"], "up")
    chk = _glyph("check", t["on_accent"], "check")
    dot = _glyph("dot", t["on_accent"], "dot")
    return f"""
* {{ outline: 0; }}
QWidget {{ color:{t['text']}; selection-background-color:{a}; selection-color:{t['on_accent']}; }}
QMainWindow, QDialog, QMessageBox {{ background:{t['bg']}; }}
QMainWindow::separator {{ background:{t['bg']}; width:6px; height:6px; }}
QMainWindow::separator:hover {{ background:{a_soft}; }}
QLabel {{ background:transparent; }}
QToolTip {{ color:{t['text']}; background:{t['surface3']}; border:1px solid {t['border']};
            border-radius:6px; padding:5px 8px; }}

/* ---------- toolbars ---------- */
QToolBar {{ background:{t['surface']}; border:0; spacing:4px; padding:6px 8px; }}
QToolBar[orientation="2"] {{ border-right:1px solid {t['border']}; padding:8px 6px; }}
QToolBar::separator {{ background:{t['border']}; width:1px; height:1px; margin:6px 6px; }}
QToolBar QLabel {{ color:{t['muted']}; padding:0 2px; }}
QToolButton {{ background:transparent; border:1px solid transparent; border-radius:9px; padding:5px 8px; }}
QToolButton:hover {{ background:{t['surface3']}; }}
QToolButton:pressed {{ background:{a_soft}; }}
QToolButton:checked {{ background:{a_soft}; border:1px solid {_rgba(a, 0.55)}; }}
QToolButton:checked:hover {{ background:{a_hover}; }}
QToolButton:disabled {{ color:{t['muted']}; }}
QToolButton::menu-indicator {{ image:none; width:0; }}

/* ---------- buttons ---------- */
QPushButton {{ background:{t['surface2']}; border:1px solid {t['border']}; border-radius:9px;
               padding:6px 14px; min-height:20px; }}
QPushButton:hover {{ background:{t['surface3']}; border-color:{_rgba(a, 0.6)}; }}
QPushButton:pressed {{ background:{a_soft}; }}
QPushButton:disabled {{ color:{t['muted']}; background:{t['surface']}; }}
QPushButton:default {{ background:{a}; color:{t['on_accent']}; border:1px solid {a}; font-weight:600; }}
QPushButton:default:hover {{ background:{a_hi}; border-color:{a_hi}; }}
QPushButton:default:pressed {{ background:{a_lo}; }}
QPushButton#card {{ background:{t['surface']}; border:1px solid {t['border']}; border-radius:14px;
                    padding:14px 18px; text-align:left; font-size:11pt; min-height:30px; }}
QPushButton#card:hover {{ background:{t['surface2']}; border:1px solid {a}; }}
QPushButton#card:pressed {{ background:{a_soft}; }}

/* ---------- inputs ---------- */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QKeySequenceEdit {{
    background:{t['surface']}; border:1px solid {t['border']}; border-radius:9px; padding:5px 9px;
    min-height:20px; }}
QPlainTextEdit, QTextEdit {{ padding:8px; }}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color:{_rgba(a, 0.5)}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QComboBox:focus, QKeySequenceEdit:focus {{ border:1px solid {a}; }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color:{t['muted']}; background:{t['bg']}; }}
QComboBox {{ padding-right:26px; }}
QComboBox::drop-down {{ border:0; width:26px; subcontrol-origin:padding; subcontrol-position:center right; }}
QComboBox::down-arrow {{ image:url({down}); width:12px; height:12px; }}
QComboBox QAbstractItemView {{ background:{t['surface']}; border:1px solid {t['border']}; border-radius:8px;
    padding:4px; outline:0; selection-background-color:{a_soft}; selection-color:{t['text']}; }}
QSpinBox, QDoubleSpinBox {{ padding-right:22px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin:border; subcontrol-position:top right;
    width:20px; border:0; background:transparent; margin:2px 3px 0 0; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin:border; subcontrol-position:bottom right;
    width:20px; border:0; background:transparent; margin:0 3px 2px 0; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image:url({up}); width:10px; height:10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image:url({down}); width:10px; height:10px; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover,
QDoubleSpinBox::down-button:hover {{ background:{t['surface3']}; border-radius:5px; }}

/* ---------- check / radio ---------- */
QCheckBox, QRadioButton {{ spacing:8px; background:transparent; }}
QCheckBox::indicator {{ width:18px; height:18px; border-radius:6px; border:1px solid {t['border']};
    background:{t['surface']}; }}
QCheckBox::indicator:hover {{ border-color:{a}; }}
QCheckBox::indicator:checked {{ background:{a}; border:1px solid {a}; image:url({chk}); }}
QRadioButton::indicator {{ width:18px; height:18px; border-radius:10px; border:1px solid {t['border']};
    background:{t['surface']}; }}
QRadioButton::indicator:hover {{ border-color:{a}; }}
QRadioButton::indicator:checked {{ background:{a}; border:1px solid {a}; image:url({dot}); }}

/* ---------- tabs ---------- */
QTabWidget::pane {{ border:0; background:{t['canvas']}; }}
QTabBar {{ background:{t['bg']}; qproperty-drawBase:0; }}
QTabBar::tab {{ background:transparent; color:{t['muted']}; padding:8px 16px; margin:4px 2px 0 2px;
    border:0; border-top-left-radius:9px; border-top-right-radius:9px; }}
QTabBar::tab:hover {{ color:{t['text']}; background:{t['surface']}; }}
QTabBar::tab:selected {{ color:{t['text']}; background:{t['surface']}; border-bottom:2px solid {a}; }}
QTabBar::close-button {{ subcontrol-position:right; border-radius:5px; margin:2px; }}
QTabBar::close-button:hover {{ background:{t['surface3']}; }}
QTabBar QToolButton {{ background:{t['surface']}; border-radius:7px; }}

/* ---------- docks ---------- */
QDockWidget {{ titlebar-close-icon:none; font-weight:600; }}
QDockWidget::title {{ background:{t['surface']}; padding:10px 12px; border-bottom:1px solid {t['border']}; text-align:left; }}
QDockWidget > QWidget {{ background:{t['surface']}; }}

/* ---------- lists / tables ---------- */
QListView, QListWidget, QTreeView, QTableView, QTableWidget {{ background:{t['surface']};
    border:1px solid {t['border']}; border-radius:10px; padding:4px; alternate-background-color:{t['surface2']}; }}
QDockWidget QListWidget {{ border:0; background:transparent; }}
QListWidget::item, QListView::item {{ border-radius:8px; padding:4px; }}
QListWidget::item:hover, QListView::item:hover {{ background:{t['surface2']}; }}
QListWidget::item:selected, QListView::item:selected {{ background:{a_soft}; color:{t['text']};
    border:1px solid {_rgba(a, 0.6)}; }}
QHeaderView::section {{ background:{t['surface2']}; color:{t['muted']}; border:0; padding:6px 8px; font-weight:600; }}
QTableView {{ gridline-color:{t['border']}; }}
QTableView::item:selected {{ background:{a_soft}; color:{t['text']}; }}

/* ---------- menus ---------- */
QMenuBar {{ background:{t['surface']}; padding:3px 6px; border-bottom:1px solid {t['border']}; }}
QMenuBar::item {{ background:transparent; padding:5px 11px; border-radius:7px; }}
QMenuBar::item:selected {{ background:{t['surface3']}; }}
QMenu {{ background:{t['surface']}; border:1px solid {t['border']}; padding:6px; }}
QMenu::item {{ padding:7px 28px 7px 12px; border-radius:7px; margin:1px 0; }}
QMenu::item:selected {{ background:{a_soft}; }}
QMenu::item:disabled {{ color:{t['muted']}; }}
QMenu::separator {{ height:1px; background:{t['border']}; margin:5px 8px; }}
QMenu::icon {{ padding-left:6px; }}

/* ---------- scrollbars ---------- */
QScrollBar:vertical {{ background:transparent; width:12px; margin:2px; }}
QScrollBar:horizontal {{ background:transparent; height:12px; margin:2px; }}
QScrollBar::handle {{ background:{t['surface3']}; border-radius:4px; min-height:30px; min-width:30px; }}
QScrollBar::handle:hover {{ background:{_rgba(a, 0.6)}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width:0; height:0; background:none; border:0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; }}
QAbstractScrollArea::corner {{ background:transparent; }}

/* ---------- misc ---------- */
QGraphicsView {{ border:0; background:{t['canvas']}; }}
QStatusBar {{ background:{t['surface']}; color:{t['muted']}; border-top:1px solid {t['border']}; padding:2px 6px; }}
QStatusBar::item {{ border:0; }}
QGroupBox {{ background:transparent; border:1px solid {t['border']}; border-radius:12px; margin-top:14px;
    padding:14px 10px 10px 10px; }}
QGroupBox::title {{ subcontrol-origin:margin; left:12px; padding:0 6px; color:{t['muted']}; font-weight:600; }}
QSlider::groove:horizontal {{ height:5px; background:{t['surface3']}; border-radius:2px; }}
QSlider::sub-page:horizontal {{ background:{a}; border-radius:2px; }}
QSlider::handle:horizontal {{ background:{a}; width:16px; height:16px; margin:-6px 0; border-radius:8px; }}
QSlider::handle:horizontal:hover {{ background:{a_hi}; }}
QProgressBar {{ background:{t['surface3']}; border:0; border-radius:6px; text-align:center; min-height:12px; }}
QProgressBar::chunk {{ background:{a}; border-radius:6px; }}
QSplitter::handle {{ background:{t['bg']}; }}
QDialogButtonBox QPushButton {{ min-width:84px; }}
QLabel#welcomeTitle {{ font-size:30pt; font-weight:700; color:{t['text']}; }}
QLabel#welcomeSub {{ font-size:12pt; color:{t['muted']}; }}
QLabel#welcomeHint {{ color:{t['muted']}; }}
QFrame#hairline {{ background:{t['border']}; max-height:1px; }}
"""


class _TitleBarFilter(QObject):
    """Makes every top-level window use a dark/light Windows title bar like the theme."""

    def __init__(self, dark: bool):
        super().__init__()
        self.dark = dark

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Show and isinstance(obj, QWidget) and obj.isWindow():
            style_titlebar(obj, self.dark)
        return False


def style_titlebar(w: QWidget, dark: bool):
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = int(w.winId())
        val = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new / old id)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), 4)
    except Exception:
        pass


_filter = None


def apply_theme(app: QApplication, name: str, accent: str | None = None):
    """name: dark | light | auto. accent: colour name from ACCENTS or a #hex value."""
    global _filter
    dark = is_dark(name)
    acc = ACCENTS.get(accent or "Blue") or (accent if accent and accent.startswith("#") else ACCENTS["Blue"])
    t = dict(DARK if dark else LIGHT, accent=acc, dark=dark)
    _current.clear(); _current.update(t)
    app.setStyle("Fusion")
    if sys.platform == "win32" and "Segoe UI" in QFontDatabase.families():
        f = QFont("Segoe UI", 10)
        f.setStyleStrategy(QFont.PreferAntialias)
        app.setFont(f)
    app.setPalette(_palette(t))
    app.setStyleSheet(build_qss(t))
    if _filter is not None:
        app.removeEventFilter(_filter)
    _filter = _TitleBarFilter(dark)
    app.installEventFilter(_filter)
    for w in app.topLevelWidgets():
        if w.isVisible():
            style_titlebar(w, dark)
