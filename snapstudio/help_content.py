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
<h2>Projects</h2>
<p><b>File &gt; Save project...</b> (Ctrl+Shift+P) saves an image or video with all objects, timing, trim, speed and zoom to a <b>.snapproj</b> file. Open it with <b>File &gt; Open project...</b> (Ctrl+Alt+O), by double-clicking the file in the Open dialog or by dragging it into the window. A video project links to the video file - keep them together.</p>"""),
("tools", "Drawing tools and copying objects", """<h2>Drawing tools</h2>
<h2>Resize, rotate and mirror</h2>
<p>Select any object (pen stroke, text, line, shape ...) and a frame with handles appears. Drag a <b>corner</b> to resize (hold <b>Alt</b> to stretch freely), a <b>side handle</b> to stretch, and the <b>round handle on top</b> to rotate (hold <b>Shift</b> for 15° steps). Drag the object itself to move it. Under <b>Edit &gt; Object: rotate / mirror</b> you find 90° rotation, rotate by angle, mirror horizontally / vertically and reset. Blur and spotlight boxes cannot be rotated.</p>
<h2>Brushes (pen and marker)</h2>
<p>With the Pen (P) or Marker (M) tool, pick a <b>brush</b> in the property bar. Pen brushes: Pen, Felt-tip, <b>Pencil</b>, <b>Chalk</b>, <b>Crayon</b>, <b>Charcoal</b>, <b>Airbrush</b>, <b>Watercolour</b>, <b>Calligraphy</b>, <b>Neon glow</b>, Dashed and Dotted. Marker brushes: flat, round and textured highlighter. <b>Width</b> (1-200) sets the size; <b>Opacity</b> makes it more transparent. Select a stroke to change its brush, size or colour afterwards.</p>
<ul><li><b>Curve (J)</b> and <b>Polygon (G):</b> click point after point, double-click or press Enter to finish (Esc cancels, Shift keeps angles).
Drag the small squares afterwards to reshape. Polygons can be filled.</li>
<li><b>Spotlight (S) / oval (Z):</b> drag a box - everything outside it is darkened. Opacity sets how dark.</li>
<li><b>Smart eraser (Q):</b> drag over objects to remove them. Pen strokes are cut only where you touch them.</li></ul>
<h2>Copy objects between tabs</h2>
<p>Select objects, press <b>Ctrl+Shift+C</b>, go to another image or video tab and press <b>Ctrl+Shift+V</b>.
Works between images and videos (timing is kept video to video).</p>"""),
("record", "Screen recording with sound", """<h2>Recording</h2>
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
<h2>Projekt</h2>
<p><b>Arkiv &gt; Spara projekt...</b> (Ctrl+Shift+P) sparar en bild eller video med alla objekt, tider, klipp, hastighet och zoom i en <b>.snapproj</b>-fil. Öppna den med <b>Arkiv &gt; Öppna projekt...</b> (Ctrl+Alt+O), via Öppna-dialogen eller genom att dra in filen i fönstret. Ett videoprojekt pekar på videofilen – håll dem tillsammans.</p>"""),
("tools", "Ritverktyg och kopiera objekt", """<h2>Ritverktyg</h2>
<h2>Ändra storlek, rotera och spegla</h2>
<p>Markera valfritt objekt (penselstreck, text, linje, form ...) så visas en ram med handtag. Dra i ett <b>hörn</b> för att ändra storlek (håll <b>Alt</b> för fri sträckning), i ett <b>sidhandtag</b> för att sträcka, och i det <b>runda handtaget ovanför</b> för att rotera (håll <b>Shift</b> för 15°-steg). Dra i själva objektet för att flytta det. Under <b>Redigera &gt; Objekt: rotera / spegla</b> finns 90° rotation, rotera med vinkel, spegla horisontellt / vertikalt och återställ. Oskärpa och spotlight kan inte roteras.</p>
<h2>Penslar (penna och markör)</h2>
<p>Med Penna (P) eller Markör (M) väljer du en <b>pensel</b> i egenskapsraden. Pennor: Penna, Tuschpenna, <b>Blyertspenna</b>, <b>Krita</b>, <b>Vaxkrita</b>, <b>Kol</b>, <b>Airbrush</b>, <b>Akvarell</b>, <b>Kalligrafi</b>, <b>Neonsken</b>, Streckad och Prickad. Markörer: plan, rund och texturerad överstrykare. <b>Bredd</b> (1-200) styr storleken och <b>Genomskinlighet</b> gör strecket svagare. Markera ett streck för att ändra pensel, storlek eller färg efteråt.</p>
<ul><li><b>Kurva (J)</b> och <b>Polygon (G):</b> klicka punkt för punkt, dubbelklicka eller tryck Enter för att avsluta (Esc avbryter, Shift håller vinklar).
Dra i de små rutorna efteråt för att forma om. Polygoner kan fyllas.</li>
<li><b>Spotlight (S) / rund (Z):</b> dra en ruta - allt utanför mörkas. Genomskinlighet styr hur mörkt.</li>
<li><b>Smart radergummi (Q):</b> dra över objekt för att ta bort dem. Pennstreck klipps bara där du rör dem.</li></ul>
<h2>Kopiera objekt mellan flikar</h2>
<p>Markera objekt, tryck <b>Ctrl+Shift+C</b>, gå till en annan bild- eller videoflik och tryck <b>Ctrl+Shift+V</b>.
Fungerar mellan bilder och videor (tider behålls från video till video).</p>"""),
("record", "Skärminspelning med ljud", """<h2>Inspelning</h2>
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
