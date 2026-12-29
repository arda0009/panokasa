"""Desktop, System Tray & Global Hotkey launcher for PanoKasa."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser
from ctypes import wintypes
from pathlib import Path

from core.clipboard_win import ClipboardMonitor
from core.server import start_server
from core.storage import Storage
from core.tray import TrayController

BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
UI_DIR = BASE_DIR / "ui"
ICON_PATH = BASE_DIR / "assets" / "icon.ico"


def _find_edge_or_chrome() -> str | None:
    """Locate Edge or Chrome for dedicated Spotlight-style app window."""
    candidates = [
        os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return shutil.which("msedge") or shutil.which("chrome")


def _app_profile_dir() -> str:
    if getattr(sys, "frozen", False):
        base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "PanoKasa"
    else:
        base = Path(__file__).resolve().parent / "data"
    profile = base / "app_profile"
    try:
        profile.mkdir(parents=True, exist_ok=True)
        return str(profile)
    except OSError:
        return tempfile.mkdtemp(prefix="panokasa_profile_")


def _find_panokasa_window() -> int:
    """Find open PanoKasa app window HWND by title."""
    if os.name != "nt":
        return 0
    found = [0]
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd: wintypes.HWND, lparam: int) -> bool:
        if ctypes.windll.user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            ctypes.windll.user32.GetWindowTextW(hwnd, buf, 256)
            if "panokasa" in buf.value.lower():
                found[0] = int(hwnd)
                return False
        return True

    ctypes.windll.user32.EnumWindows(EnumProc(_cb), 0)
    return found[0]


def _set_autostart(enable: bool) -> None:
    """Register or remove Windows HKCU Run autostart entry silently."""
    if os.name != "nt":
        return
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                if getattr(sys, "frozen", False):
                    cmd = f'"{sys.executable}" --minimized'
                else:
                    cmd = f'"{sys.executable}" "{Path(__file__).resolve()}" --minimized'
                winreg.SetValueEx(key, "PanoKasa", 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, "PanoKasa")
                except FileNotFoundError:
                    pass
    except Exception:
        pass


def main() -> int:
    """Boot storage, clipboard watcher, localhost API, and system tray."""
    minimized = "--minimized" in sys.argv
    storage = Storage()
    settings = storage.get_settings()
    monitor = ClipboardMonitor(storage=storage)
    exit_event = threading.Event()
    tray_ref: list[TrayController | None] = [None]
    window_lock = threading.Lock()
    active_proc: list[subprocess.Popen[bytes] | None] = [None]
    url_holder = [""]

    def hide_ui_window() -> None:
        hwnd = _find_panokasa_window()
        if hwnd and os.name == "nt":
            ctypes.windll.user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE

    def open_ui_window() -> None:
        monitor.capture_target_hwnd()
        url = url_holder[0]
        if not url:
            return
        with window_lock:
            existing_hwnd = _find_panokasa_window()
            if existing_hwnd and os.name == "nt":
                ctypes.windll.user32.ShowWindow(existing_hwnd, 9)  # SW_RESTORE
                ctypes.windll.user32.SetForegroundWindow(existing_hwnd)
                return

            if active_proc[0] is not None and active_proc[0].poll() is None:
                return

            exe = _find_edge_or_chrome()
            if exe:
                active_proc[0] = subprocess.Popen(
                    [
                        exe,
                        f"--app={url}",
                        f"--user-data-dir={_app_profile_dir()}",
                        "--no-first-run",
                        "--no-default-browser-check",
                        "--window-size=940,620",
                    ]
                )
            else:
                webbrowser.open(url)

    def toggle_pause() -> bool:
        monitor.paused = not monitor.paused
        return monitor.paused

    def shutdown() -> None:
        monitor.stop()
        exit_event.set()

    def rebind_hotkey(spec: str) -> tuple[bool, str]:
        tray = tray_ref[0]
        if tray:
            return tray.rebind_hotkey(spec)
        return True, spec

    server, url = start_server(
        ui_dir=UI_DIR,
        storage=storage,
        monitor=monitor,
        rebind_hotkey=rebind_hotkey,
        on_hide_window=hide_ui_window,
        on_autostart_change=_set_autostart,
    )
    url_holder[0] = url

    tray = TrayController(
        icon_path=ICON_PATH if ICON_PATH.is_file() else None,
        initial_hotkey=str(settings.get("hotkey", "Alt+S")),
        on_open=open_ui_window,
        on_toggle_pause=toggle_pause,
        on_exit=shutdown,
    )
    tray_ref[0] = tray
    tray.start()
    monitor.start()

    if not minimized:
        open_ui_window()
    else:
        tray.show_balloon("PanoKasa Nöbette", f"{settings.get('hotkey', 'Alt+S')} ile pano hafızanı her an açabilirsin.")

    try:
        exit_event.wait()
    except KeyboardInterrupt:
        pass
    finally:
        monitor.stop()
        tray.stop()
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
