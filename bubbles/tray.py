"""The icon near the clock. It has its own thread, so an open menu never stops the bubbles."""

import ctypes
import os
import threading
from ctypes import wintypes as w
from pathlib import Path

from . import autostart, config
from .desktop import WNDCLASS, WNDPROC, _declare, kernel32, user32

shell32 = ctypes.WinDLL("shell32", use_last_error=True)
ICON = Path(__file__).resolve().parent.parent / "assets" / "bubble.ico"

WM_DESTROY, WM_CLOSE, WM_TIMER = 0x0002, 0x0010, 0x0113
WM_LBUTTONUP, WM_RBUTTONUP = 0x0202, 0x0205
WM_TRAY = 0x8001
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 1, 2, 4, 16
MF_GRAYED, MF_CHECKED, MF_SEPARATOR = 1, 8, 0x800
PAUSE, SETTINGS, AUTOSTART, QUIT = 1, 2, 3, 4


class NOTIFYICONDATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.DWORD), ("hWnd", w.HWND), ("uID", w.UINT), ("uFlags", w.UINT),
        ("uCallbackMessage", w.UINT), ("hIcon", w.HANDLE), ("szTip", w.WCHAR * 128),
        ("dwState", w.DWORD), ("dwStateMask", w.DWORD), ("szInfo", w.WCHAR * 256),
        ("uVersion", w.UINT), ("szInfoTitle", w.WCHAR * 64), ("dwInfoFlags", w.DWORD),
        ("guidItem", ctypes.c_ubyte * 16), ("hBalloonIcon", w.HANDLE),
    ]


_int = ctypes.c_int
_declare(shell32, "Shell_NotifyIconW", w.BOOL, w.DWORD, ctypes.POINTER(NOTIFYICONDATA))
_declare(user32, "RegisterWindowMessageW", w.UINT, w.LPCWSTR)
_declare(user32, "LoadImageW", w.HANDLE, w.HINSTANCE, w.LPCWSTR, w.UINT, _int, _int, w.UINT)
_declare(user32, "DestroyIcon", w.BOOL, w.HANDLE)
_declare(user32, "GetSystemMetrics", _int, _int)
_declare(user32, "CreatePopupMenu", w.HMENU)
_declare(user32, "AppendMenuW", w.BOOL, w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR)
_declare(user32, "TrackPopupMenu", _int, w.HMENU, w.UINT, _int, _int, _int, w.HWND, w.LPVOID)
_declare(user32, "DestroyMenu", w.BOOL, w.HMENU)
_declare(user32, "SetForegroundWindow", w.BOOL, w.HWND)
_declare(user32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_declare(user32, "PostQuitMessage", None, _int)
_declare(user32, "GetMessageW", _int, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)
_declare(user32, "SetTimer", ctypes.c_size_t, w.HWND, ctypes.c_size_t, w.UINT, w.LPVOID)
_declare(user32, "KillTimer", w.BOOL, w.HWND, ctypes.c_size_t)


class Tray(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.paused = threading.Event()
        self.quit = threading.Event()
        self.added = False
        self._hwnd = self._icon = None
        self._tip = "Desktop Bubbles"
        self._ready = threading.Event()
        self._proc = WNDPROC(self._on_message)  # must outlive the window
        self.start()
        self._ready.wait(5)

    # Called from the main thread

    def set_status(self, text):
        self._tip = f"Desktop Bubbles: {text}"[:127]
        if self.added:
            self._notify(NIM_MODIFY, NIF_TIP)

    def message(self, title, text):
        if self.added:
            self._notify(NIM_MODIFY, NIF_INFO, title, text)

    def close(self):
        if self._hwnd:
            user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)
            self.join(2)

    # Tray thread

    def run(self):
        try:
            instance = kernel32.GetModuleHandleW(None)
            wc = WNDCLASS(lpfnWndProc=self._proc, hInstance=instance,
                          lpszClassName="DesktopBubblesTray")
            user32.RegisterClassW(ctypes.byref(wc))
            self._taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
            size = user32.GetSystemMetrics(49)  # small icon width
            self._icon = user32.LoadImageW(None, str(ICON), 1, size, size, 0x10)
            # A normal hidden window, because broadcasts skip message-only windows.
            self._hwnd = user32.CreateWindowExW(0, "DesktopBubblesTray", "Desktop Bubbles", 0,
                                                0, 0, 0, 0, None, None, instance, None)
            self._add()
        finally:
            self._ready.set()
        msg = w.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _notify(self, action, flags, title="", text=""):
        data = NOTIFYICONDATA(cbSize=ctypes.sizeof(NOTIFYICONDATA), hWnd=self._hwnd, uID=1,
                              uFlags=flags, uCallbackMessage=WM_TRAY, hIcon=self._icon,
                              szTip=self._tip, szInfo=text[:255], szInfoTitle=title[:63])
        return bool(shell32.Shell_NotifyIconW(action, ctypes.byref(data)))

    def _add(self):
        self.added = self._notify(NIM_ADD, NIF_MESSAGE | NIF_ICON | NIF_TIP)
        if self.added:
            user32.KillTimer(self._hwnd, 1)
        else:  # the taskbar may not be ready yet right after logon
            user32.SetTimer(self._hwnd, 1, 3000, None)

    def _on_message(self, hwnd, msg, wparam, lparam):
        if msg == WM_TRAY:
            if lparam in (WM_LBUTTONUP, WM_RBUTTONUP):
                self._menu()
            return 0
        if msg == WM_TIMER or msg == self._taskbar_created:
            self._add()
            return 0
        if msg == WM_DESTROY:
            self._notify(NIM_DELETE, 0)
            self.added = False
            if self._icon:
                user32.DestroyIcon(self._icon)
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _menu(self):
        menu = user32.CreatePopupMenu()
        startup = MF_CHECKED if autostart.enabled() else 0
        if not autostart.available():
            startup |= MF_GRAYED
        for flags, command, text in (
            (MF_CHECKED if self.paused.is_set() else 0, PAUSE, "Pause"),
            (0, SETTINGS, "Settings..."),
            (startup, AUTOSTART, "Start with Windows"),
            (MF_SEPARATOR, 0, None),
            (0, QUIT, "Quit"),
        ):
            user32.AppendMenuW(menu, flags, command, text)
        point = w.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        user32.SetForegroundWindow(self._hwnd)  # so clicking elsewhere closes the menu
        choice = user32.TrackPopupMenu(menu, 0x0122, point.x, point.y, 0, self._hwnd, None)
        user32.PostMessageW(self._hwnd, 0, 0, 0)
        user32.DestroyMenu(menu)
        self.command(choice)

    def command(self, choice):
        try:
            if choice == PAUSE:
                (self.paused.clear if self.paused.is_set() else self.paused.set)()
            elif choice == SETTINGS:
                config.ensure_file()
                os.spawnl(os.P_NOWAIT, os.path.join(os.environ["WINDIR"], "notepad.exe"),
                          "notepad.exe", f'"{config.FILE}"')
            elif choice == AUTOSTART:
                (autostart.disable if autostart.enabled() else autostart.enable)()
            elif choice == QUIT:
                self.quit.set()
        except OSError as error:
            print(f"Menu command failed: {error}", flush=True)
            self.message("That did not work", str(error))
