"""Generates assets/icon.ico from the built-in vector icon."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QGuiApplication, QPainter, QPixmap
from PySide6.QtCore import Qt

from snapstudio import icons

app = QGuiApplication(sys.argv)
pm = QPixmap(256, 256)
pm.fill(Qt.transparent)
p = QPainter(pm)
p.setRenderHint(QPainter.Antialiasing)
p.scale(8, 8)
icons._draw("app", p, "#ffffff")
p.end()
os.makedirs("assets", exist_ok=True)
pm.save("assets/icon.png")
from PIL import Image
Image.open("assets/icon.png").save("assets/icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("icon written")
