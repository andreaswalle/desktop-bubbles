"""Check that the empty bubble layer is invisible: the wallpaper must not change.

Usage: python tools/test_layer.py [seconds]

Pixels are sampled only where the bare desktop is visible. They stay in memory;
no screenshot is saved.
"""

import ctypes
import sys
import time
from ctypes import wintypes as w
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bubbles import desktop  # noqa: E402
from bubbles.d3d import TransparentSurface  # noqa: E402
from bubbles.renderer import Renderer  # noqa: E402
from bubbles.simulation import Simulation  # noqa: E402

STEP = 20

user32 = desktop.user32
gdi32 = ctypes.WinDLL("gdi32")
user32.WindowFromPoint.restype = w.HWND
user32.WindowFromPoint.argtypes = [w.POINT]
user32.GetAncestor.restype = w.HWND
user32.GetAncestor.argtypes = [w.HWND, w.UINT]
user32.GetDC.restype = w.HDC
user32.GetDC.argtypes = [w.HWND]
user32.ReleaseDC.argtypes = [w.HWND, w.HDC]
gdi32.CreateCompatibleDC.restype = w.HDC
gdi32.CreateCompatibleDC.argtypes = [w.HDC]
gdi32.CreateDIBSection.restype = w.HBITMAP
gdi32.CreateDIBSection.argtypes = [w.HDC, ctypes.c_void_p, w.UINT, ctypes.c_void_p, w.HANDLE, w.DWORD]
gdi32.SelectObject.restype = w.HGDIOBJ
gdi32.SelectObject.argtypes = [w.HDC, w.HGDIOBJ]
gdi32.BitBlt.argtypes = [w.HDC] + [ctypes.c_int] * 4 + [w.HDC, ctypes.c_int, ctypes.c_int, w.DWORD]
gdi32.DeleteObject.argtypes = [w.HGDIOBJ]
gdi32.DeleteDC.argtypes = [w.HDC]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG), ("biPlanes", w.WORD),
        ("biBitCount", w.WORD), ("biCompression", w.DWORD), ("biSizeImage", w.DWORD),
        ("biXPelsPerMeter", w.LONG), ("biYPelsPerMeter", w.LONG),
        ("biClrUsed", w.DWORD), ("biClrImportant", w.DWORD),
    ]


def sample(progman, width, height):
    """Return ({point: rgb}, {class under cursor}) for the exposed desktop."""
    screen = user32.GetDC(None)
    memory = gdi32.CreateCompatibleDC(screen)
    header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32)
    bits = ctypes.c_void_p()
    bitmap = gdi32.CreateDIBSection(memory, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    if not bitmap:
        raise RuntimeError("CreateDIBSection failed")
    previous = gdi32.SelectObject(memory, bitmap)
    pixels, classes = {}, set()
    try:
        if not gdi32.BitBlt(memory, 0, 0, width, height, screen, 0, 0, 0x00CC0020):
            raise RuntimeError("BitBlt failed")
        gdi32.GdiFlush()
        data = (ctypes.c_ubyte * (width * height * 4)).from_address(bits.value)
        for y in range(STEP // 2, height, STEP):
            for x in range(STEP // 2, width, STEP):
                hit = user32.WindowFromPoint(w.POINT(x, y))
                if hit and user32.GetAncestor(hit, 2) == progman:
                    i = (y * width + x) * 4
                    pixels[x, y] = (data[i + 2], data[i + 1], data[i])
                    classes.add(desktop.class_name(hit))
    finally:
        gdi32.SelectObject(memory, previous)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen)
    return pixels, classes


def near(a, b, tolerance=6):
    return all(abs(x - y) <= tolerance for x, y in zip(a, b))


def share(points, test):
    return 100 * sum(map(test, points)) / len(points) if points else 0.0


def run_for(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        desktop.wait(0.03)


def main():
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 2
    desktop.use_physical_pixels()
    layer = desktop.DesktopLayer()
    size = layer.width, layer.height
    renderer = surface = None
    try:
        before, _ = sample(layer.progman, *size)
        renderer = Renderer(*size)
        surface = TransparentSurface(renderer.device, layer.hwnd, *size)
        renderer.draw(surface.target, Simulation(*size))  # no bubbles yet
        surface.present()
        layer.show()
        run_for(seconds)
        print("order, top to bottom:", desktop.child_classes(layer.progman))
        during, classes = sample(layer.progman, *size)
    finally:
        if surface:
            surface.close()
        if renderer:
            renderer.close()
        layer.close()
    common = before.keys() & during.keys()
    print(f"exposed desktop sample points: {len(common)}")
    if common:
        print(f"unchanged: {share(common, lambda p: near(before[p], during[p], 1)):.1f}%")
        print("windows receiving the mouse:", sorted(classes))
    else:
        print("INCONCLUSIVE: other windows cover the whole desktop")


if __name__ == "__main__":
    main()
