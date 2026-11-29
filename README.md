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

## Resize, rotate, mirror objects

Every object (pen stroke, text, line, shape ...) gets a frame with handles when selected: corners resize (Alt = free), side handles stretch, the round handle rotates (Shift = 15 degree steps). **Edit > Object: rotate / mirror** has 90 degree turns, rotate by angle, mirror horizontally / vertically and reset. Stored with the object (undo, copy/paste, projects). Blur and spotlight boxes stay upright.

## Brushes

Pen and marker have a **brush** list in the property bar: Pen, Felt-tip, Pencil, Chalk, Crayon, Charcoal, Airbrush, Watercolour, Calligraphy, Neon glow, Dashed, Dotted, and for the marker flat / round / textured highlighter. Size 1-200 px. Textured brushes look the same when redrawn or exported, and strokes can be re-brushed or resized after drawing.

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
File > Share: copy the file to the clipboard (paste into mail/chat), upload to your own HTTP endpoint and copy the link, e-mail. Configure under Settings > Share.

## Save formats
PNG, JPEG (quality slider + size estimate), WebP, BMP, GIF, TIFF, PDF, ICO.

Settings and history are stored in `%APPDATA%\SnapStudio`.

## Theme

Modern rounded interface with dark, light or automatic (follows Windows) mode and a selectable accent colour (Blue, Violet, Teal, Green, Orange, Pink, Red). Change under Settings > General. The Windows title bar follows the theme.

## Video editing

Open an MP4 (or MOV, MKV, AVI, WebM, GIF) with **File > Open video to edit...** (Ctrl+Shift+O), the "Edit a video..." button on the start page, or by clicking a finished screen recording / opening it from the Captures sidebar.

* Draw on the video with the normal tools: text, rectangles, ellipses, arrows, lines, pen, **speech bubbles (U)**, highlight, numbered steps, blur/pixelate and black boxes.
* Every item gets its own bar on the **timeline**. Drag the bar to move it, drag its edges to change *from* and *to*, right-click for more. New items start at the playhead and last 3 seconds.
* Select an item to set **From / To, Fade in, Fade out and Opacity** exactly in the panel under the timeline (or use "From = now" / "To = now"). The item fades in and out inside its interval; opacity is the level when fully visible.
* Blur / pixelate boxes follow the live video, so you can hide something for just a few seconds.
* Playback with the play button (K), step frames with `,` and `.`, click or drag on the ruler to scrub.
* **Trim**: set start and end markers (`[` and `]`) - only that part is exported.
* **Export video...** (also Ctrl+S) writes a new MP4 (H.264), WebM or animated GIF; audio from the original is kept. The original file is never changed. "Save frame..." saves the current frame with the annotations as an image.
* Undo / redo (Ctrl+Z / Ctrl+Y) covers every annotation and timing change.

* **Speed per part of the film**: press **Speed...** next to the timeline and add ranges, e.g. 15-20 s at 0.333x (slow motion) and 35-50 s at 2x (fast forward); everything else plays at normal speed. The ranges are shown as coloured bands on the timeline (blue = slower, orange = faster) and the dialog shows the resulting film length. Annotations keep following the picture and the audio is retimed per range with the same pitch.
* **Zoom**: press **Zoom...**, add a zoom, set from/to time and click on the picture (or drag an area). Optionally tick *Move to a second area* so the camera glides from one place to another. Smooth ease in/out; green bands on the timeline; *Preview zoom* makes the editor follow the camera. Works for MP4, WebM and GIF together with speed and trim.
* **Auto-zoom**: SnapStudio recordings save clicks and pointer movements (`<video>.snapevents.json`, option in Settings > Recording). In the video editor press **Auto-zoom...** to zoom in at every click or follow the pointer, then fine-tune under **Zoom...**.

## Projects

**File > Save project...** (Ctrl+Shift+P) writes a `.snapproj` file with the picture (images) or a link to the video plus all objects, timing, trim, speed segments and zooms. **File > Open project...** (Ctrl+Alt+O), the Open dialog or drag-and-drop opens it again. Keep a video project and its video together (the project looks next to itself if the path changed).
* **Speed / length of the whole film**: in the export dialog set a speed (e.g. 0.33x) or type the new length (e.g. 20 s -> 60 s). Slow motion duplicates frames, or tick *Smooth slow motion* to interpolate them. The audio is stretched with the same factor and keeps its pitch. Annotation times always refer to the original film.

Notes: the preview plays without sound (the exported file has the audio); the annotations are not saved as a project, so export before you close the tab.



## Gemini AI, language and help
* **AI (Gemini)** menu / toolbar button: *Ask Gemini* (Ctrl+Shift+G, about the image, a video frame, 12 sample frames or the whole video),
  *Create image* (Ctrl+Alt+G), *Edit image*, and *Annotate / edit with Gemini (plan)* for images and videos. The plan is a checklist of
  ordinary objects (text, boxes, arrows, bubbles, steps; for video also timing, speed segments, trim) that you can untick, apply, undo and adjust.
* **Settings > Gemini AI**: paste your API key (saved between sessions, encrypted with Windows DPAPI), pick text and image model
  (Refresh models lists what your key can use), Test the key. Get a key at https://aistudio.google.com/apikey - the tab has a step-by-step guide and a button.
* **Settings > General > Language**: English / Svenska, applied immediately. Add a language by copying `snapstudio/lang/sv.json` to `xx.json` and translating the values.
* **Help**: F1 (Help menu), searchable, in the selected language.
Note: only a mock server has been used for testing the Gemini calls; model names may need changing via Refresh models.

## More tools and automation
* **Drawing:** Curve (J), Polygon (G), Spotlight (S) and oval spotlight (Z), Smart eraser (Q: removes objects, cuts pen strokes only where touched).
* **Copy objects between tabs:** Ctrl+Shift+C / Ctrl+Shift+V (images and videos).
* **Recording:** system sound and/or microphone (optional package `soundcard`), mouse pointer, click rings, shortcut labels. Settings > Recording.
* **Video:** *Follow object* (tracking, numpy only) and *Hide text...* (OCR scan that blurs personnummer, e-mail etc. in the whole film).
* **Step-by-step guides:** Capture > Step-by-step guide... (Ctrl+Shift+T). Every click becomes a numbered step; Gemini can write the texts; export HTML / PDF / Markdown.
Tested headless on Linux only: real audio devices, global click/key polling, Windows OCR and the exe build still need a test on Windows.
