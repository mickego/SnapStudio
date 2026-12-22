"""Built-in help. TOPICS[lang] = list of (id, title, html). Falls back to English."""
KEY = "https://aistudio.google.com/apikey"

EN = [
("start", "Getting started", """<h2>Getting started</h2>
<p><b>Capture:</b> use the hotkeys or the Capture menu (region, window/control, active window, full screen, freehand, scrolling).
The picture opens in the editor.</p>
<p><b>Edit:</b> pick a tool on the left (keys V P M L A R E T N H B X C I O U), drag in the picture. Ctrl+Z undoes.</p>
<p><b>Save / copy:</b> Ctrl+S saves, Ctrl+C copies the picture. <b>F1</b> opens this help from anywhere.</p>
<p><b>Video:</b> Ctrl+Shift+O opens an MP4/WebM/MOV/GIF in the video editor.</p>
<p><b>AI:</b> the <i>AI (Gemini)</i> menu lets you ask about the picture, create and edit images. See the topic <i>Gemini AI</i>.</p>"""),
("gemini", "Gemini AI - overview and API key", f"""<h2>Gemini AI</h2>
<p>SnapStudio can use Google's Gemini models to answer questions about a picture or video, create new images, edit images and
propose annotations or video edits for you.</p>
<h3>Get an API key (about 2 minutes)</h3>
<ol><li>Open <a href="{KEY}">{KEY}</a> (or Settings &gt; Gemini AI &gt; the blue button).</li>
<li>Sign in with a Google account.</li>
<li>Click <b>Create API key</b> and choose a project (or let it create one).</li>
<li>Copy the key (starts with <code>AIza</code>).</li>
<li>In SnapStudio: Settings &gt; <b>Gemini AI</b>, paste it in <b>API key</b>, press <b>Test the key</b>, then OK.</li></ol>
<p>The key is saved between sessions, encrypted for your Windows user (DPAPI). Text models have a free tier with limits;
image creation may require billing enabled at Google. See <a href="https://ai.google.dev/pricing">pricing</a>.</p>
<h3>Choose models</h3>
<p>Settings &gt; Gemini AI has one model for text/video/plans and one for images. Press <b>Refresh models from Google</b> to
list what your key can use. Flash models are fast and cheap, Pro models are smarter.</p>
<h3>Privacy</h3><p>Only what you send is uploaded: the current picture (with your annotations), sample frames or the video (a smaller copy)
and your text. Do not use it on material you may not share.</p>"""),
("ai_ask", "Ask Gemini", """<h2>Ask Gemini (Ctrl+Shift+G)</h2>
<p>Ask about details in the picture or video: read text, explain, find problems, summarize. Choose what Gemini sees:
the image or current frame, the whole video (uploaded, includes sound), 12 sample frames, or nothing (plain chat).
The conversation is remembered until you press <b>New conversation</b>. Ctrl+Enter sends.</p>"""),
("ai_create", "Create images", """<h2>Create image (Ctrl+Alt+G)</h2>
<p>Describe the picture, choose shape and number of images, press <b>Create</b>. Double-click a result to open it in the
editor, or copy/save it. Tick <i>Use the current image as reference</i> to base the new image on what you have open.</p>"""),
("ai_edit", "Edit image with Gemini", """<h2>Edit image</h2>
<p>Describe a change (or press a preset such as Remove background). You see Before and After. <b>Apply</b> replaces the image
in your tab (Ctrl+Z undoes), <b>Open as new</b> keeps the original. AI edits can alter details - check the result.</p>"""),
("ai_plan", "Annotate and edit video with Gemini", """<h2>Plan edits (image and video)</h2>
<p>Gemini does not draw pixels here. It returns a <b>list of proposed changes</b>: text, boxes, arrows, speech bubbles, numbered
steps and, for video, timing, speed segments and trim. Uncheck what you do not want and press <b>Apply</b>. Everything becomes ordinary
objects you can move, retime and delete, and Ctrl+Z undoes the whole batch.</p>
<p>For video, "watch the whole video" uploads a smaller copy so Gemini also hears the sound; long videos take a while.</p>"""),
("video", "Video editor", """<h2>Video editor</h2>
<p>Add text, boxes, arrows, pen, highlight, blur and speech bubbles. Each object has <b>from/to</b> times, opacity and fade in/out.
Drag objects on the timeline to move them, drag edges to resize. Set trim in/out, change whole-film speed or add speed segments
(e.g. 15-20 s at 0.33x). Export to MP4, WebM or GIF (audio kept).</p>
<h2>Zoom</h2>
<p>Press <b>Zoom...</b>, add a zoom, set from/to time and click on the picture (or drag an area) to zoom there. Tick <b>Move to a second area</b> to let the camera glide to another place. Zoom in/out is smooth. Green bands on the timeline show the zooms; <b>Preview zoom</b> lets the editor follow them.</p>
<h2>Auto-zoom</h2>
<p>Videos recorded with SnapStudio save every click and the pointer movements next to the file (option <b>Save pointer movements and clicks</b> in Settings &gt; Recording). Press <b>Auto-zoom...</b> to let the camera zoom in at every click, or follow the pointer. Then fine-tune under <b>Zoom...</b>.</p>
<h2>Light and colour (Image Studio)</h2>
<p>Press <b>Adjustments</b> or Ctrl+I to adjust the film with the sliders, levels and curves, single colours and presets from Image Studio. <b>Auto-correct</b> looks at several frames of the film. Text, arrows and other objects keep their colours, and the original film is never changed.</p>
<p>To adjust only a part: place markers (M), click a clip on the timeline and move the sliders. Clips with adjustments of their own have a coloured stripe. <b>Same as the film</b> removes them. Ctrl+Z undoes step by step, and projects keep the adjustments.</p>
<p>Noise reduction, clarity, sharpness and grain are shown when the film is paused, not while it plays. They are always in the exported film, but take longer.</p>
<h2>Projects</h2>
<p><b>File &gt; Save project...</b> (Ctrl+Shift+P) saves an image or video with all objects, timing, trim, speed and zoom to a <b>.snapproj</b> file. Open it with <b>File &gt; Open project...</b> (Ctrl+Alt+O), by double-clicking the file in the Open dialog or by dragging it into the window. A video project links to the video file - keep them together.</p>"""),
("tools", "Drawing tools and copying objects", """<h2>Drawing tools</h2>
<h2>Resize, rotate and mirror</h2>
<p>Select any object (pen stroke, text, line, shape ...) and a frame with handles appears. Drag a <b>corner</b> to resize (hold <b>Alt</b> to stretch freely), a <b>side handle</b> to stretch, and the <b>round handle on top</b> to rotate (hold <b>Shift</b> for 15° steps). Drag the object itself to move it. Under <b>Edit &gt; Object: rotate / mirror</b> you find 90° rotation, rotate by angle, mirror horizontally / vertically and reset. Blur and spotlight boxes cannot be rotated.</p>
<h2>Capture an element (button, menu, panel)</h2>
<p><b>Capture &gt; Element</b> (Ctrl+Alt+E): point at a button, menu item, text box or panel and it is outlined automatically - click to capture it, no need to drag a rectangle. Turn the <b>mouse wheel</b> (or Up/Down) to make the outline larger or smaller; the largest choice is the whole window. The detection works from the colours on the screen, so it also finds drop-down menus and web pages. On very busy or gradient backgrounds it may pick a slightly different size - use the wheel, or use Region instead.</p>
<p>If no frame appears, a red bar at the top of the screen tells what went wrong; the details are in <i>%APPDATA%\\SnapStudio\\capture.log</i>.</p>
<h2>Delay (timer)</h2>
<p>Choose <b>Delay 1-10 s</b> in the toolbar. A countdown number appears in the corner of the screen (click it to cancel) - use the time to open a drop-down menu or hover something. The screen is captured when it reaches zero, and the countdown itself is not in the picture.</p>
<h2>Pin to screen</h2>
<p><b>Capture &gt; Capture and pin to screen</b> (Ctrl+Alt+P) or <b>Capture &gt; Pin this image to the screen</b> lets a picture float on top of all windows like a sticky note - good for comparing numbers or code. Drag it to move, <b>mouse wheel</b> to zoom, <b>Ctrl + wheel</b> for transparency, <b>double-click</b> or Esc to close. Right-click for Copy, Save, Open in the editor, Transparency and Size.</p>
<h2>Mouse pointer, colour picker and ruler</h2>
<p>In <b>Settings &gt; General</b> tick <b>Include the mouse pointer in screenshots</b> (not used for scrolling capture). <b>Capture &gt; Pick a colour from the screen</b> (Ctrl+Alt+C) shows a magnifier with a pixel grid: click copies the HEX code, Ctrl+click copies RGB. <b>Capture &gt; Screen ruler</b> (Ctrl+Alt+M): drag to measure width, height, length and angle in pixels - the size is copied to the clipboard.</p>
<h2>File names and folders</h2>
<p>In Settings the file name and the subfolder can use <b>{date} {time} {n} {counter} {title} {app} {YYYY} {MM} {DD} {hh} {mm} {ss}</b>. {title} and {app} are the window title and program that were in front when you captured. Example subfolder: <b>{YYYY}-{MM}/{app}</b>. Folders are created automatically.</p>
<h2>Send to Word, PowerPoint, Excel, Outlook</h2>
<p><b>File &gt; Send to</b> puts the picture into the open document, slide or sheet (or starts the program), or into a new e-mail as an attachment. Windows only, and the Office program must be installed.</p>
<h2>Stamps, symbols and magnifier callout</h2>
<p><b>Stamps (K)</b> opens a palette of check marks, arrows, emoji and numbers - click one and it is placed in the middle of the picture; move, scale and rotate it like any object. <b>Magnifier callout (W)</b>: drag a box around a small detail and an enlarged copy appears beside it, joined by lines. Select it to resize the box.</p>
<h2>Shape straightening</h2>
<p>Draw with the Pen and <b>hold still for a moment</b> at the end: a rough line, rectangle or oval turns into a perfect one (almost horizontal / vertical lines become exactly so). Turn it off in Settings &gt; General.</p>
<h2>Combine images and PDF</h2>
<p><b>File &gt; Combine images / PDF...</b>: add files, open tabs or the clipboard picture, set the order, then make one picture (stacked, side by side or grid, with spacing and background) or save a <b>PDF with one picture per page</b> (optionally fitted to A4). A single picture can be saved as PDF with Save as.</p>
<h2>Brushes (pen and marker)</h2>
<p>With the Pen (P) or Marker (M) tool, pick a <b>brush</b> in the property bar. Pen brushes: Pen, Felt-tip, <b>Pencil</b>, <b>Chalk</b>, <b>Crayon</b>, <b>Charcoal</b>, <b>Airbrush</b>, <b>Watercolour</b>, <b>Calligraphy</b>, <b>Neon glow</b>, Dashed and Dotted. Marker brushes: flat, round and textured highlighter. <b>Width</b> (1-200) sets the size; <b>Opacity</b> makes it more transparent. Select a stroke to change its brush, size or colour afterwards.</p>
<ul><li><b>Curve (J)</b> and <b>Polygon (G):</b> click point after point, double-click or press Enter to finish (Esc cancels, Shift keeps angles).
Drag the small squares afterwards to reshape. Polygons can be filled.</li>
<li><b>Spotlight (S) / oval (Z):</b> drag a box - everything outside it is darkened. Opacity sets how dark.</li>
<li><b>Smart eraser (Q):</b> drag over objects to remove them. Pen strokes are cut only where you touch them.</li></ul>
<h2>Select part of the picture (F)</h2>
<p>The <b>Select area</b> tool (F) works on any picture in the editor, also files you opened. Pick the shape in the property bar:
<b>Rectangle</b>, <b>Square</b>, <b>Ellipse</b>, <b>Circle</b>, <b>Freehand</b> (draw around), <b>Polygon lasso</b> (click corners, double-click or Enter to close),
<b>Magic wand</b> (click a colour - connected pixels within the <b>Tolerance</b> are selected; change the tolerance afterwards and the selection follows) and
<b>Smart grab</b> (point at a button, field, panel or picture - the box around it lights up; the mouse wheel steps out to the surrounding box and back, click to select).
Hold <b>Shift</b> to add to the selection and <b>Alt</b> to subtract from it. A click without dragging, or <b>Esc</b>, deselects.</p>
<p><b>Ctrl+C</b> (or <b>Copy and save as clip</b> in the bar above the picture) copies the selected part - with your annotations, transparent outside round and free shapes - and saves it as a <b>clip in the Captures panel</b> on the right.
The bar also has <b>Copy only</b>, <b>Open in new tab</b>, <b>Crop to selection</b> and <b>Invert</b>.</p>
<h2>Paste a picture into the picture</h2>
<p>Put another picture on top of the one you have open, as an <b>object</b> you can move, resize, rotate, mirror and make transparent (Opacity):</p>
<ul><li><b>From the Captures panel:</b> right-click a clip &gt; <b>Paste into the open picture</b>. With several tabs open you can also choose <b>Paste into another open picture</b>.</li>
<li><b>From the clipboard:</b> press <b>Ctrl+Shift+V</b>, or right-click in the picture &gt; <b>Paste here</b>. (Ctrl+V still opens the clipboard as a new picture.)</li>
<li><b>From a file:</b> Edit &gt; <b>Insert picture from file...</b></li></ul>
<p>Drag a corner to resize with the proportions kept (hold Alt for free), a side to stretch, the round handle to rotate. <b>Reset rotation / size / mirroring</b> gives back the original size. Right-click the object for more, Delete removes it.
A picture that would cover everything is shown smaller at first. Save a project (.snapproj) to keep the object editable; a saved PNG or JPG contains the finished picture. It works in video tabs too.</p>
<h2>Copy objects between tabs</h2>
<p>Select objects, press <b>Ctrl+Shift+C</b>, go to another image or video tab and press <b>Ctrl+Shift+V</b>.
Works between images and videos (timing is kept video to video).</p>"""),
("record", "Screen recording with sound", """<h2>Markers, clips and "Video from clips"</h2>
<p>Press <b>M</b> (or <b>double-click the ruler</b>, or the <b>＋ Marker</b> button) to place a marker at the playhead. The markers divide the film into <b>clips</b> shown in a row under the ruler. Drag a marker to move it; right-click it to remove it (Shift+M removes the nearest one).</p>
<p><b>Click a clip</b> to select it (Ctrl+click adds, Shift+click selects a range). <b>Right-click</b> the clip: set its speed (0.25x, 0.5x, 0.75x, 1x, 1.25x, 1.5x, 2x, 3x, 4x, 8x or any value) or <b>cut it out</b> (also key <b>X</b>). Cut-out clips are red and left out of the exported video.</p>
<p><b>Video from clips...</b> makes a new video of just the selected clips: for each clip you choose how many seconds to use and its speed, and you choose the transition between the clips (hard cut, dissolve, flash, black) and how long it lasts. Then pick format and file name as usual.</p>
<h2>Quick clips and clip series</h2>
<p><b>Ctrl+Shift+F7</b> records a short MP4 clip (length in Settings &gt; Recording) of the same area as last time and saves it - the editor is never opened. Use Capture &gt; <b>Quick video clip - choose a new area</b> to pick another area. In <b>Automatic series</b> choose <b>Video clips</b> to record a clip of a set length every N seconds.</p>
<h2>Slideshow / film from pictures</h2>
<p><b>File &gt; Slideshow / film from pictures...</b> (or right-click several captures in the history list &gt; <i>Make a slideshow video of these</i>) turns any pictures into a video: add files, a whole folder, open tabs or the clipboard picture, put them in order, and set for <b>every picture</b> how many seconds it is shown and how long the <b>transition to the next picture</b> lasts. Choose transition type (dissolve, flash, through black, slide), slow zoom, video size, format (MP4, WebM, GIF) and optional music. The finished video can be opened in the video editor.</p>
<h2>Folders in the side panel</h2>
<p>The captures list is grouped in <b>folders</b>: <i>Pictures</i>, <i>Videos</i> and one folder for every <b>automatic series</b> (e.g. <i>Series 2026-12-20 16:40</i>) so that pictures or clips that belong together stay together &ndash; series pictures and clips now also appear in the panel. Make your own folders with <b>New folder...</b>, drag captures onto a folder or use right-click &gt; <i>Move to folder</i>. Right-click a folder to select all in it, make a slideshow of it, rename it or remove it (the pictures then go back to their automatic folder). Untick <i>Folders</i> for the old flat list.</p>
<h2>Show the recorded area</h2>
<p>During a video recording and an automatic series a coloured <b>frame</b> is shown around the chosen area (red = recording, orange = paused, green = series, which flashes white at every saved picture or clip). The frame lies just outside the area, so it never ends up in the video or the pictures, and mouse clicks pass through it. Turn it off in Settings &gt; Recording.</p>
<p><b>Move or zoom while recording:</b> tick <i>Let me move and resize the frame while recording</i> in Settings &gt; Recording. Then drag an <b>edge</b> of the frame to move the area, or a <b>white corner</b> to make it larger or smaller. The film keeps its size and the proportions are kept, so a smaller area becomes a zoom-in and a larger one a zoom-out. The frame is then a bit thicker and takes mouse clicks, so it is off by default.</p>
<h2>Image Studio (edit any picture)</h2>
<p><b>Open it quickly:</b> click <b>Image Studio</b> at the top right of the window or press <b>Ctrl+I</b>. The picture you are looking at opens in Image Studio; if no picture is open you choose a file. The arrow on the button lets you choose a file or use the clipboard picture instead. You can also use the button on the start screen, or right-click a tab or a picture in the Captures panel.</p>
<p><b>File &gt; Image Studio (edit any picture)...</b> opens a new tab where you load <i>any</i> picture (from a file, the clipboard, or <i>File &gt; Open this picture in Image Studio</i> for the picture in the current tab). Everything else in SnapStudio is still there &ndash; this is an extra place for editing and handling pictures. <i>Add to the side panel</i> puts the edited picture in the Captures panel on the right. To the right of the picture:</p>
<ul><li><b>Adjustments:</b> brightness, contrast, saturation, highlights, shadows, white balance, tint, sharpness (USM), clarity, dehaze, vignette, sepia, grain and a colour tone &ndash; shown live. Double-click a slider to reset it. <i>Apply the adjustments to the picture</i> makes them permanent (Ctrl+Z undoes); saving, copying and exporting always include them.</li>
<li><b>Before / after:</b> hold the button at the top of the panel to see the picture before your changes. <b>Ctrl+Z</b> and <b>Ctrl+Y</b> now also undo and redo every single adjustment.</li>
<li><b>Auto-correct:</b> one click corrects light, contrast and white balance from the picture's own values, without AI. The result is shown under <i>Levels and curves</i>, where you can fine-tune it.</li>
<li><b>Levels and curves:</b> the histogram shows the tones of the result, and how much has become pure black or pure white. Click the curve to add a point and drag it up (lighter) or down (darker); double-click or right-click a point to remove it. The three handles below set black, middle tone and white. Choose <i>Red</i>, <i>Green</i> or <i>Blue</i> to change one colour.</li>
<li><b>Noise reduction:</b> a slider under <i>Adjustments</i> that evens out noise in dark and grainy pictures but keeps edges. It measures the noise in the picture by itself. Large pictures are shown reduced in the preview, so the noise can look weaker there than in the finished file.</li>
<li><b>One colour at a time:</b> choose a colour, or click <i>Pick in the picture</i>, and change its hue, saturation and lightness &ndash; for example only the blue in the sky. Greys are left alone.</li>
<li><b>Part of the picture:</b> click <i>Paint area</i> and paint, or mark something with <i>Select area (F)</i> and click <i>From selection</i>. After that all adjustments only change that part. <i>Done with the area</i> makes the changes part of the picture, and you can go on with the next area. Adjustments you had already made for the whole picture are kept.</li>
<li><b>Healing brush:</b> paint over dust, spots, scratches and small objects and they are replaced with texture from nearby. Alt+click first to choose where to copy from. It works best on small things; large objects against a busy background seldom turn out well. Shift + mouse wheel changes the brush size, Esc puts the brush away.</li>
<li><b>My presets:</b> save your adjustments under a name and use them again. <i>Use on several pictures...</i> uses a preset on many files at once; the originals are never changed.</li>
<li><b>Straighten / perspective...</b> (also in <i>Image &gt; Rotate / flip</i>): drag a line along something that should be level or upright and the picture is turned to match, or set the angle yourself. Choose <i>Perspective</i> and drag the four corners to flatten a photographed document, sign or screen.</li>
<li><b>Crop, rotate, size:</b> crop with the ratios 1:1, 3:4, 4:3, 16:9, 9:16, 3:2, 2:3 or free, rotate 90&deg;, flip, change the size with a locked ratio.</li>
<li><b>Sharpen and enlarge (AI)...</b> (also in the <i>Image</i> menu): an AI model on your own computer rebuilds edges and details. Sharpen at the same size, or enlarge 2x, 3x, 4x or to your own width. Drag the white line to compare before and after, and set <i>Strength</i> and <i>Noise reduction</i>. Needs neither internet nor a Gemini key. The AI guesses missing details, so very small text can come out wrong &ndash; choose <i>Classic</i> then. A graphics card makes it faster; large pictures on the processor alone can take several minutes, and Cancel stops at any time.</li>
<li><b>AI (Gemini):</b> AI sharpness, auto-optimise, exposure and colour set the sliders for you; subject, technical and complete analysis and improvement tips; <i>AI creative edit</i> does what you write (crop, rounded corners, border, text, logo on top ...); <i>AI style / film look</i> and <i>AI fix problems</i>. Write wishes in the instruction field and attach a reference picture or text file (or a picture URL) if the AI should use it. Needs a Gemini key (Settings &gt; Gemini AI). The AI only picks values and operations from a fixed list &ndash; it never runs code on your computer.</li>
<li><b>Export:</b> PNG, JPEG, WebP, BMP or TIFF with quality, resolution, DPI and 8 or 16 bits per channel (16 bits gives the file format, not more picture detail).</li></ul>
<h2>Recording</h2>
<p><b>Pause:</b> click <b>⏸ Pause</b> on the recording bar (or press Ctrl+Shift+F10) to skip a stretch where nothing interesting happens. Click <b>▶ Resume</b> and recording continues in the same area; the pause is cut out of the picture and the sound, so there is no gap in the video.</p>
<p>Capture &gt; Record region as MP4 (or the record hotkey). In <b>Settings &gt; Recording</b> you can switch on:</p>
<ul><li><b>System sound</b> (what you hear) and/or <b>microphone</b> - needs the optional package <code>soundcard</code> (<code>pip install soundcard</code>).</li>
<li><b>Mouse pointer</b> and <b>click rings</b> (yellow = left, blue = right).</li>
<li><b>Keyboard shortcuts</b> shown as a label (Ctrl+C, Enter, F5 ...). "Everything I type" also shows normal typing - never use it when you enter passwords.</li></ul>
<p>Sound is only for MP4. Open the finished recording in the video editor to add text, arrows and more.</p>"""),
("video_ai", "Video: follow objects and hide text", """<h2>Follow object</h2>
<p>Put a blur, box or arrow over something that moves, scrub to a moment where it is placed right, select it and press <b>Follow object</b>.
The item then follows the picture content for the whole time it is shown. If it drifts, move the playhead to where it is wrong and drag the
item into place - the correction is kept. <b>Stop following</b> removes the tracking.</p>
<h2>Hide text</h2>
<p><b>Hide text...</b> scans the video with OCR and blurs personal numbers, e-mail addresses, IP, phone and card numbers or your own words, only while they are visible.
Always check the result - OCR can miss things.</p>
<p>The Gemini plan "Hide faces / plates" can also make the boxes follow the objects automatically (tick the box in the plan window).</p>"""),
("guide", "Step-by-step guides", """<h2>Step-by-step guide</h2>
<ol><li>Capture &gt; <b>Step-by-step guide...</b> (Ctrl+Shift+T). SnapStudio hides and a small bar appears.</li>
<li>Click through your program. Every click is captured (the window under the click, or the whole screen) with a numbered red marker.
<i>Capture step now</i> adds a step without a click.</li>
<li>Press <b>Finish</b>. In the review window you can edit titles and texts, reorder, delete, add images, or press
<b>Write the texts with Gemini</b> (it looks at every screenshot and writes titles and instructions in your language).</li>
<li>Save as <b>HTML</b> (one file with the images inside), <b>PDF</b> or <b>Markdown</b> (folder with images).</li></ol>
<p>Tip: write what the guide is about in the topic field first - the texts get better.</p>"""),
("language", "Language", """<h2>Language</h2><p>Settings &gt; General &gt; <b>Language</b>. The change applies immediately to the whole app and this help.
To add a language, copy <code>lang/sv.json</code> to <code>lang/xx.json</code> and translate the values.</p>"""),
("trouble", "Troubleshooting", """<h2>Troubleshooting</h2>
<ul><li><b>No key / key rejected:</b> paste it again in Settings &gt; Gemini AI and press Test.</li>
<li><b>Model not found (404):</b> press Refresh models and choose one from the list.</li>
<li><b>Too many requests (429):</b> free quota used up - wait or enable billing at Google.</li>
<li><b>Image creation fails:</b> your key/region may not allow image models. Try another image model.</li>
<li><b>Print Screen does nothing:</b> turn off Windows' "Use the Print screen button to open screen capture".</li></ul>"""),
]

SV = [
("start", "Kom igång", """<h2>Kom igång</h2>
<p><b>Ta bild:</b> använd snabbtangenterna eller menyn Capture (område, fönster/kontroll, aktivt fönster, hela skärmen, frihand, rullande).
Bilden öppnas i editorn.</p>
<p><b>Redigera:</b> välj verktyg till vänster (tangenter V P M L A R E T N H B X C I O U) och dra i bilden. Ctrl+Z ångrar.</p>
<p><b>Spara / kopiera:</b> Ctrl+S sparar, Ctrl+C kopierar bilden. <b>F1</b> öppnar hjälpen var som helst.</p>
<p><b>Video:</b> Ctrl+Shift+O öppnar MP4/WebM/MOV/GIF i videoeditorn.</p>
<p><b>AI:</b> menyn <i>AI (Gemini)</i> låter dig fråga om bilden, skapa och redigera bilder. Se ämnet <i>Gemini AI</i>.</p>"""),
("gemini", "Gemini AI - översikt och API-nyckel", f"""<h2>Gemini AI</h2>
<p>SnapStudio kan använda Googles Gemini-modeller för att svara på frågor om en bild eller video, skapa nya bilder, redigera bilder
och föreslå anteckningar eller videoredigeringar åt dig.</p>
<h3>Hämta en API-nyckel (ca 2 minuter)</h3>
<ol><li>Öppna <a href="{KEY}">{KEY}</a> (eller Inställningar &gt; Gemini AI &gt; den blå knappen).</li>
<li>Logga in med ett Google-konto.</li>
<li>Klicka <b>Create API key</b> och välj ett projekt (eller låt den skapa ett).</li>
<li>Kopiera nyckeln (börjar med <code>AIza</code>).</li>
<li>I SnapStudio: Inställningar &gt; <b>Gemini AI</b>, klistra in under <b>API-nyckel</b>, tryck <b>Testa nyckeln</b> och sedan OK.</li></ol>
<p>Nyckeln sparas mellan sessioner, krypterad för din Windows-användare (DPAPI). Textmodeller har en gratisnivå med begränsningar;
bildskapande kan kräva att fakturering är påslagen hos Google. Se <a href="https://ai.google.dev/pricing">priser</a>.</p>
<h3>Välj modeller</h3>
<p>Inställningar &gt; Gemini AI har en modell för text/video/planer och en för bilder. Tryck <b>Uppdatera modeller från Google</b> för att
lista vad din nyckel kan använda. Flash-modeller är snabba och billiga, Pro-modeller är smartare.</p>
<h3>Integritet</h3><p>Bara det du skickar laddas upp: aktuell bild (med dina anteckningar), exempelbilder eller videon (en mindre kopia) och din text.
Använd det inte på material du inte får dela.</p>"""),
("ai_ask", "Fråga Gemini", """<h2>Fråga Gemini (Ctrl+Shift+G)</h2>
<p>Fråga om detaljer i bilden eller videon: läs text, förklara, hitta problem, sammanfatta. Välj vad Gemini ser:
bilden eller aktuell ruta, hela videon (laddas upp, med ljud), 12 exempelbilder, eller ingenting (vanlig chatt).
Samtalet kommer ihåg tills du trycker <b>Nytt samtal</b>. Ctrl+Enter skickar.</p>"""),
("ai_create", "Skapa bilder", """<h2>Skapa bild (Ctrl+Alt+G)</h2>
<p>Beskriv bilden, välj form och antal och tryck <b>Skapa</b>. Dubbelklicka på ett resultat för att öppna det i editorn, eller kopiera/spara.
Kryssa i <i>Använd aktuell bild som förlaga</i> för att utgå från det du har öppet.</p>"""),
("ai_edit", "Redigera bild med Gemini", """<h2>Redigera bild</h2>
<p>Beskriv en ändring (eller tryck på en förinställning som Ta bort bakgrund). Du ser Före och Efter. <b>Använd</b> ersätter bilden
i din flik (Ctrl+Z ångrar), <b>Öppna som ny</b> behåller originalet. AI-redigering kan ändra detaljer - kontrollera resultatet.</p>"""),
("ai_plan", "Anteckna och redigera video med Gemini", """<h2>Planera redigeringar (bild och video)</h2>
<p>Gemini ritar inga pixlar här. Den ger en <b>lista med föreslagna ändringar</b>: text, rutor, pilar, pratbubblor, numrerade
steg och för video tider, hastighetssegment och klipp. Avmarkera det du inte vill ha och tryck <b>Använd</b>. Allt blir vanliga
objekt som du kan flytta, tidsätta om och ta bort, och Ctrl+Z ångrar hela omgången.</p>
<p>För video laddar "titta på hela videon" upp en mindre kopia så Gemini också hör ljudet; långa videor tar en stund.</p>"""),
("video", "Videoeditor", """<h2>Videoeditor</h2>
<p>Lägg till text, rutor, pilar, penna, markering, oskärpa och pratbubblor. Varje objekt har <b>från/till</b>-tider, genomskinlighet och in-/uttoning.
Dra objekt på tidslinjen för att flytta, dra i kanterna för att ändra längd. Ställ in klipp in/ut, ändra hastighet för hela filmen eller lägg till
hastighetssegment (t.ex. 15-20 s i 0,33x). Exportera till MP4, WebM eller GIF (ljudet behålls).</p>
<h2>Zoom</h2>
<p>Tryck <b>Zooma...</b>, lägg till en zoom, ange från/till-tid och klicka på bilden (eller dra ett område) för att zooma där. Bocka i <b>Flytta till ett andra område</b> så glider kameran till en annan plats. In- och utzoomning är mjuk. Gröna band på tidslinjen visar zoomningarna; <b>Förhandsgranska zoom</b> låter editorn följa dem.</p>
<h2>Autozoom</h2>
<p>Videor som spelats in med SnapStudio sparar varje klick och musens rörelser bredvid filen (alternativet <b>Spara musrörelser och klick</b> under Inställningar &gt; Inspelning). Tryck <b>Autozoom...</b> så zoomar kameran in vid varje klick, eller följer musen. Finjustera sedan under <b>Zooma...</b>.</p>
<h2>Ljus och färg (Bildstudion)</h2>
<p>Tryck <b>Justeringar</b> eller Ctrl+I för att justera filmen med reglagen, nivåer och kurvor, en färg i taget och förvalen från Bildstudion. <b>Autokorrigera</b> tittar på flera rutor i filmen. Text, pilar och andra objekt behåller sina färger, och originalfilmen ändras aldrig.</p>
<p>För att justera bara en del: sätt markörer (M), klicka på ett klipp på tidslinjen och dra i reglagen. Klipp med egna justeringar har en färgad rand. <b>Samma som filmen</b> tar bort dem. Ctrl+Z ångrar steg för steg, och projekt sparar justeringarna.</p>
<p>Brusreducering, klarhet, skärpa och korn visas när filmen är pausad, inte medan den spelas. De kommer alltid med i den exporterade filmen, men tar längre tid.</p>
<h2>Projekt</h2>
<p><b>Arkiv &gt; Spara projekt...</b> (Ctrl+Shift+P) sparar en bild eller video med alla objekt, tider, klipp, hastighet och zoom i en <b>.snapproj</b>-fil. Öppna den med <b>Arkiv &gt; Öppna projekt...</b> (Ctrl+Alt+O), via Öppna-dialogen eller genom att dra in filen i fönstret. Ett videoprojekt pekar på videofilen – håll dem tillsammans.</p>"""),
("tools", "Ritverktyg och kopiera objekt", """<h2>Ritverktyg</h2>
<h2>Ändra storlek, rotera och spegla</h2>
<p>Markera valfritt objekt (penselstreck, text, linje, form ...) så visas en ram med handtag. Dra i ett <b>hörn</b> för att ändra storlek (håll <b>Alt</b> för fri sträckning), i ett <b>sidhandtag</b> för att sträcka, och i det <b>runda handtaget ovanför</b> för att rotera (håll <b>Shift</b> för 15°-steg). Dra i själva objektet för att flytta det. Under <b>Redigera &gt; Objekt: rotera / spegla</b> finns 90° rotation, rotera med vinkel, spegla horisontellt / vertikalt och återställ. Oskärpa och spotlight kan inte roteras.</p>
<h2>Fånga ett element (knapp, meny, panel)</h2>
<p><b>Fånga &gt; Element</b> (Ctrl+Alt+E): peka på en knapp, menypost, textruta eller panel så ramas den in automatiskt – klicka för att fånga den, ingen rektangel behöver dras. Vrid <b>mushjulet</b> (eller Upp/Ner) för att göra ramen större eller mindre; största valet är hela fönstret. Igenkänningen utgår från färgerna på skärmen, så den hittar även rullgardinsmenyer och webbsidor. På mycket brokiga bakgrunder eller toningar kan den välja en något annan storlek – använd då hjulet eller Region.</p>
<p>Om ingen ram syns visar ett rött fält högst upp på skärmen vad som gick fel; detaljerna finns i <i>%APPDATA%\\SnapStudio\\capture.log</i>.</p>
<h2>Fördröjning (timer)</h2>
<p>Välj <b>Fördröjning 1–10 s</b> i verktygsfältet. En nedräkning visas i skärmhörnet (klicka på den för att avbryta) – använd tiden för att öppna en rullgardinsmeny eller hovra över något. Skärmen fångas när den når noll, och själva nedräkningen kommer inte med i bilden.</p>
<h2>Fäst på skärmen</h2>
<p><b>Fånga &gt; Fånga och fäst på skärmen</b> (Ctrl+Alt+P) eller <b>Fånga &gt; Fäst den här bilden på skärmen</b> låter en bild sväva ovanpå alla fönster som en lapp – bra för att jämföra siffror eller kod. Dra för att flytta, <b>mushjul</b> för att zooma, <b>Ctrl + hjul</b> för genomskinlighet, <b>dubbelklicka</b> eller Esc för att stänga. Högerklicka för Kopiera, Spara, Öppna i editorn, Genomskinlighet och Storlek.</p>
<h2>Muspekare, färgväljare och linjal</h2>
<p>Under <b>Inställningar &gt; Allmänt</b> kan du bocka i <b>Ta med muspekaren i skärmdumpar</b> (används inte vid rullande fångst). <b>Fånga &gt; Hämta färg från skärmen</b> (Ctrl+Alt+C) visar en lupp med pixelrutnät: klick kopierar HEX-koden, Ctrl+klick kopierar RGB. <b>Fånga &gt; Skärmlinjal</b> (Ctrl+Alt+M): dra för att mäta bredd, höjd, längd och vinkel i pixlar – måttet kopieras till urklipp.</p>
<h2>Filnamn och mappar</h2>
<p>I Inställningar kan filnamn och undermapp använda <b>{date} {time} {n} {counter} {title} {app} {YYYY} {MM} {DD} {hh} {mm} {ss}</b>. {title} och {app} är fönstrets titel och programmet som låg överst när du fångade. Exempel på undermapp: <b>{YYYY}-{MM}/{app}</b>. Mapparna skapas automatiskt.</p>
<h2>Skicka till Word, PowerPoint, Excel, Outlook</h2>
<p><b>Arkiv &gt; Skicka till</b> lägger bilden i det öppna dokumentet, bildspelet eller kalkylbladet (eller startar programmet), eller i ett nytt mejl som bilaga. Bara Windows, och Office-programmet måste vara installerat.</p>
<h2>Stämplar, symboler och förstoringsruta</h2>
<p><b>Stämplar (K)</b> öppnar en palett med bockar, pilar, emoji och siffror – klicka på en så läggs den mitt i bilden; flytta, skala och rotera som vilket objekt som helst. <b>Förstoringsruta (W)</b>: dra en ruta runt en liten detalj så visas en förstorad kopia bredvid, förbunden med linjer. Markera den för att ändra rutans storlek.</p>
<h2>Räta ut former</h2>
<p>Rita med Pennan och <b>håll still en stund</b> på slutet: en ojämn linje, rektangel eller oval blir perfekt (nästan vågräta/lodräta linjer blir exakt det). Stäng av i Inställningar &gt; Allmänt.</p>
<h2>Kombinera bilder och PDF</h2>
<p><b>Arkiv &gt; Kombinera bilder / PDF...</b>: lägg till filer, öppna flikar eller bilden i urklipp, ordna dem och skapa en bild (under varandra, bredvid varandra eller rutnät, med mellanrum och bakgrund) eller spara en <b>PDF med en bild per sida</b> (valfritt anpassad till A4). En enskild bild kan sparas som PDF via Spara som.</p>
<h2>Penslar (penna och markör)</h2>
<p>Med Penna (P) eller Markör (M) väljer du en <b>pensel</b> i egenskapsraden. Pennor: Penna, Tuschpenna, <b>Blyertspenna</b>, <b>Krita</b>, <b>Vaxkrita</b>, <b>Kol</b>, <b>Airbrush</b>, <b>Akvarell</b>, <b>Kalligrafi</b>, <b>Neonsken</b>, Streckad och Prickad. Markörer: plan, rund och texturerad överstrykare. <b>Bredd</b> (1-200) styr storleken och <b>Genomskinlighet</b> gör strecket svagare. Markera ett streck för att ändra pensel, storlek eller färg efteråt.</p>
<ul><li><b>Kurva (J)</b> och <b>Polygon (G):</b> klicka punkt för punkt, dubbelklicka eller tryck Enter för att avsluta (Esc avbryter, Shift håller vinklar).
Dra i de små rutorna efteråt för att forma om. Polygoner kan fyllas.</li>
<li><b>Spotlight (S) / rund (Z):</b> dra en ruta - allt utanför mörkas. Genomskinlighet styr hur mörkt.</li>
<li><b>Smart radergummi (Q):</b> dra över objekt för att ta bort dem. Pennstreck klipps bara där du rör dem.</li></ul>
<h2>Markera del av bilden (F)</h2>
<p>Verktyget <b>Markera område</b> (F) fungerar på alla bilder i editorn, även filer du har öppnat. Välj form i egenskapsraden:
<b>Rektangel</b>, <b>Kvadrat</b>, <b>Ellips</b>, <b>Cirkel</b>, <b>Frihand</b> (rita runt), <b>Polygonlasso</b> (klicka hörn, dubbelklicka eller Enter för att stänga),
<b>Trollstav</b> (klicka på en färg - sammanhängande pixlar inom <b>Tolerans</b> markeras; ändra toleransen efteråt så följer markeringen med) och
<b>Smartgrab</b> (peka på en knapp, ett fält, en panel eller en bild - rutan runt den lyser upp; mushjulet går ut till den omgivande rutan och tillbaka, klicka för att markera).
Håll <b>Shift</b> för att lägga till i markeringen och <b>Alt</b> för att dra ifrån. Ett klick utan att dra, eller <b>Esc</b>, avmarkerar.</p>
<p><b>Ctrl+C</b> (eller <b>Kopiera och spara som klipp</b> i raden ovanför bilden) kopierar den markerade delen - med dina markeringar, genomskinligt utanför runda och fria former - och sparar den som ett <b>klipp i panelen Bilder</b> till höger.
Raden har också <b>Bara kopiera</b>, <b>Öppna i ny flik</b>, <b>Beskär till markering</b> och <b>Invertera</b>.</p>
<h2>Klistra in en bild i bilden</h2>
<p>Lägg en annan bild ovanpå den du har öppen, som ett <b>objekt</b> du kan flytta, ändra storlek på, rotera, spegla och göra genomskinligt (Genomskinlighet):</p>
<ul><li><b>Från panelen Bilder:</b> högerklicka på ett klipp &gt; <b>Klistra in i den öppna bilden</b>. Med flera flikar öppna kan du också välja <b>Klistra in i en annan öppen bild</b>.</li>
<li><b>Från urklipp:</b> tryck <b>Ctrl+Shift+V</b>, eller högerklicka i bilden &gt; <b>Klistra in här</b>. (Ctrl+V öppnar som förut urklipp som en ny bild.)</li>
<li><b>Från en fil:</b> Redigera &gt; <b>Infoga bild från fil...</b></li></ul>
<p>Dra i ett hörn för att ändra storlek med behållna proportioner (håll Alt för fritt), i en sida för att sträcka, i det runda handtaget för att rotera. <b>Återställ rotation / storlek / spegling</b> ger tillbaka originalstorleken. Högerklicka på objektet för fler val, Delete tar bort det.
En bild som skulle täcka allt visas först förminskad. Spara som projekt (.snapproj) för att kunna ändra objektet senare; en sparad PNG eller JPG innehåller den färdiga bilden. Fungerar även i videoflikar.</p>
<h2>Kopiera objekt mellan flikar</h2>
<p>Markera objekt, tryck <b>Ctrl+Shift+C</b>, gå till en annan bild- eller videoflik och tryck <b>Ctrl+Shift+V</b>.
Fungerar mellan bilder och videor (tider behålls från video till video).</p>"""),
("record", "Skärminspelning med ljud", """<h2>Markörer, klipp och "Video av klipp"</h2>
<p>Tryck <b>M</b> (eller <b>dubbelklicka på linjalen</b>, eller knappen <b>＋ Markör</b>) för att sätta en markör vid uppspelningsmarkören. Markörerna delar filmen i <b>klipp</b> som visas i en rad under linjalen. Dra en markör för att flytta den; högerklicka för att ta bort den (Shift+M tar bort närmaste).</p>
<p><b>Klicka på ett klipp</b> för att markera det (Ctrl+klick lägger till, Shift+klick markerar ett intervall). <b>Högerklicka</b> på klippet: välj fart (0,25x, 0,5x, 0,75x, 1x, 1,25x, 1,5x, 2x, 3x, 4x, 8x eller valfritt värde) eller <b>klipp bort det</b> (även tangent <b>X</b>). Bortklippta klipp är röda och kommer inte med i den exporterade videon.</p>
<p><b>Video av klipp...</b> gör en ny video av bara de markerade klippen: för varje klipp väljer du hur många sekunder som används och farten, och du väljer övergång mellan klippen (hård skarv, toning, blixt, svart) och hur lång den är. Välj sedan format och filnamn som vanligt.</p>
<h2>Snabbklipp och klippserier</h2>
<p><b>Ctrl+Shift+F7</b> spelar in ett kort MP4-klipp (längd under Inställningar &gt; Inspelning) av samma område som senast och sparar det - editorn öppnas aldrig. Använd Fånga &gt; <b>Snabbt videoklipp - välj nytt område</b> för att välja ett annat område. I <b>Automatisk serie</b> kan du välja <b>Videoklipp</b> för att spela in ett klipp av vald längd var N:e sekund.</p>
<h2>Bildspel / film av bilder</h2>
<p><b>Arkiv &gt; Bildspel / film av bilder...</b> (eller högerklicka på flera bilder i historiklistan &gt; <i>Gör en bildspelsvideo av dessa</i>) gör en video av valfria bilder: lägg till filer, en hel mapp, öppna flikar eller bilden i urklipp, ordna dem och ställ in för <b>varje bild</b> hur många sekunder den visas och hur lång <b>övergången till nästa bild</b> är. Välj typ av övergång (toning, blixt, via svart, glid), långsam zoom, videostorlek, format (MP4, WebM, GIF) och valfri musik. Den färdiga videon kan öppnas i videoeditorn.</p>
<h2>Mappar i sidopanelen</h2>
<p>Listan med fångster är grupperad i <b>mappar</b>: <i>Bilder</i>, <i>Videor</i> och en mapp för varje <b>automatisk serie</b> (t.ex. <i>Serie 2026-12-20 16:40</i>) så att bilder eller klipp som hör ihop hålls ihop &ndash; seriens bilder och klipp visas nu också i panelen. Skapa egna mappar med <b>Ny mapp...</b>, dra fångster till en mapp eller högerklicka &gt; <i>Flytta till mapp</i>. Högerklicka på en mapp för att markera alla i den, göra ett bildspel av den, byta namn eller ta bort den (bilderna går då tillbaka till sin automatiska mapp). Avmarkera <i>Mappar</i> för den gamla platta listan.</p>
<h2>Visa det inspelade området</h2>
<p>Under videoinspelning och automatisk serie visas en färgad <b>ram</b> runt det valda området (röd = spelar in, orange = pausad, grön = serie, som blinkar vitt vid varje sparad bild eller klipp). Ramen ligger precis utanför området, så den kommer aldrig med i videon eller bilderna, och musklick går rakt igenom den. Stäng av under Inställningar &gt; Inspelning.</p>
<p><b>Flytta eller zooma under inspelning:</b> bocka i <i>Låt mig flytta och ändra ramen under inspelning</i> under Inställningar &gt; Inspelning. Dra sedan i en <b>kant</b> på ramen för att flytta området, eller i ett <b>vitt hörn</b> för att göra det större eller mindre. Filmen behåller sin storlek och proportionerna bevaras, så ett mindre område blir en inzoomning och ett större en utzoomning. Ramen är då lite tjockare och tar emot musklick, därför är det av från början.</p>
<h2>Bildstudio (redigera valfri bild)</h2>
<p><b>Öppna snabbt:</b> klicka på <b>Bildstudio</b> längst upp till höger i fönstret eller tryck <b>Ctrl+I</b>. Bilden du tittar på öppnas i Bildstudion; om ingen bild är öppen får du välja en fil. Med pilen på knappen väljer du en fil eller bilden i urklipp i stället. Du kan också använda knappen på startsidan, eller högerklicka på en flik eller på en bild i panelen Bilder.</p>
<p><b>Arkiv &gt; Bildstudio (redigera valfri bild)...</b> öppnar en ny flik där du laddar <i>valfri</i> bild (från fil, urklipp, eller <i>Arkiv &gt; Öppna den här bilden i Bildstudion</i> för bilden i aktuell flik). Allt annat i SnapStudio finns kvar &ndash; det här är en extra plats för att redigera och hantera bilder. <i>Lägg i högerpanelen</i> sparar den redigerade bilden i panelen till höger. Till höger om bilden finns:</p>
<ul><li><b>Justeringar:</b> ljusstyrka, kontrast, mättnad, högdagrar, skuggor, vitbalans, tint, skärpa (USM), klarhet, dehaze, vinjett, sepia, korn och färgton &ndash; visas live. Dubbelklicka på ett reglage för att nollställa det. <i>Verkställ justeringarna i bilden</i> gör dem permanenta (Ctrl+Z ångrar); spara, kopiera och exportera tar alltid med dem.</li>
<li><b>Före / efter:</b> håll in knappen överst i panelen för att se bilden före dina ändringar. <b>Ctrl+Z</b> och <b>Ctrl+Y</b> ångrar och gör om även varje enskild justering.</li>
<li><b>Autokorrigera:</b> ett klick rättar ljus, kontrast och vitbalans utifrån bildens egna värden, utan AI. Resultatet syns under <i>Nivåer och kurvor</i>, där du kan finjustera det.</li>
<li><b>Nivåer och kurvor:</b> histogrammet visar tonerna i resultatet och hur mycket som blivit helt svart eller helt vitt. Klicka på kurvan för att lägga till en punkt och dra den uppåt (ljusare) eller nedåt (mörkare); dubbelklicka eller högerklicka på en punkt för att ta bort den. De tre handtagen under ställer in svart, mellanton och vitt. Välj <i>Röd</i>, <i>Grön</i> eller <i>Blå</i> för att ändra en färg.</li>
<li><b>Brusreducering:</b> ett reglage under <i>Justeringar</i> som jämnar ut brus i mörka och korniga bilder men behåller kanterna. Det mäter själv hur mycket brus bilden har. Stora bilder visas förminskade, så bruset kan se svagare ut där än i den färdiga filen.</li>
<li><b>En färg i taget:</b> välj en färg, eller klicka på <i>Välj i bilden</i>, och ändra dess nyans, mättnad och ljushet &ndash; till exempel bara det blå i himlen. Gråtoner påverkas inte.</li>
<li><b>Del av bilden:</b> klicka på <i>Måla område</i> och måla, eller markera något med <i>Markera område (F)</i> och klicka på <i>Från markering</i>. Därefter ändrar alla justeringar bara den delen. <i>Klar med området</i> gör ändringarna till en del av bilden, och du kan gå vidare med nästa område. Justeringar du redan gjort för hela bilden behålls.</li>
<li><b>Lagningspensel:</b> måla över damm, fläckar, repor och små föremål så ersätts de med struktur från ytan intill. Alt+klicka först om du själv vill välja varifrån. Den passar bäst för små saker; stora föremål mot en rörig bakgrund blir sällan bra. Skift + mushjulet ändrar penselns storlek, Esc lägger undan penseln.</li>
<li><b>Mina förval:</b> spara dina justeringar under ett namn och använd dem igen. <i>Använd på flera bilder...</i> kör ett förval på många filer samtidigt; originalen ändras aldrig.</li>
<li><b>Räta upp / perspektiv...</b> (också under <i>Bild &gt; Rotera / vänd</i>): dra en linje längs något som ska vara vågrätt eller lodrätt så vrids bilden rätt, eller ställ in vinkeln själv. Välj <i>Perspektiv</i> och dra de fyra hörnen för att platta till ett fotat dokument, en skylt eller en skärm.</li>
<li><b>Beskär, rotera, storlek:</b> beskärning med proportionerna 1:1, 3:4, 4:3, 16:9, 9:16, 3:2, 2:3 eller fri, rotera 90&deg;, vänd, ändra storlek med låst proportion.</li>
<li><b>Skärpa och förstora (AI)...</b> (också under <i>Bild</i>-menyn): en AI-modell på din egen dator återskapar kanter och detaljer. Skärp i samma storlek eller förstora 2x, 3x, 4x eller till egen bredd. Dra i den vita linjen för att jämföra före och efter, och ställ in <i>Styrka</i> och <i>Brusreducering</i>. Kräver varken internet eller Gemini-nyckel. AI:n gissar detaljer som saknas, så mycket liten text kan bli fel &ndash; välj då <i>Klassisk</i>. Med grafikkort går det fortare; stora bilder på bara processorn kan ta flera minuter, och Avbryt stoppar när som helst.</li>
<li><b>AI (Gemini):</b> AI-skärpa, autooptimera, exponering och färg ställer in reglagen åt dig; motiv-, teknisk och komplett analys samt förbättringsförslag; <i>AI kreativ redigering</i> gör det du skriver (beskära, rundade hörn, ram, text, logga ovanpå ...); <i>AI stil / filmlook</i> och <i>AI fixa problem</i>. Skriv önskemål i instruktionsfältet och bifoga en referensbild eller textfil (eller en bild-URL) om AI:n ska använda den. Kräver en Gemini-nyckel (Inställningar &gt; Gemini AI). AI:n väljer bara värden och åtgärder ur en fast lista &ndash; den kör aldrig kod på din dator.</li>
<li><b>Exportera:</b> PNG, JPEG, WebP, BMP eller TIFF med kvalitet, upplösning, DPI och 8 eller 16 bitar per kanal (16 bitar ger filformatet, inte mer bilddetaljer).</li></ul>
<h2>Inspelning</h2>
<p><b>Paus:</b> klicka på <b>⏸ Paus</b> i inspelningsfältet (eller tryck Ctrl+Shift+F10) för att hoppa över en stund där inget intressant händer. Klicka <b>▶ Fortsätt</b> så fortsätter inspelningen på samma yta; pausen klipps bort ur både bild och ljud, så videon får inget hack.</p>
<p>Fånga &gt; Spela in område som MP4 (eller inspelningstangenten). Under <b>Inställningar &gt; Inspelning</b> kan du slå på:</p>
<ul><li><b>Systemljud</b> (det du hör) och/eller <b>mikrofon</b> - kräver det valfria paketet <code>soundcard</code> (<code>pip install soundcard</code>).</li>
<li><b>Muspekare</b> och <b>klickringar</b> (gul = vänster, blå = höger).</li>
<li><b>Kortkommandon</b> visas som en etikett (Ctrl+C, Enter, F5 ...). "Allt jag skriver" visar även vanlig text - använd aldrig det när du skriver lösenord.</li></ul>
<p>Ljud finns bara för MP4. Öppna den färdiga inspelningen i videoeditorn för att lägga till text, pilar med mera.</p>"""),
("video_ai", "Video: följ objekt och dölj text", """<h2>Följ objekt</h2>
<p>Lägg en oskärpa, ruta eller pil över något som rör sig, gå till ett ögonblick där den ligger rätt, markera den och tryck <b>Följ objekt</b>.
Objektet följer sedan bildinnehållet så länge det visas. Glider det iväg: flytta spelhuvudet dit det blir fel och dra objektet på plats -
rättelsen sparas. <b>Sluta följa</b> tar bort spårningen.</p>
<h2>Dölj text</h2>
<p><b>Dölj text...</b> söker igenom videon med OCR och gör personnummer, e-postadresser, IP, telefon- och kortnummer eller egna ord suddiga, bara medan de syns.
Kontrollera alltid resultatet - OCR kan missa saker.</p>
<p>Gemini-planen "Dölj ansikten / skyltar" kan också låta rutorna följa objekten automatiskt (kryssa i rutan i planfönstret).</p>"""),
("guide", "Steg-för-steg-guider", """<h2>Steg-för-steg-guide</h2>
<ol><li>Fånga &gt; <b>Steg-för-steg-guide...</b> (Ctrl+Shift+T). SnapStudio göms och ett litet fält visas.</li>
<li>Klicka dig igenom programmet. Varje klick fångas (fönstret under klicket, eller hela skärmen) med en numrerad röd markering.
<i>Fånga steg nu</i> lägger till ett steg utan klick.</li>
<li>Tryck <b>Klar</b>. I granskningsfönstret kan du ändra rubriker och texter, ändra ordning, ta bort, lägga till bilder eller trycka
<b>Skriv texterna med Gemini</b> (den tittar på varje skärmbild och skriver rubriker och instruktioner på ditt språk).</li>
<li>Spara som <b>HTML</b> (en fil med bilderna inbyggda), <b>PDF</b> eller <b>Markdown</b> (mapp med bilder).</li></ol>
<p>Tips: skriv först vad guiden handlar om i ämnesfältet - då blir texterna bättre.</p>"""),
("language", "Språk", """<h2>Språk</h2><p>Inställningar &gt; Allmänt &gt; <b>Språk</b>. Ändringen gäller direkt för hela appen och denna hjälp.
För att lägga till ett språk: kopiera <code>lang/sv.json</code> till <code>lang/xx.json</code> och översätt värdena.</p>"""),
("trouble", "Felsökning", """<h2>Felsökning</h2>
<ul><li><b>Ingen nyckel / nyckeln nekas:</b> klistra in den igen under Inställningar &gt; Gemini AI och tryck Testa.</li>
<li><b>Modellen finns inte (404):</b> tryck Uppdatera modeller och välj en ur listan.</li>
<li><b>För många anrop (429):</b> gratiskvoten är slut - vänta eller slå på fakturering hos Google.</li>
<li><b>Bildskapande misslyckas:</b> din nyckel/region kanske inte tillåter bildmodeller. Prova en annan bildmodell.</li>
<li><b>Print Screen gör inget:</b> stäng av Windows "Använd Print Screen-knappen för att öppna skärmklippet".</li></ul>"""),
]

TOPICS = {"en": EN, "sv": SV}


def topics(lang):
    return TOPICS.get(lang) or EN
