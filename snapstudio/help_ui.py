"""Built-in help window (F1)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QTextBrowser, QVBoxLayout

from . import help_content
from .i18n import language, tr

_dlg = None


class HelpDialog(QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.setWindowTitle(tr("Help"))
        self.resize(900, 640)
        self.setAttribute(Qt.WA_DeleteOnClose)
        lay = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search the help..."))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.fill)
        lay.addWidget(self.search)
        row = QHBoxLayout()
        self.list = QListWidget()
        self.list.setMaximumWidth(260)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        row.addWidget(self.list)
        row.addWidget(self.view, 1)
        lay.addLayout(row, 1)
        self.list.currentItemChanged.connect(self._show)
        self.topics = help_content.topics(language())
        self.fill()

    def fill(self, q=""):
        q = (q or "").strip().lower()
        self.list.clear()
        for tid, title, html in self.topics:
            if q and q not in title.lower() and q not in html.lower():
                continue
            it = QListWidgetItem(title)
            it.setData(Qt.UserRole, tid)
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.view.setHtml("<p>" + tr("Nothing found.") + "</p>")

    def _show(self, cur, _prev=None):
        if cur is None:
            return
        tid = cur.data(Qt.UserRole)
        html = next(h for t, _, h in self.topics if t == tid)
        q = self.search.text().strip()
        self.view.setHtml(html)
        if q:
            self.view.find(q)

    def goto(self, topic):
        self.search.clear()
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == topic:
                self.list.setCurrentRow(i)
                return


def show_help(main, topic="start"):
    global _dlg
    if _dlg is not None:
        try:
            if _dlg.topics is not help_content.topics(language()) and _dlg.topics != help_content.topics(language()):
                _dlg.close()
                _dlg = None
        except RuntimeError:
            _dlg = None
    if _dlg is None:
        _dlg = HelpDialog(main)
        _dlg.destroyed.connect(lambda: globals().__setitem__("_dlg", None))
    _dlg.show()
    _dlg.raise_()
    _dlg.activateWindow()
    _dlg.goto(topic)
