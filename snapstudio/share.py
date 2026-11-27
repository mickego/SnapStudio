"""Sharing helpers: copy file to clipboard, HTTP upload, Home Assistant notification, e-mail."""
import json
import mimetypes
import os
import urllib.parse
import urllib.request
import uuid

from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtGui import QDesktopServices, QImage
from PySide6.QtWidgets import QApplication


def copy_file(path: str, img: QImage | None = None):
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(path)])
    if img is not None:
        md.setImageData(img)
    QApplication.clipboard().setMimeData(md)


def upload_http(path: str, s: dict) -> str:
    url = s.get("upload_url", "").strip()
    if not url:
        raise RuntimeError("Set the upload URL in Settings > Share first.")
    field = s.get("upload_field") or "file"
    headers = {}
    if s.get("upload_headers", "").strip():
        headers = json.loads(s["upload_headers"])
    boundary = uuid.uuid4().hex
    ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
    with open(path, "rb") as f:
        data = f.read()
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{os.path.basename(path)}\"\r\n"
            f"Content-Type: {ctype}\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    headers.update({"Content-Type": f"multipart/form-data; boundary={boundary}", "User-Agent": "SnapStudio"})
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        text = r.read().decode("utf-8", "replace").strip()
    key = (s.get("response_key") or "").strip()
    if key:
        cur = json.loads(text)
        for part in key.split("."):
            cur = cur[int(part)] if isinstance(cur, list) else cur[part]
        return str(cur)
    return text


def ha_notify(s: dict, title: str, message: str):
    base = s.get("ha_url", "").strip().rstrip("/")
    token = s.get("ha_token", "").strip()
    service = (s.get("ha_service") or "notify").strip()
    if not base or not token:
        raise RuntimeError("Set the Home Assistant URL and token in Settings > Share first.")
    if not service.startswith("notify"):
        service = "notify." + service
    domain, name = service.split(".", 1)
    req = urllib.request.Request(f"{base}/api/services/{domain}/{name}",
                                 data=json.dumps({"title": title, "message": message}).encode(),
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()


def mail(subject: str, body: str):
    QDesktopServices.openUrl(QUrl("mailto:?subject=" + urllib.parse.quote(subject) + "&body=" + urllib.parse.quote(body)))
