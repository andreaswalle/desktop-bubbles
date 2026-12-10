"""A click-through window in the desktop: above the icons, below all other windows.

Our window is a child of Explorer's Progman, which ties the two input queues
together. The owning thread must therefore keep calling pump_messages();
otherwise the desktop itself can stop responding.
"""

import ctypes
import time
from ctypes import wintypes as w

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class WNDCLASS(ctypes.Structure):
    _fields_ = [
        ("style", w.UINT), ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
        ("hInstance", w.HINSTANCE), ("hIcon", w.HANDLE), ("hCursor", w.HANDLE),
        ("hbrBackground", w.HANDLE), ("lpszMenuName", w.LPCWSTR),
        ("lpszClassName", w.LPCWSTR),
    ]


def _declare(dll, name, restype, *argtypes):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = restype, argtypes
    return fn


_int = ctypes.c_int
_declare(kernel32, "GetModuleHandleW", w.HMODULE, w.LPCWSTR)
_declare(user32, "SetProcessDpiAwarenessContext", w.BOOL, w.HANDLE)
_declare(user32, "DefWindowProcW", LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_declare(user32, "RegisterClassW", w.ATOM, ctypes.POINTER(WNDCLASS))
_declare(user32, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
         _int, _int, _int, _int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
_declare(user32, "DestroyWindow", w.BOOL, w.HWND)
_declare(user32, "IsWindow", w.BOOL, w.HWND)
_declare(user32, "FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR)
_declare(user32, "FindWindowExW", w.HWND, w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR)
_declare(user32, "SendMessageTimeoutW", LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM,
         w.UINT, w.UINT, ctypes.POINTER(ctypes.c_size_t))
_declare(user32, "SetLayeredWindowAttributes", w.BOOL, w.HWND, w.DWORD, w.BYTE, w.DWORD)
_declare(user32, "SetWindowPos", w.BOOL, w.HWND, w.HWND, _int, _int, _int, _int, w.UINT)
_declare(user32, "GetClientRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_declare(user32, "GetWindow", w.HWND, w.HWND, w.UINT)
_declare(user32, "GetClassNameW", _int, w.HWND, w.LPWSTR, _int)
_declare(user32, "WindowFromPoint", w.HWND, w.POINT)
_declare(user32, "GetAncestor", w.HWND, w.HWND, w.UINT)
_declare(user32, "GetCursorPos", w.BOOL, ctypes.POINTER(w.POINT))
_declare(user32, "MsgWaitForMultipleObjectsEx", w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.DWORD)
_declare(user32, "PeekMessageW", w.BOOL, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT)
_declare(user32, "TranslateMessage", w.BOOL, ctypes.POINTER(w.MSG))
_declare(user32, "DispatchMessageW", LRESULT, ctypes.POINTER(w.MSG))

WS_CHILD = 0x40000000
WS_EX_LAYERED = 0x00080000
WS_EX_NOPARENTNOTIFY = 0x00000004
WS_EX_TRANSPARENT = 0x00000020  # with LAYERED: the mouse passes through
WS_EX_NOREDIRECTIONBITMAP = 0x00200000  # no opaque backing: all content is DirectComposition
LWA_ALPHA = 2
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
SMTO_ABORTIFHUNG = 2
PM_REMOVE = 1
SPAWN_WALLPAPER_LAYER = 0x052C  # undocumented Progman message

CLASS_NAME = "DesktopBubblesLayer"


def use_physical_pixels():
    """Opt into per-monitor DPI awareness. Call before creating any window."""
    if not user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
        raise ctypes.WinError(ctypes.get_last_error())


def class_name(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def child_classes(parent):
    """Class names of the direct children, topmost first."""
    names, child = [], user32.GetWindow(parent, 5)  # GW_CHILD
    while child:
        names.append(class_name(child))
        child = user32.GetWindow(child, 2)  # GW_HWNDNEXT
    return names


def pump_messages():
    msg = w.MSG()
    while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


@WNDPROC
def _wndproc(hwnd, msg, wparam, lparam):
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


class DesktopLayer:
    def __init__(self):
        self.hwnd = None
        self.above_icons = True
        self.progman = user32.FindWindowW("Progman", None)
        if not self.progman:
            raise RuntimeError("Explorer's desktop window (Progman) was not found")

        self._ensure_wallpaper_window()
        icons = user32.FindWindowExW(self.progman, None, "SHELLDLL_DefView", None)
        if not icons:
            raise RuntimeError("The icon view is not directly inside Progman")

        rect = w.RECT()
        if not user32.GetClientRect(self.progman, ctypes.byref(rect)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.width, self.height = rect.right, rect.bottom

        instance = kernel32.GetModuleHandleW(None)
        wc = WNDCLASS(lpfnWndProc=_wndproc, hInstance=instance, lpszClassName=CLASS_NAME)
        if not user32.RegisterClassW(ctypes.byref(wc)):
            error = ctypes.get_last_error()
            if error != 1410:  # ERROR_CLASS_ALREADY_EXISTS
                raise ctypes.WinError(error)

        self.hwnd = user32.CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOPARENTNOTIFY | WS_EX_NOREDIRECTIONBITMAP,
            CLASS_NAME, "Desktop Bubbles", WS_CHILD,
            0, 0, self.width, self.height, self.progman, None, instance, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        if not user32.SetLayeredWindowAttributes(self.hwnd, 0, 255, LWA_ALPHA):
            error = ctypes.get_last_error()
            self.close()
            raise ctypes.WinError(error)
        self._icons = icons

    def _ensure_wallpaper_window(self):
        def find():
            return user32.FindWindowExW(self.progman, None, "WorkerW", None)

        if find():
            return
        result = ctypes.c_size_t()
        user32.SendMessageTimeoutW(self.progman, SPAWN_WALLPAPER_LAYER, 0xD, 1,
                                   SMTO_ABORTIFHUNG, 1000, ctypes.byref(result))
        deadline = time.monotonic() + 2
        while not find():
            if time.monotonic() > deadline:
                raise RuntimeError("Explorer did not create its wallpaper window (WorkerW)")
            time.sleep(0.05)

    def show(self):
        """Show in the right order. Call after the first frame is ready."""
        after = None if self.above_icons else self._icons  # None is HWND_TOP
        if not user32.SetWindowPos(self.hwnd, after, 0, 0, self.width, self.height,
                                   SWP_NOACTIVATE | SWP_SHOWWINDOW):
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self):
        if self.hwnd and user32.IsWindow(self.hwnd):
            user32.DestroyWindow(self.hwnd)
        self.hwnd = None
        pump_messages()

    def alive(self):
        return bool(self.hwnd and user32.IsWindow(self.hwnd))

    def keep_order(self):
        """Return to the front if Explorer raised its icon view above the bubbles."""
        if self.above_icons and user32.GetWindow(self.progman, 5) != self.hwnd:
            self.show()

    def exposed(self, x, y):
        """Whether the bare desktop is what the user sees at this point."""
        hit = user32.WindowFromPoint(w.POINT(x, y))
        if hit and hit == self.hwnd and self.above_icons:
            # Never block the icons: if clicks would land on us, go behind them.
            self.above_icons = False
            self.show()
            print("Mouse does not pass through; moved the bubbles behind the icons", flush=True)
        return bool(hit) and user32.GetAncestor(hit, 2) == self.progman

    def visible(self):
        """Whether windows leave any meaningful part of the desktop uncovered."""
        return any(self.exposed(x, y)
                   for y in range(30, self.height, 60) for x in range(40, self.width, 80))

    def cursor(self):
        """Cursor position while it is over the bare desktop, otherwise None."""
        p = w.POINT()
        if user32.GetCursorPos(ctypes.byref(p)) and self.exposed(p.x, p.y):
            return p.x, p.y
        return None


def wait(seconds):
    """Sleep, but wake up immediately for window messages."""
    user32.MsgWaitForMultipleObjectsEx(0, None, int(seconds * 1000), 0x04FF, 4)
    pump_messages()
