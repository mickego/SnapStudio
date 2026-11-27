from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication


def apply_theme(app: QApplication, name: str):
    app.setStyle("Fusion")
    if name != "dark":
        app.setPalette(app.style().standardPalette())
        app.setStyleSheet("")
        return
    p = QPalette()
    c = QColor
    p.setColor(QPalette.Window, c("#2b2b2b")); p.setColor(QPalette.WindowText, c("#e6e6e6"))
    p.setColor(QPalette.Base, c("#1f1f1f")); p.setColor(QPalette.AlternateBase, c("#2b2b2b"))
    p.setColor(QPalette.ToolTipBase, c("#3a3a3a")); p.setColor(QPalette.ToolTipText, c("#ffffff"))
    p.setColor(QPalette.Text, c("#e6e6e6")); p.setColor(QPalette.Button, c("#3a3a3a"))
    p.setColor(QPalette.ButtonText, c("#e6e6e6")); p.setColor(QPalette.BrightText, c("#ff5252"))
    p.setColor(QPalette.Highlight, c("#1e88e5")); p.setColor(QPalette.HighlightedText, c("#ffffff"))
    p.setColor(QPalette.Link, c("#64b5f6"))
    p.setColor(QPalette.Disabled, QPalette.Text, c("#777777"))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, c("#777777"))
    app.setPalette(p)
    app.setStyleSheet("QToolTip{color:#fff;background:#3a3a3a;border:1px solid #555;}"
                      "QToolBar{spacing:3px;padding:2px;border:0;}"
                      "QToolButton:checked{background:#1e88e5;border-radius:4px;}"
                      "QTabBar::tab{padding:6px 12px;}")
