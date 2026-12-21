@echo off
REM Builds dist\SnapStudio.exe locally (needs Python 3.10+ on PATH)
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller
python make_icon.py
pyinstaller --noconfirm --clean --onefile --windowed --name SnapStudio --icon assets\icon.ico ^
  --collect-all winrt --collect-submodules winrt --collect-all imageio_ffmpeg --collect-all soundcard --hidden-import _cffi_backend --add-data "snapstudio\lang;snapstudio\lang" --add-data "snapstudio\models;snapstudio\models" --collect-binaries onnxruntime ^
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtQml --exclude-module PySide6.Qt3DCore ^
  SnapStudio.py
echo.
echo Done: dist\SnapStudio.exe
