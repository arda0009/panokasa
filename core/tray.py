"""Native Win32 System Tray icon and dynamic Global Hotkey controller."""

from __future__ import annotations

import ctypes
import os
import threading
from ctypes import wintypes
from pathlib import Path
from typing import Callable

WM_USER = 0x0400
WM_TRAY = WM_USER + 20
WM_REBIND_HOTKEY = WM_USER + 21
WM_COMMAND = 0x0111
WM_DESTROY = 0x0002
WM_HOTKEY = 0x0312
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002

NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NIF_INFO = 0x00000010
NIIF_INFO = 0x00000001

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040
TPM_LEFTALIGN = 0x0000
TPM_BOTTOMALIGN = 0x0020
MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800

ID_OPEN = 1001
ID_TOGGLE_PAUSE = 1002
ID_EXIT = 1003
HOTKEY_ID = 1

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

SPECIAL_VKS: dict[str, int] = {
    "SPACE": 0x20,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
    "HOME": 0x24,
    "END": 0x23,
    "UP": 0x26,
    "DOWN": 0x28,
    "LEFT": 0x25,
    "RIGHT": 0x27,
    **{f"F{i}": 0x6F + i for i in range(1, 13)},
}


def parse_hotkey(spec: str) -> tuple[int, int, str]:
    """Parse hotkey string like 'Alt+S' or 'Ctrl+Shift+V' -> (modifiers, vk, normalized)."""
    parts = [p.strip() for p in spec.split("+") if p.strip()]
    mods = 0
    norm_mods: list[str] = []
    key_token = ""

    for part in parts:
        upper = part.upper()
        if upper in {"ALT", "MENU"}:
            mods |= MOD_ALT
            if "Alt" not in norm_mods:
                norm_mods.append("Alt")
        elif upper in {"CTRL", "CONTROL"}:
            mods |= MOD_CONTROL
            if "Ctrl" not in norm_mods:
                norm_mods.append("Ctrl")
        elif upper == "SHIFT":
            mods |= MOD_SHIFT
            if "Shift" not in norm_mods:
                norm_mods.append("Shift")
        elif upper in {"WIN", "SUPER", "META"}:
            mods |= MOD_WIN
            if "Win" not in norm_mods:
                norm_mods.append("Win")
        else:
            key_token = upper

    if mods == 0 or not key_token:
        raise ValueError("Kısayolda en az bir yardımcı tuş (Alt/Ctrl/Shift) ve bir ana tuş olmalıdır.")

    if len(key_token) == 1 and ("A" <= key_token <= "Z" or "0" <= key_token <= "9"):
        vk = ord(key_token)
    elif key_token in SPECIAL_VKS:
        vk = SPECIAL_VKS[key_token]
        key_token = key_token.capitalize() if key_token == "SPACE" else key_token
    else:
        raise ValueError(f"Desteklenmeyen tuş: {key_token}")

    normalized = "+".join([*norm_mods, key_token])
    return mods | MOD_NOREPEAT, vk, normalized


class NOTIFYICONDATAW(ctypes.Structure):
    """Win32 NOTIFYICONDATAW structure."""

    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uTimeoutOrVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
    ]


WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSW(ctypes.Structure):
    """Win32 WNDCLASSW structure."""

    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class TrayController:
    """Runs Windows System Tray icon + live-rebindable RegisterHotKey message loop."""

    def __init__(
        self,
        icon_path: Path | None,
        initial_hotkey: str,
        on_open: Callable[[], None],
        on_toggle_pause: Callable[[], bool],
        on_exit: Callable[[], None],
    ) -> None:
        self.icon_path = icon_path
        self.current_hotkey = initial_hotkey
        self.on_open = on_open
        self.on_toggle_pause = on_toggle_pause
        self.on_exit = on_exit
        self.hwnd: wintypes.HWND | None = None
        self.hicon: wintypes.HICON | None = None
        self._wnd_proc_ref: WNDPROC | None = None
        self._thread: threading.Thread | None = None
        self._paused = False
        self._pending_hotkey: tuple[int, int, str] | None = None
        self._rebind_done = threading.Event()
        self._rebind_ok = False
        self._lock = threading.Lock()

    def start(self) -> None:
        if os.name != "nt":
            return
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if os.name != "nt" or not self.hwnd:
            return
        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        user32.UnregisterHotKey(self.hwnd, HOTKEY_ID)
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
        user32.PostMessageW(self.hwnd, WM_DESTROY, 0, 0)

    def rebind_hotkey(self, spec: str) -> tuple[bool, str]:
        """Validate and immediately re-register global hotkey on the tray window thread."""
        try:
            mods, vk, normalized = parse_hotkey(spec)
        except ValueError as exc:
            return False, str(exc)

        if os.name != "nt" or not self.hwnd:
            self.current_hotkey = normalized
            return True, normalized

        with self._lock:
            self._pending_hotkey = (mods, vk, normalized)
            self._rebind_done.clear()
            self._rebind_ok = False
            ctypes.windll.user32.PostMessageW(self.hwnd, WM_REBIND_HOTKEY, 0, 0)
            self._rebind_done.wait(timeout=2.0)
            if self._rebind_ok:
                self.current_hotkey = normalized
                self.update_tooltip(f"PanoKasa — {normalized} ile aç")
                return True, normalized
            return False, f"'{normalized}' başka bir program tarafından kullanılıyor olabilir."

    def update_tooltip(self, tip: str) -> None:
        if os.name != "nt" or not self.hwnd:
            return
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_TIP
        nid.szTip = tip[:127]
        ctypes.windll.shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def show_balloon(self, title: str, message: str) -> None:
        if os.name != "nt" or not self.hwnd:
            return
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_INFO
        nid.szInfoTitle = title[:63]
        nid.szInfo = message[:255]
        nid.dwInfoFlags = NIIF_INFO
        ctypes.windll.shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def _run_loop(self) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        shell32 = ctypes.windll.shell32

        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t

        hinst = kernel32.GetModuleHandleW(None)
        class_name = "PanoKasaTrayWnd"

        def wnd_proc(hwnd: wintypes.HWND, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_HOTKEY and wparam == HOTKEY_ID:
                threading.Thread(target=self.on_open, daemon=True).start()
                return 0
            if msg == WM_REBIND_HOTKEY:
                ok = False
                if self._pending_hotkey:
                    mods, vk, _ = self._pending_hotkey
                    user32.UnregisterHotKey(hwnd, HOTKEY_ID)
                    ok = bool(user32.RegisterHotKey(hwnd, HOTKEY_ID, mods, vk))
                    if not ok:
                        # Restore previous hotkey cleanly
                        try:
                            p_mods, p_vk, _ = parse_hotkey(self.current_hotkey)
                            user32.RegisterHotKey(hwnd, HOTKEY_ID, p_mods, p_vk)
                        except ValueError:
                            pass
                self._rebind_ok = ok
                self._rebind_done.set()
                return 0
            if msg == WM_TRAY:
                if lparam == WM_LBUTTONDBLCLK:
                    threading.Thread(target=self.on_open, daemon=True).start()
                    return 0
                if lparam == WM_RBUTTONUP:
                    self._show_menu(hwnd)
                    return 0
            elif msg == WM_COMMAND:
                cmd = wparam & 0xFFFF
                if cmd == ID_OPEN:
                    threading.Thread(target=self.on_open, daemon=True).start()
                elif cmd == ID_TOGGLE_PAUSE:
                    self._paused = self.on_toggle_pause()
                elif cmd == ID_EXIT:
                    self.stop()
                    threading.Thread(target=self.on_exit, daemon=True).start()
                return 0
            elif msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wnd_proc_ref = WNDPROC(wnd_proc)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wnd_proc_ref
        wc.hInstance = hinst
        wc.lpszClassName = class_name
        user32.RegisterClassW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(0, class_name, "PanoKasaTray", 0, 0, 0, 0, 0, None, None, hinst, None)
        self.hwnd = hwnd

        hicon = None
        if self.icon_path and self.icon_path.is_file():
            hicon = user32.LoadImageW(None, str(self.icon_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if not hicon:
            hicon = user32.LoadIconW(None, 32512)
        self.hicon = hicon

        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = hicon
        nid.szTip = f"PanoKasa — {self.current_hotkey} ile aç"
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))

        try:
            mods, vk, norm = parse_hotkey(self.current_hotkey)
            self.current_hotkey = norm
            user32.RegisterHotKey(hwnd, HOTKEY_ID, mods, vk)
        except ValueError:
            pass

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _show_menu(self, hwnd: wintypes.HWND) -> None:
        user32 = ctypes.windll.user32
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, MF_STRING, ID_OPEN, f"PanoKasa'yı Aç ({self.current_hotkey})")
        pause_lbl = "İzlemeyi Devam Ettir" if self._paused else "İzlemeyi Duraklat"
        user32.AppendMenuW(menu, MF_STRING, ID_TOGGLE_PAUSE, pause_lbl)
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, ID_EXIT, "Çıkış")

        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(hwnd)
        user32.TrackPopupMenu(menu, TPM_LEFTALIGN | TPM_BOTTOMALIGN, pt.x, pt.y, 0, hwnd, None)
        user32.PostMessageW(hwnd, 0, 0, 0)
        user32.DestroyMenu(menu)
