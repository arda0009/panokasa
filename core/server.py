"""Localhost HTTP server & REST JSON API for PanoKasa UI."""

from __future__ import annotations

import json
import mimetypes
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from core.classifier import apply_transform, classify_text
from core.clipboard_win import (
    ClipboardMonitor,
    focus_and_paste,
    write_clipboard_image,
    write_clipboard_text,
)
from core.storage import Storage


def _serialize_clip(clip: dict[str, Any], hide_sensitive: bool) -> dict[str, Any]:
    out = dict(clip)
    if out.get("is_sensitive") and hide_sensitive:
        out["display_content"] = out.get("preview") or "••••••••"
        out["content"] = ""
        out["masked"] = True
    else:
        out["display_content"] = out.get("content") or ""
        out["masked"] = False
    if out.get("image_file"):
        out["image_url"] = f"/images/{urllib.parse.quote(out['image_file'])}"
    else:
        out["image_url"] = ""
    return out


def start_server(
    *,
    ui_dir: Path,
    storage: Storage,
    monitor: ClipboardMonitor,
    rebind_hotkey: Callable[[str], tuple[bool, str]],
    on_hide_window: Callable[[], None],
    on_autostart_change: Callable[[bool], None] | None = None,
) -> tuple[ThreadingHTTPServer, str]:
    """Start localhost ThreadingHTTPServer on an ephemeral port."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, data: Any, status: int = 200) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if path == "/api/clips":
                qs = urllib.parse.parse_qs(parsed.query)
                q = qs.get("q", [""])[0]
                cat = qs.get("cat", ["all"])[0]
                settings = storage.get_settings()
                hide_sens = bool(settings.get("hide_sensitive", True))
                items = [_serialize_clip(c, hide_sens) for c in storage.search_clips(q, cat)]
                self._send_json(
                    {
                        "items": items,
                        "stats": storage.stats(),
                        "paused": monitor.paused,
                        "settings": settings,
                    }
                )
                return

            if path == "/api/settings":
                self._send_json({"settings": storage.get_settings(), "paused": monitor.paused})
                return

            if path.startswith("/images/"):
                fname = urllib.parse.unquote(path[len("/images/") :])
                safe_name = Path(fname).name
                img_path = storage.images_dir / safe_name
                if img_path.is_file():
                    data = img_path.read_bytes()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)
                return

            # Static UI assets
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            target = (ui_dir / rel).resolve()
            if not str(target).startswith(str(ui_dir.resolve())) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return

            mime, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json()
            except Exception:
                self._send_json({"ok": False, "error": "Geçersiz JSON"}, 400)
                return

            if path in ("/api/copy", "/api/paste"):
                clip_id = int(body.get("id", 0))
                custom_text = body.get("override_text")
                clip = storage.get_clip(clip_id)
                if not clip and custom_text is None:
                    self._send_json({"ok": False, "error": "Kayıt bulunamadı"}, 404)
                    return

                ok = False
                if custom_text is not None:
                    digest = storage.compute_digest("text", str(custom_text))
                    monitor.suppress_next(digest)
                    ok = write_clipboard_text(str(custom_text))
                elif clip["kind"] == "image" and clip.get("image_file"):
                    img_path = storage.images_dir / clip["image_file"]
                    if img_path.is_file():
                        digest = storage.compute_digest("image", "", raw_bytes=img_path.read_bytes())
                        monitor.suppress_next(digest)
                        ok = write_clipboard_image(img_path)
                else:
                    raw = clip.get("content", "")
                    digest = storage.compute_digest("text", raw)
                    monitor.suppress_next(digest)
                    ok = write_clipboard_text(raw)

                pasted = False
                if ok and path == "/api/paste":
                    on_hide_window()
                    pasted = focus_and_paste(monitor.last_target_hwnd)

                self._send_json({"ok": ok, "pasted": pasted})
                return

            if path == "/api/reveal":
                clip_id = int(body.get("id", 0))
                clip = storage.get_clip(clip_id)
                if not clip:
                    self._send_json({"ok": False, "error": "Kayıt bulunamadı"}, 404)
                    return
                self._send_json({"ok": True, "content": clip.get("content", "")})
                return

            if path == "/api/add":
                text = str(body.get("content", ""))
                if not text.strip():
                    self._send_json({"ok": False, "error": "Boş metin eklenemez"}, 400)
                    return
                info = classify_text(text)
                clip_id = storage.add_clip(
                    kind=info.kind,
                    lang=info.lang,
                    source_app="Not",
                    content=text,
                    preview=info.preview,
                    meta=info.domain_or_meta,
                    is_pinned=1 if body.get("is_pinned", True) else 0,
                    is_sensitive=1 if info.is_sensitive else 0,
                )
                self._send_json({"ok": True, "id": clip_id})
                return

            if path == "/api/update":
                clip_id = int(body.get("id", 0))
                text = str(body.get("content", ""))
                info = classify_text(text)
                updated = storage.update_clip_content(
                    clip_id,
                    kind=info.kind,
                    lang=info.lang,
                    content=text,
                    preview=info.preview,
                    meta=info.domain_or_meta,
                    is_sensitive=1 if info.is_sensitive else 0,
                )
                if not updated:
                    self._send_json({"ok": False, "error": "Kayıt bulunamadı"}, 404)
                    return
                hide_sens = bool(storage.get_settings().get("hide_sensitive", True))
                self._send_json({"ok": True, "item": _serialize_clip(updated, hide_sens)})
                return

            if path == "/api/pin":
                clip_id = int(body.get("id", 0))
                updated = storage.toggle_pin(clip_id)
                if not updated:
                    self._send_json({"ok": False, "error": "Kayıt bulunamadı"}, 404)
                    return
                hide_sens = bool(storage.get_settings().get("hide_sensitive", True))
                self._send_json({"ok": True, "item": _serialize_clip(updated, hide_sens)})
                return

            if path == "/api/delete":
                clip_id = int(body.get("id", 0))
                ok = storage.delete_clip(clip_id)
                self._send_json({"ok": ok})
                return

            if path == "/api/clear":
                removed = storage.clear_unpinned()
                self._send_json({"ok": True, "removed": removed})
                return

            if path == "/api/transform":
                text = str(body.get("text", ""))
                action = str(body.get("action", ""))
                ok, result = apply_transform(text, action)
                self._send_json({"ok": ok, "result": result})
                return

            if path == "/api/pause":
                monitor.paused = not monitor.paused
                self._send_json({"ok": True, "paused": monitor.paused})
                return

            if path == "/api/settings":
                new_hotkey = body.get("hotkey")
                if isinstance(new_hotkey, str) and new_hotkey.strip():
                    ok, msg_or_norm = rebind_hotkey(new_hotkey.strip())
                    if not ok:
                        self._send_json({"ok": False, "error": msg_or_norm}, 400)
                        return
                    body["hotkey"] = msg_or_norm

                if "autostart" in body and on_autostart_change:
                    on_autostart_change(bool(body["autostart"]))

                saved = storage.save_settings(body)
                self._send_json({"ok": True, "settings": saved})
                return

            self.send_error(HTTPStatus.NOT_FOUND)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"
