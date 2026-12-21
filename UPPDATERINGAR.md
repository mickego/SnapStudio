# SnapStudio – uppdateringsfil

Baslinje: SnapStudio_kallkod_del1.zip (alla 66 filer, version 2026-12-20, inkl. Bildstudio).

Den här zipen innehåller bara filer som ändrats eller tillkommit efter baslinjen. Packa upp den
ovanpå projektet (samma mappstruktur) – nyare filer ersätter äldre. Varje ny version innehåller
allt nytt sedan baslinjen, så du behöver bara den senaste.

## Ändringslogg
### 2026-12-21 – Markera del av bild i editorn
- Nytt verktyg **Markera område (F)** i verktygspanelen till vänster, fungerar på alla bilder i editorn (även öppnade filer och Bildstudio).
- Former (väljs i egenskapsraden): Rektangel, Kvadrat, Ellips, Cirkel, Frihand, Polygonlasso, Trollstav (med Tolerans) och Smartgrab (hittar knappen/panelen/bilden under musen, mushjulet = större/mindre).
- Shift = lägg till i markeringen, Alt = dra ifrån, Esc = avmarkera.
- **Ctrl+C** med en markering kopierar den markerade delen (med dina markeringar, genomskinligt utanför runda/fria former) och sparar den som klipp i panelen Bilder till höger.
- Rad ovanför bilden: Kopiera och spara som klipp, Bara kopiera, Öppna i ny flik, Beskär till markering, Invertera, Avmarkera.
- Filer: snapstudio/selection.py (ny), editor.py, mainwindow.py, icons.py, help_content.py, lang/sv.json.
