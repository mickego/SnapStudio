"""Settings tab for Gemini: API key, models, how-to-get-a-key guide."""
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget)

from . import gemini as gm
from .i18n import tr
from .jobs import Job


class AiSettingsTab(QWidget):
    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self._job = None
        lay = QVBoxLayout(self)

        # ---- how to get a key
        guide = QGroupBox(tr("How to get a Gemini API key (free to start)"))
        gl = QVBoxLayout(guide)
        lab = QLabel(tr("GEMINI_GUIDE_HTML"))
        lab.setTextFormat(Qt.RichText)
        lab.setWordWrap(True)
        lab.setOpenExternalLinks(True)
        gl.addWidget(lab)
        row = QHBoxLayout()
        b_key = QPushButton(tr("Open Google AI Studio - get my key"))
        b_key.setDefault(False)
        b_key.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(gm.KEY_URL)))
        link = QLabel(f'<a href="{gm.KEY_URL}">{gm.KEY_URL}</a>')
        link.setOpenExternalLinks(True)
        link.setTextInteractionFlags(Qt.TextBrowserInteraction)
        row.addWidget(b_key)
        row.addWidget(link, 1)
        gl.addLayout(row)
        lay.addWidget(guide)

        # ---- key + models
        f = QFormLayout()
        self.key = QLineEdit(gm.get_key(cfg))
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText(tr("Paste your API key here (starts with AIza...)"))
        show = QCheckBox(tr("Show"))
        show.toggled.connect(lambda v: self.key.setEchoMode(QLineEdit.Normal if v else QLineEdit.Password))
        kr = QHBoxLayout()
        kr.addWidget(self.key, 1)
        kr.addWidget(show)
        f.addRow(tr("API key:"), kr)

        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.addItems(gm.SUGGESTED_TEXT)
        self.model.setCurrentText(cfg.get("gemini.model") or gm.DEFAULT_TEXT_MODEL)
        self.model.setToolTip(tr("Used for questions, analysis and edit plans. Flash models are fast and cheap; Pro models are smarter."))
        self.imodel = QComboBox()
        self.imodel.setEditable(True)
        self.imodel.addItems(gm.SUGGESTED_IMAGE)
        self.imodel.setCurrentText(cfg.get("gemini.image_model") or gm.DEFAULT_IMAGE_MODEL)
        self.imodel.setToolTip(tr("Used for creating and editing images."))
        f.addRow(tr("Model (questions, video, plans):"), self.model)
        f.addRow(tr("Model (create / edit images):"), self.imodel)
        lay.addLayout(f)

        row = QHBoxLayout()
        self.b_refresh = QPushButton(tr("Refresh models from Google"))
        self.b_refresh.clicked.connect(self.refresh)
        self.b_test = QPushButton(tr("Test the key"))
        self.b_test.clicked.connect(self.test)
        row.addWidget(self.b_refresh)
        row.addWidget(self.b_test)
        row.addStretch(1)
        lay.addLayout(row)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        priv = QLabel(tr("GEMINI_PRIVACY"))
        priv.setWordWrap(True)
        priv.setObjectName("welcomeHint")
        lay.addWidget(priv)
        adv = QHBoxLayout()
        self.base = QLineEdit(cfg.get("gemini.base_url", ""))
        self.base.setPlaceholderText(gm.BASE_URL)
        adv.addWidget(QLabel(tr("Advanced - API address (leave empty):")))
        adv.addWidget(self.base, 1)
        lay.addLayout(adv)
        lay.addStretch(1)

    # ---- actions
    def _client(self):
        k = self.key.text().strip()
        if not k:
            self._say(tr("Paste your API key first."), True)
            return None
        return gm.GeminiClient(k, self.base.text().strip())

    def _say(self, text, err=False):
        self.status.setText(text)
        self.status.setStyleSheet("color:#ff6b6b;" if err else "color:#3ecf8e;")

    def _run(self, fn, done):
        if self._job is not None and self._job.isRunning():
            return
        self._say(tr("Contacting Google..."))
        for b in (self.b_refresh, self.b_test):
            b.setEnabled(False)

        def fin():
            for b in (self.b_refresh, self.b_test):
                b.setEnabled(True)

        self._job = Job(fn, parent=self)
        self._job.done.connect(lambda r: (fin(), done(r)))
        self._job.error.connect(lambda e: (fin(), self._say(self._err(e), True)))
        self._job.start()

    @staticmethod
    def _err(e):
        from .ai_ui import friendly_error
        return friendly_error(e)

    def test(self):
        c = self._client()
        if c:
            self._run(c.check, lambda n: self._say(tr("The key works. {n} models available.", n=n)))

    def refresh(self):
        c = self._client()
        if not c:
            return

        def done(models):
            text, image = gm.GeminiClient.split_models(models)
            for combo, names in ((self.model, text), (self.imodel, image)):
                cur = combo.currentText()
                combo.clear()
                combo.addItems(names)
                combo.setCurrentText(cur if cur in names or not names else cur)
            self._say(tr("Found {t} text models and {i} image models.", t=len(text), i=len(image)))

        self._run(c.list_models, done)

    def apply(self):
        gm.set_key(self.cfg, self.key.text())
        self.cfg.set("gemini.model", self.model.currentText().strip() or gm.DEFAULT_TEXT_MODEL)
        self.cfg.set("gemini.image_model", self.imodel.currentText().strip() or gm.DEFAULT_IMAGE_MODEL)
        self.cfg.set("gemini.base_url", self.base.text().strip())
