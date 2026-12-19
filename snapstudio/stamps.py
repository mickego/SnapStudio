"""Stamps / emoji / symbols that can be placed on a picture (placed as scalable text objects)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QGridLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from .i18n import tr

GROUPS = [
    ("Marks", "✔ ✘ ✚ ✖ ➜ ➤ ⬆ ⬇ ⬅ ➡ ↗ ↘ ★ ☆ ♥ ● ○ ■ □ ▲ ▼ ⚑ ⚠ ⓘ ✎ ☎ ✉ ⚙ ⌛".split()),
    ("Emoji", "👍 👎 👉 👈 👆 👇 ✅ ❌ ❗ ❓ ⚠️ 💡 🔥 ⭐ 🎯 🔒 🔑 🔍 📌 📎 📷 🖱️ ⌨️ 😀 😎 😮 😕 🙏 👀".split()),
    ("Numbers", "① ② ③ ④ ⑤ ⑥ ⑦ ⑧ ⑨ ⑩ ❶ ❷ ❸ ❹ ❺ ❻ ❼ ❽ ❾ ❿".split()),
]


class StampDialog(QDialog):
    """self.chosen holds the symbol after accept()."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.chosen = ""
        self.setWindowTitle(tr("Stamps and symbols"))
        self.resize(520, 440)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(tr("Click a symbol to place it on the picture. You can then move, scale and rotate it.")))
        sa = QScrollArea(); sa.setWidgetResizable(True)
        inner = QWidget(); g = QGridLayout(inner)
        r = 0
        for title, syms in GROUPS:
            lab = QLabel("<b>" + tr(title) + "</b>"); g.addWidget(lab, r, 0, 1, 8); r += 1
            for i, s in enumerate(syms):
                b = QPushButton(s); b.setFixedSize(52, 46)
                b.setStyleSheet("font-size:24px;padding:0")
                b.clicked.connect(lambda _=False, s=s: self._pick(s))
                g.addWidget(b, r + i // 8, i % 8)
            r += (len(syms) + 7) // 8
        g.setRowStretch(r, 1)
        sa.setWidget(inner); v.addWidget(sa, 1)

    def _pick(self, s):
        self.chosen = s
        self.accept()
