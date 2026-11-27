# SnapStudio

Screenshot tool for Windows (Greenshot / HyperSnap style): capture, annotate, OCR, record, share.

## Run
```
pip install -r requirements.txt
python SnapStudio.py
```
Build one exe: `build.bat`, or push to GitHub (Actions builds `SnapStudio.exe`; tag `v1.0.0` makes a release).
The app lives in the tray; hotkeys work while the window is closed. All hotkeys are configurable (Settings > Hotkeys).

## Capture hotkeys (defaults)
| Hotkey | What |
|---|---|
| Print | Region (magnifier, size label) |
| Ctrl+Shift+Q | **Quick region** - no editor: clipboard + file + thumbnail popup |
| Ctrl+Shift+R | **Repeat last region** - exact same area and size, opens editor |
| Ctrl+Alt+R | **Quick repeat** - same area and size straight to clipboard + file |
| Ctrl+Print / Alt+Print / Shift+Print | Full screen / active window / pick window (Ctrl = control) |
| Ctrl+Alt+Print | Freehand region |
| Ctrl+Alt+S | Scrolling capture |
| Ctrl+Shift+Print | Region -> text (OCR) to clipboard |
| Ctrl+Shift+F9 | Start / stop screen recording (GIF or MP4) |
| Ctrl+Shift+F8 | Start / stop automatic series |
| (set your own) | Fixed-size area, and one hotkey **per saved region** |

If Print Screen is taken by Windows: Settings > Accessibility > Keyboard > turn off *Use the Print screen button to open screen capture*.

## Sidebar (captures)
Every capture is kept in the right-hand sidebar (View > Captures sidebar): thumbnails, search (also searches the **text inside the images**),
double-click to open, multi-select to **merge** into one image, save all, copy, OCR or drag files out to Explorer/e-mail.

## Saved & fixed regions
Capture > Manage saved regions: name + exact X/Y/width/height + own hotkey (quick mode optional). Pick the area on screen or type numbers.
Fixed-size area: set W x H in Settings > History, click to place it.

## Automatic series
Take a picture every N seconds, or only when the picture changes (sensitivity setting), optional max count. Saved to `Save folder\Series`.

## Recording
Pick a region, record to animated GIF or MP4 (needs `imageio-ffmpeg`, installed by requirements). Stop with the hotkey, the red bar or the tray menu.

## Editor
Pen, marker, line, arrow, rectangle, ellipse, text, numbered steps, highlight, blur/pixelate, redact, crop, color picker, OCR area
(keys V P M L A R E T N H B X C I O). Everything stays editable, unlimited undo. **Styles** menu: save/recall looks (color, width, shadow ...).
Image menu: crop, auto-crop, resize, canvas, rotate/flip, adjust colors, filters, border, shadow, round corners, **Auto-mask sensitive text**,
**Translate text in image**, **Apply effects / watermark**.

## Auto-mask
OCR finds personnummer (Luhn-checked), e-mail, IP, phone, card (Luhn), IBAN, URLs and your own words/regex, and puts editable blur / pixelate / black boxes over them.
Can run automatically on every capture (Settings > Mask).

## Effects
Settings > Effects: automatic watermark (text or logo), border, rounded corners, drop shadow on every capture.

## OCR
* **Windows OCR** (built in, offline): add the Swedish OCR language pack - Settings > Time & language > Language & region > add *Svenska* (keep OCR ticked),
  or admin PowerShell: `Add-WindowsCapability -Online -Name Language.OCR~~~sv-SE~0.0.1.0`
* **Tesseract** (optional): https://github.com/UB-Mannheim/tesseract/wiki
OCR window: copy, join lines, **Copy as table (paste into Excel)**, **Save CSV**, **Translate**.

## Translate
MyMemory (free, online, limited per day) or your own LibreTranslate server. Text is sent to that service.

## Share
File > Share: copy the file to the clipboard (paste into mail/chat), upload to your own HTTP endpoint and copy the link,
Home Assistant notification (URL + long-lived token + notify service), e-mail. Configure under Settings > Share.

## Save formats
PNG, JPEG (quality slider + size estimate), WebP, BMP, GIF, TIFF, PDF, ICO.

Settings and history are stored in `%APPDATA%\SnapStudio`.
