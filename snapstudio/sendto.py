"""Send the current image to Word, PowerPoint, Excel or Outlook (Windows, through the program's COM interface).
No extra packages: a short PowerShell script talks to the Office program that is already open (or starts it)."""
import os
import subprocess
import sys
import tempfile

IS_WIN = sys.platform == "win32"

_COMMON = r'''
$ErrorActionPreference = "Stop"
function Get-App($prog) {
  try { return [Runtime.InteropServices.Marshal]::GetActiveObject($prog) } catch { return New-Object -ComObject $prog }
}
$img = $env:SNAP_IMG
'''

SCRIPTS = {
    "word": _COMMON + r'''
$app = Get-App "Word.Application"
$app.Visible = $true
if ($app.Documents.Count -eq 0) { $null = $app.Documents.Add() }
$app.Activate()
$null = $app.Selection.InlineShapes.AddPicture($img, $false, $true)
''',
    "powerpoint": _COMMON + r'''
$app = Get-App "PowerPoint.Application"
$app.Visible = -1
if ($app.Presentations.Count -eq 0) { $null = $app.Presentations.Add() }
$pres = $app.ActivePresentation
$idx = $pres.Slides.Count + 1
try { $idx = $app.ActiveWindow.View.Slide.SlideIndex } catch {}
if ($pres.Slides.Count -eq 0) { $slide = $pres.Slides.Add(1, 12) } else { $slide = $pres.Slides($idx) }
$pic = $slide.Shapes.AddPicture($img, 0, -1, 0, 0)
$sw = $pres.PageSetup.SlideWidth; $sh = $pres.PageSetup.SlideHeight
$k = [Math]::Min(($sw * 0.9) / $pic.Width, ($sh * 0.9) / $pic.Height)
if ($k -lt 1) { $pic.LockAspectRatio = -1; $pic.Width = $pic.Width * $k }
$pic.Left = ($sw - $pic.Width) / 2; $pic.Top = ($sh - $pic.Height) / 2
''',
    "excel": _COMMON + r'''
$app = Get-App "Excel.Application"
$app.Visible = $true
if ($app.Workbooks.Count -eq 0) { $null = $app.Workbooks.Add() }
$cell = $app.ActiveCell
$null = $app.ActiveSheet.Shapes.AddPicture($img, 0, -1, $cell.Left, $cell.Top, -1, -1)
''',
    "outlook": _COMMON + r'''
$app = Get-App "Outlook.Application"
$mail = $app.CreateItem(0)
$null = $mail.Attachments.Add($img)
$mail.Subject = $env:SNAP_SUBJECT
$mail.Display()
''',
}


def available() -> bool:
    return IS_WIN


def send(target: str, img, subject: str = "Screenshot") -> tuple:
    """img is a QImage. Returns (ok, message)."""
    if not IS_WIN:
        return False, "Send to Office works on Windows only."
    if target not in SCRIPTS:
        return False, "Unknown target."
    fd, path = tempfile.mkstemp(prefix="snapstudio_", suffix=".png")
    os.close(fd)
    if not img.save(path, "PNG"):
        return False, "Could not write the temporary picture."
    env = dict(os.environ, SNAP_IMG=path, SNAP_SUBJECT=subject)
    cmd = ["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-Command", SCRIPTS[target]]
    try:
        r = subprocess.run(cmd, env=env, capture_output=True, timeout=60, creationflags=0x08000000)
    except Exception as e:  # noqa
        return False, str(e)
    if r.returncode != 0:
        err = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        return False, (err[0] if err else "The Office program did not accept the picture.")[:200]
    return True, "Sent."
