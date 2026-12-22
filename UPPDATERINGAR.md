# SnapStudio – uppdateringsfil

Baslinje: SnapStudio_kallkod_del1.zip (alla 66 filer, version 2026-12-20, inkl. Bildstudio).

Den här zipen innehåller bara filer som ändrats eller tillkommit efter baslinjen. Packa upp den
ovanpå projektet (samma mappstruktur) – nyare filer ersätter äldre. Varje ny version innehåller
allt nytt sedan baslinjen, så du behöver bara den senaste.

## Ändringslogg
### 2026-12-21 – Markera del av bild i editorn
- Nytt verktyg **Markera område (F)** i verktygspanelen till vänster, fungerar på alla bilder i editorn (även öppnade filer och Bildstudio).
- Former (väljs i egenskapsraden): Rektangel, Kvadrat, Ellips, Cirkel, Frihand, Polygonlasso, Trollstav (med Tolerans) och Smartgrab (hittar knappen/panelen/bilden under musen, mushjulet = större/mindre).
- Formerna nås också via pilen på verktygsknappen, och F en gång till byter till nästa form. Formvalet ligger först i egenskapsraden.
- Shift = lägg till i markeringen, Alt = dra ifrån, Esc = avmarkera.
- **Ctrl+C** med en markering kopierar den markerade delen (med dina markeringar, genomskinligt utanför runda/fria former) och sparar den som klipp i panelen Bilder till höger.
- Rad ovanför bilden: Kopiera och spara som klipp, Bara kopiera, Öppna i ny flik, Beskär till markering, Invertera, Avmarkera.
- Filer: snapstudio/selection.py (ny), editor.py, mainwindow.py, icons.py, help_content.py, lang/sv.json.

### 2026-12-21 – Stämplar och symboler hamnar nu på bilden
- **Stämplar och symboler (K)** gjorde ingenting: när du klickade på en symbol stängdes rutan men inget placerades. Orsak: en kontroll som inte fungerar i nyare PySide6 (`d.Accepted`) kraschade tyst. Nu placeras symbolen mitt i bilden, markerad så att du direkt kan flytta, skala och rotera den.
- Efter att en stämpel placerats byts verktyget till Markera, så nästa klick flyttar stämpeln i stället för att rita med det förra verktyget.
- Samma fel rättat i **Spara som** för JPG/WebP: kvalitetsrutan kraschade på samma sätt och filen sparades inte.
- Filer: mainwindow.py.

### 2026-12-21 – Snabbare väg till Bildstudion
- Ny knapp **Bildstudio** längst upp till höger i fönstret, alltid synlig, och kortkommandot **Ctrl+I**. Bilden du tittar på öppnas direkt i Bildstudion; om ingen bild är öppen får du välja en fil.
- Pilen på knappen: bilden i aktuell flik, välj en fil, eller bilden i urklipp.
- Ny knapp **Bildstudio - redigera valfri bild** på startsidan.
- Högerklicka på en bild i panelen Bilder > **Öppna i Bildstudion**, eller högerklicka på en flik > **Öppna den här bilden i Bildstudion**.
- Menyvalen under Arkiv finns kvar. Bildstudion har fått en egen ikon, och hjälpen är uppdaterad.
- Filer: mainwindow.py, history.py, features.py, icons.py, help_content.py, lang/sv.json.

### 2026-12-21 – Skärpa och förstora med AI, direkt på datorn
- Nytt: **Skärpa och förstora (AI)...** i Bildstudion (under Storlek) och i menyn Bild. En AI-modell (Real-ESRGAN) återskapar kanter och detaljer. Inget internet och ingen Gemini-nyckel behövs, och inga bilder lämnar datorn.
- Skärp i samma storlek, eller förstora 2x, 3x, 4x eller till egen bredd (högst 100 miljoner pixlar).
- Förhandsvisning före/efter med linje att dra i, reglage för Styrka och Brusreducering, beräknad tid och Avbryt. Ctrl+Z ångrar.
- Metoden **Klassisk** (utan AI) är snabb, skärper utan breda ljusa kanter och fungerar även om AI-motorn saknas.
- Använder grafikkortet om det går, annars processorn (cirka 25 sekunder för 1920 x 1080 på 4 kärnor).
- AI:n gissar detaljer: mycket liten eller suddig text kan bli fel bokstäver. Kontrollera i förhandsvisningen.
- Kör `pip install -r requirements.txt` igen efter uppackningen (nytt paket: onnxruntime-directml, kräver Python 3.11+). exe-filen blir cirka 30 MB större.
- Testat på Linux med processor. Windows, grafikkort och exe-bygget är inte testade ännu; bygget på GitHub provar nu AI-motorn automatiskt.
- Filer: enhance.py, enhance_ui.py och models/ (nya), studio.py, mainwindow.py, __init__.py, help_content.py, lang/sv.json, requirements.txt, build.bat, .github/workflows/build.yml.

### 2026-12-21 – Kortkommandokrock rättad
- **Ctrl+Shift+O** var satt på både Öppna video och Känn igen text i bilden, så inget av dem fungerade pålitligt. Ctrl+Shift+O öppnar nu bara video, och **Känn igen text i bilden** har fått **Ctrl+T**.
- Filer: mainwindow.py.

### 2026-12-21 – Bildstudion: före/efter, autokorrigering, kurvor och räta upp (utan AI)
- **Före / efter:** håll in knappen överst i panelen för att se bilden före dina ändringar.
- **Ångra varje justering:** Ctrl+Z och Ctrl+Y gäller nu även reglagen, ett steg i taget. Ångrar du *Verkställ justeringarna* kommer reglagen tillbaka.
- **Autokorrigera:** ett klick rättar ljus, kontrast och vitbalans utifrån bildens egna värden. Resultatet kan finjusteras under Nivåer och kurvor.
- **Nivåer och kurvor:** histogram som visar resultatet direkt och hur mycket som är helt svart eller vitt, kurva med egna punkter, och handtag för svart, mellanton och vitt. För alla färger eller röd, grön och blå var för sig.
- **Räta upp / perspektiv...** (i Bildstudion och under Bild > Rotera / vänd): dra en linje längs horisonten eller en kant så vrids bilden rätt, eller dra fyra hörn för att platta till ett fotat dokument, en skylt eller en skärm.
- **Rättat fel:** bilder som sparades, kopierades eller exporterades från Bildstudion med reglagen ändrade fick justeringarna två gånger, så de blev för ljusa eller för skarpa. Nu blir filen som på skärmen. Text och pilar du lagt på bilden behåller sina färger.
- Filer: studio_tools.py (ny), studio.py, studio_engine.py, editor.py, mainwindow.py, help_content.py, lang/sv.json.

### 2026-12-21 – Bildstudion: förval, del av bilden, lagningspensel, brusreducering och en färg i taget (utan AI)
- **Mina förval:** spara dina justeringar under ett namn och använd dem igen. **Använd på flera bilder...** kör ett förval på många filer samtidigt. Originalen ändras aldrig; de nya filerna får _studio sist i namnet.
- **Del av bilden:** måla ett område med penseln eller använd en markering (Markera område, F). Därefter ändrar alla justeringar bara den delen. Mjuk kant, invertera, visa området i rött.
- **Lagningspensel:** måla över damm, fläckar, repor och små föremål så ersätts de med struktur från ytan intill. Alt+klicka för att själv välja varifrån. Bäst för små saker.
- **Brusreducering:** nytt reglage under Justeringar som jämnar ut brus men behåller kanter.
- **En färg i taget:** ändra nyans, mättnad och ljushet för bara en färg, till exempel det blå i himlen. Välj färgen i listan eller klicka på den i bilden.
- Skift + mushjulet ändrar penselns storlek, Esc lägger undan den. Ctrl+Z ångrar varje steg.
- Bildstudions högerpanel blir nu så bred som texten kräver, så att inget klipps.
- Med mycket stora bilder glöms de äldsta ångra-stegen tidigare för att spara minne.
- Filer: studio_local.py, studio_brush.py, studio_batch.py och studio_extra.py (nya), studio.py, studio_engine.py, studio_tools.py, enhance_ui.py, help_content.py, lang/sv.json.

### 2026-12-22 – Bildstudions justeringar i videoredigeraren
- Ny knapp **Justeringar** i videoredigeraren (eller **Ctrl+I**): alla reglage, nivåer och kurvor, en färg i taget och **Mina förval** från Bildstudion fungerar nu på film.
- Gäller hela filmen eller bara markerade klipp: sätt markörer (M), klicka på ett klipp på tidslinjen och dra i reglagen. Klipp med egna justeringar får en färgad rand. **Samma som filmen** tar bort dem.
- **Autokorrigera** räknar på flera rutor i filmen. **Före / efter**, Ctrl+Z och Ctrl+Y fungerar, och projektfiler (.snapproj) sparar justeringarna.
- Text, pilar och andra objekt behåller sina färger. Originalfilmen ändras aldrig, justeringarna kommer med när du exporterar.
- Brusreducering, klarhet, skärpa och korn visas när filmen är pausad, inte under uppspelning. De är alltid med i exporten men tar längre tid, mest brusreducering.
- Bildstudion kan öppna filmer: välj en videofil i dess öppna-ruta så hamnar du i videoredigeraren med justeringarna framme.
- Knapparna under filmen ligger nu på två rader, så att fönstret får plats på mindre skärmar, och de visas på svenska direkt när en film öppnas.
- Lagningspensel, perspektiv, "Del av bilden" och AI-skärpa finns fortfarande bara för stillbilder.
- Testat på Linux, inte på Windows.
- Filer: vidgrade.py och vidgrade_ui.py (nya), videoedit.py, videoengine.py, project.py, studio.py, studio_extra.py, mainwindow.py, help_content.py, lang/sv.json.

### 2026-12-22 – Klistra in bilder som objekt i en öppen bild
- En bild kan nu läggas ovanpå en öppen bild som ett **objekt**: flytta, ändra storlek, rotera, spegla, gör genomskinlig, duplicera, lägg längst fram eller bak, ta bort. Ctrl+Z ångrar.
- **Från panelen Bilder:** högerklicka på ett klipp > **Klistra in i den öppna bilden**, eller **Klistra in i en annan öppen bild** om flera flikar är öppna. Där finns också **Klistra in från urklipp i den öppna bilden**.
- **Från urklipp:** **Ctrl+Shift+V**, eller högerklicka i bilden > **Klistra in här**. Även bildfiler kopierade i Utforskaren fungerar. Ctrl+V öppnar som förut urklipp som en ny bild.
- **Från fil:** Redigera > **Infoga bild från fil...**
- Ny högerklicksmeny i själva bilden, med valen för det objekt du klickar på.
- Hörnen behåller proportionerna (Alt = fritt). En bild som skulle täcka allt visas först förminskad; **Återställ rotation / storlek / spegling** ger originalstorleken.
- Projektfiler (.snapproj) sparar inklistrade bilder som objekt. PNG och JPG innehåller den färdiga bilden. Äldre versioner av SnapStudio kan inte öppna projekt med inklistrade bilder.
- Oskärpa, förstoringsglas, färgpipetten, trollstaven, smartgrab, textläsning av område, översättning och automatisk maskering tar hänsyn till inklistrade bilder. Radergummit tar inte bort dem.
- Rotationshandtaget visas under objektet när det inte får plats ovanför.
- Fungerar även i Bildstudion och i videoredigeraren. Reglagen i Bildstudion ändrar bara bakgrundsbilden, inte den inklistrade.
- Testat på Linux, inte på Windows.
- Filer: items.py, editor.py, objclip.py, objxform.py, history.py, features.py, project.py, mainwindow.py, help_content.py, lang/sv.json.
