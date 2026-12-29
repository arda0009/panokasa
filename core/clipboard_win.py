"""Win32 clipboard monitor, foreground app tracker, and auto-paste injector."""

from __future__ import annotations

import ctypes
import io
import os
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

from PIL import Image, ImageGrab

from core.classifier import classify_text
from core.ocr_win import extract_text_from_image
from core.storage import Storage

CF_UNICODETEXT = 13
CF_DIB = 8
GMEM_MOVEABLE = 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
VK_CONTROL = 0x11
VK_V = 0x56
KEYEVENTF_KEYUP = 0x0002


def _setup_win32() -> tuple[Any, Any]:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.argtypes = []
    user32.EmptyClipboard.argtypes = []
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    user32.GetClipboardSequenceNumber.argtypes = []
    user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]

    kernel32.GlobalLock.argtypes = [wintypes.HANDLE]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HANDLE]
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    return user32, kernel32


def get_foreground_info() -> tuple[int, str]:
    """Return (hwnd, process_exe_name) of current active window."""
    if os.name != "nt":
        return 0, ""
    try:
        user32, kernel32 = _setup_win32()
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return 0, ""
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name = ""
        if pid.value:
            hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if hproc:
                try:
                    buf = ctypes.create_unicode_buffer(512)
                    size = wintypes.DWORD(512)
                    if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                        proc_name = Path(buf.value).name
                finally:
                    kernel32.CloseHandle(hproc)
        return int(hwnd), proc_name
    except Exception:
        return 0, ""


def read_clipboard_text() -> str | None:
    """Safely read Unicode text from Windows clipboard."""
    if os.name != "nt":
        return None
    user32, kernel32 = _setup_win32()
    if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return None
    for _ in range(4):
        if user32.OpenClipboard(None):
            try:
                handle = user32.GetClipboardData(CF_UNICODETEXT)
                if not handle:
                    return None
                ptr = kernel32.GlobalLock(handle)
                if not ptr:
                    return None
                try:
                    return ctypes.wstring_at(ptr)
                finally:
                    kernel32.GlobalUnlock(handle)
            finally:
                user32.CloseClipboard()
        time.sleep(0.03)
    return None


def write_clipboard_text(text: str) -> bool:
    """Write Unicode text into Windows clipboard."""
    if os.name != "nt":
        return False
    user32, kernel32 = _setup_win32()
    encoded = (text + "\0").encode("utf-16-le")
    for _ in range(5):
        if user32.OpenClipboard(None):
            try:
                user32.EmptyClipboard()
                hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
                if not hmem:
                    return False
                ptr = kernel32.GlobalLock(hmem)
                if not ptr:
                    return False
                try:
                    ctypes.memmove(ptr, encoded, len(encoded))
                finally:
                    kernel32.GlobalUnlock(hmem)
                user32.SetClipboardData(CF_UNICODETEXT, hmem)
                return True
            finally:
                user32.CloseClipboard()
        time.sleep(0.03)
    return False


def write_clipboard_image(image_path: Path) -> bool:
    """Write a PNG file onto Windows clipboard as CF_DIB."""
    if os.name != "nt" or not image_path.is_file():
        return False
    user32, kernel32 = _setup_win32()
    with Image.open(image_path) as im:
        rgb = im.convert("RGB")
        buf = io.BytesIO()
        rgb.save(buf, format="BMP")
        dib_bytes = buf.getvalue()[14:]  # Strip BITMAPFILEHEADER -> BITMAPINFOHEADER+pixels

    for _ in range(5):
        if user32.OpenClipboard(None):
            try:
                user32.EmptyClipboard()
                hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(dib_bytes))
                if not hmem:
                    return False
                ptr = kernel32.GlobalLock(hmem)
                if not ptr:
                    return False
                try:
                    ctypes.memmove(ptr, dib_bytes, len(dib_bytes))
                finally:
                    kernel32.GlobalUnlock(hmem)
                user32.SetClipboardData(CF_DIB, hmem)
                return True
            finally:
                user32.CloseClipboard()
        time.sleep(0.03)
    return False


def focus_and_paste(target_hwnd: int) -> bool:
    """Restore focus to target window and send Ctrl+V."""
    if os.name != "nt" or not target_hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        user32.ShowWindow(target_hwnd, 9)  # SW_RESTORE if minimized
        user32.SetForegroundWindow(target_hwnd)
        time.sleep(0.14)
        user32.keybd_event(VK_CONTROL, 0, 0, 0)
        user32.keybd_event(VK_V, 0, 0, 0)
        time.sleep(0.02)
        user32.keybd_event(VK_V, 0, KEYEVENTF_KEYUP, 0)
        user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
        return True
    except Exception:
        return False


class ClipboardMonitor:
    """Polls Win32 clipboard sequence counter safely in a background thread."""

    def __init__(self, storage: Storage) -> None:
        self.storage = storage
        self.paused = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_seq = -1
        self._suppressed_digest: str = ""
        self._suppress_until: float = 0.0
        self.last_target_hwnd: int = 0

    def suppress_next(self, digest: str, ttl: float = 2.5) -> None:
        self._suppressed_digest = digest
        self._suppress_until = time.time() + ttl

    def capture_target_hwnd(self) -> None:
        hwnd, _ = get_foreground_info()
        if not hwnd or os.name != "nt":
            return
        try:
            buf = ctypes.create_unicode_buffer(256)
            ctypes.windll.user32.GetWindowTextW(hwnd, buf, 256)
            if "panokasa" in buf.value.lower():
                return
        except Exception:
            pass
        self.last_target_hwnd = hwnd

    def start(self) -> None:
        if os.name != "nt":
            return
        user32, _ = _setup_win32()
        self._last_seq = int(user32.GetClipboardSequenceNumber())
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        user32, _ = _setup_win32()
        while not self._stop.is_set():
            try:
                seq = int(user32.GetClipboardSequenceNumber())
                if seq != self._last_seq:
                    self._last_seq = seq
                    if not self.paused:
                        self._handle_change()
            except Exception:
                pass
            time.sleep(0.28)

    def _handle_change(self) -> None:
        settings = self.storage.get_settings()
        _, source_app = get_foreground_info()

        text = read_clipboard_text()
        if text is not None and text.strip():
            digest = self.storage.compute_digest("text", text)
            if digest == self._suppressed_digest and time.time() < self._suppress_until:
                return

            info = classify_text(text)
            if info.is_sensitive and settings.get("ignore_sensitive"):
                return

            self.storage.add_clip(
                kind=info.kind,
                lang=info.lang,
                source_app=source_app,
                content=text,
                preview=info.preview,
                meta=info.domain_or_meta,
                is_sensitive=1 if info.is_sensitive else 0,
            )
            return

        # Try image capture (e.g. Win+Shift+S screenshots)
        try:
            clip_img = ImageGrab.grabclipboard()
        except Exception:
            clip_img = None

        if isinstance(clip_img, Image.Image):
            buf = io.BytesIO()
            clip_img.save(buf, format="PNG")
            png_bytes = buf.getvalue()
            digest = self.storage.compute_digest("image", "", raw_bytes=png_bytes)
            if digest == self._suppressed_digest and time.time() < self._suppress_until:
                return

            fname = f"clip_{int(time.time() * 1000)}.png"
            out_path = self.storage.images_dir / fname
            out_path.write_bytes(png_bytes)
            w, h = clip_img.size
            clip_id = self.storage.add_clip(
                kind="image",
                lang="png",
                source_app=source_app or "Ekran Alıntısı",
                content="",
                preview=f"Ekran Görüntüsü ({w}×{h})",
                image_file=fname,
                meta=f"{w}×{h} PNG",
                raw_bytes=png_bytes,
            )

            if settings.get("enable_ocr", True):
                def _run_ocr() -> None:
                    ocr = extract_text_from_image(out_path)
                    if ocr:
                        self.storage.update_ocr_text(clip_id, ocr)

                threading.Thread(target=_run_ocr, daemon=True).start()
