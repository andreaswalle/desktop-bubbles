"""Reads the current wallpaper so bubbles can refract it and pick up its colours.

The wallpaper is only read, never changed. Where it cannot be read, bubbles
still work; they just use neutral reflections.
"""

import ctypes
import os
import threading
from ctypes import wintypes as w
from pathlib import Path

from .d3d import HRESULT, P, UINT, Com, check, guid, ref

CLSID_DesktopWallpaper = guid("c2cf3110-460e-4fc1-b9d0-8a1c0c9cc4bd")
IID_IDesktopWallpaper = guid("b92b56a9-8b55-4e14-9a89-0199bbb6f93b")
CENTER, TILE, STRETCH, FIT, FILL, SPAN = range(6)

ole32 = ctypes.WinDLL("ole32")
ole32.CoInitializeEx.restype = HRESULT
ole32.CoInitializeEx.argtypes = [P, w.DWORD]
ole32.CoCreateInstance.restype = HRESULT
ole32.CoCreateInstance.argtypes = [P, P, w.DWORD, P, P]
ole32.CoTaskMemFree.restype = None
ole32.CoTaskMemFree.argtypes = [P]
gdiplus = ctypes.WinDLL("gdiplus")

FLOAT = ctypes.c_float
INT = ctypes.c_int
for _name, _args in {
    "GdiplusStartup": [P, P, P],
    "GdipCreateBitmapFromFile": [w.LPCWSTR, P],
    "GdipCreateBitmapFromScan0": [INT, INT, INT, INT, P, P],
    "GdipGetImageWidth": [P, P],
    "GdipGetImageHeight": [P, P],
    "GdipGetImageGraphicsContext": [P, P],
    "GdipSetInterpolationMode": [P, INT],
    "GdipSetPixelOffsetMode": [P, INT],
    "GdipDrawImageRect": [P, P, FLOAT, FLOAT, FLOAT, FLOAT],
    "GdipDeleteGraphics": [P],
    "GdipDisposeImage": [P],
}.items():
    getattr(gdiplus, _name).argtypes = _args


class STARTUP_INPUT(ctypes.Structure):
    _fields_ = [("Version", ctypes.c_uint32), ("Callback", P), ("NoThread", w.BOOL),
                ("NoCodecs", w.BOOL)]


def _ok(status, what):
    if status:
        raise OSError(f"{what} failed (GDI+ status {status})")


def describe():
    """The current wallpaper as (file or None, position, (r, g, b), modified time)."""
    ole32.CoInitializeEx(None, 0)
    out = P()
    check(ole32.CoCreateInstance(CLSID_DesktopWallpaper, None, 4, IID_IDesktopWallpaper, ref(out)),
          "CoCreateInstance(DesktopWallpaper)")
    com = Com(out.value)
    try:
        text, position, color = P(), INT(), w.DWORD()
        check(com.call(4, HRESULT, [w.LPCWSTR, P], None, ref(text)), "GetWallpaper")
        path = ctypes.wstring_at(text.value) if text.value else ""
        ole32.CoTaskMemFree(text)
        check(com.call(11, HRESULT, [P], ref(position)), "GetPosition")
        check(com.call(9, HRESULT, [P], ref(color)), "GetBackgroundColor")
    finally:
        com.release()
    rgb = (color.value & 255, color.value >> 8 & 255, color.value >> 16 & 255)

    if not path:
        return None, position.value, rgb, 0
    # Explorer keeps the picture it actually shows here, whatever its source.
    shown = Path(os.environ["APPDATA"], "Microsoft/Windows/Themes/TranscodedWallpaper")
    file = shown if shown.is_file() else Path(path)
    return str(file), position.value, rgb, file.stat().st_mtime_ns


def placements(position, iw, ih, width, height):
    """Rectangles (x, y, w, h) at which Windows draws the picture."""
    if position == STRETCH:
        return [(0, 0, width, height)]
    if position in (FIT, FILL, SPAN):
        pick = min if position == FIT else max
        scale = pick(width / iw, height / ih)
        dw, dh = iw * scale, ih * scale
        return [((width - dw) / 2, (height - dh) / 2, dw, dh)]
    if position == TILE:
        return [(x, y, iw, ih) for y in range(0, height, ih) for x in range(0, width, iw)]
    return [((width - iw) // 2, (height - ih) // 2, iw, ih)]


def render(description, width, height):
    """Draw the wallpaper as Windows shows it. Returns BGRA bytes."""
    file, position, (r, g, b), _ = description
    pixels = ctypes.create_string_buffer(bytes((b, g, r, 255)) * (width * height),
                                         width * height * 4)
    if file is None:
        return pixels.raw
    token, startup = ctypes.c_size_t(), STARTUP_INPUT(Version=1)
    _ok(gdiplus.GdiplusStartup(ref(token), ref(startup), None), "GdiplusStartup")
    source, canvas, graphics = P(), P(), P()
    try:
        _ok(gdiplus.GdipCreateBitmapFromFile(file, ref(source)), "Opening the wallpaper")
        iw, ih = UINT(), UINT()
        _ok(gdiplus.GdipGetImageWidth(source, ref(iw)), "GetImageWidth")
        _ok(gdiplus.GdipGetImageHeight(source, ref(ih)), "GetImageHeight")
        _ok(gdiplus.GdipCreateBitmapFromScan0(width, height, width * 4, 0x00022009, pixels,
                                              ref(canvas)), "CreateBitmap")  # 32bpp RGB
        _ok(gdiplus.GdipGetImageGraphicsContext(canvas, ref(graphics)), "GetGraphics")
        gdiplus.GdipSetInterpolationMode(graphics, 7)  # high-quality bicubic
        gdiplus.GdipSetPixelOffsetMode(graphics, 2)  # high quality
        for rect in placements(position, iw.value, ih.value, width, height):
            _ok(gdiplus.GdipDrawImageRect(graphics, source, *rect), "DrawImage")
    finally:
        if graphics:
            gdiplus.GdipDeleteGraphics(graphics)
        for image in (canvas, source):
            if image:
                gdiplus.GdipDisposeImage(image)
    return pixels.raw


class Watcher(threading.Thread):
    """Notices wallpaper changes in the background, so drawing never stutters."""

    def __init__(self, width, height, interval=5):
        super().__init__(daemon=True)
        self._size, self._interval = (width, height), interval
        self._stopped = threading.Event()
        self._lock = threading.Lock()
        self._image = None
        self.start()

    def take(self):
        """The newly rendered wallpaper, or None if nothing changed."""
        with self._lock:
            image, self._image = self._image, None
        return image

    def stop(self):
        self._stopped.set()

    def run(self):
        current = problem = None
        while not self._stopped.is_set():
            try:
                found = describe()
                if found != current:
                    image = render(found, *self._size)
                    current, problem = found, None
                    with self._lock:
                        self._image = image
            except OSError as error:
                if str(error) != problem:
                    problem = str(error)
                    print(f"Wallpaper could not be read ({problem}); will keep trying")
            self._stopped.wait(self._interval)
