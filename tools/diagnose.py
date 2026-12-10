"""Find out why bubbles are not visible. Nothing is saved; pixels stay in memory.

Flashes a small magenta square in the desktop layer for each window style.
"""

import collections
import ctypes
import sys
from ctypes import wintypes as w
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_layer as t  # noqa: E402
from bubbles import desktop, power  # noqa: E402
from bubbles.d3d import FLOAT, P, TransparentSurface  # noqa: E402
from bubbles.renderer import Renderer  # noqa: E402

user32, gdi32 = desktop.user32, t.gdi32
user32.PrintWindow.argtypes = [w.HWND, w.HDC, w.UINT]
user32.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]


def capture(hwnd, width, height):
    """Ask DWM for the window's composed content, even while it is covered."""
    screen = user32.GetDC(None)
    dc = gdi32.CreateCompatibleDC(screen)
    header = t.BITMAPINFOHEADER(ctypes.sizeof(t.BITMAPINFOHEADER), width, -height, 1, 32)
    bits = ctypes.c_void_p()
    bitmap = gdi32.CreateDIBSection(dc, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    old = gdi32.SelectObject(dc, bitmap)
    ok = user32.PrintWindow(hwnd, dc, 2)
    gdi32.GdiFlush()
    data = ctypes.string_at(bits.value, width * height * 4)
    gdi32.SelectObject(dc, old)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(dc)
    user32.ReleaseDC(None, screen)
    return ok, data


def summary(data, width, height):
    n = magenta = black = 0
    for y in range(10, height, 20):
        for x in range(10, width, 20):
            i = (y * width + x) * 4
            b, g, r = data[i:i + 3]
            n += 1
            magenta += r > 240 and g < 15 and b > 240
            black += r + g + b == 0
    return f"magenta {100 * magenta / n:.1f}%, black {100 * black / n:.1f}%"


def main():
    desktop.use_physical_pixels()
    layer = desktop.DesktopLayer()
    size = layer.width, layer.height
    print("frame rate setting:", power.frame_rate(), "| desktop considered visible:", layer.visible())
    owners = collections.Counter()
    for y in range(30, size[1], 60):
        for x in range(40, size[0], 80):
            root = user32.GetAncestor(user32.WindowFromPoint(w.POINT(x, y)), 2)
            owners[desktop.class_name(root), hex(user32.GetWindowLongW(root, -20) & 0xFFFFFFFF)] += 1
    print("windows on top (class, style, points):", owners.most_common(6))
    ok, data = capture(layer.progman, *size)
    print("capture without layer:", bool(ok), summary(data, *size))
    layer.close()

    create = user32.CreateWindowExW
    for name, style in (("layered + no redirection", 0x280004), ("no redirection", 0x200004),
                        ("layered", 0x080004), ("plain", 0x000004)):
        renderer = surface = layer = None
        try:
            desktop.user32.CreateWindowExW = lambda ex, *a: create(style, *a)
            if not style & 0x80000:
                real = user32.SetLayeredWindowAttributes
                user32.SetLayeredWindowAttributes = lambda *a: 1
            try:
                layer = desktop.DesktopLayer()
            finally:
                desktop.user32.CreateWindowExW = create
                if not style & 0x80000:
                    user32.SetLayeredWindowAttributes = real
            renderer = Renderer(*size)
            surface = TransparentSurface(renderer.device, layer.hwnd, *size)
            ctx = renderer.device.ctx
            ctx.call(50, None, [P, P], surface.target.ptr, (FLOAT * 4)())
            # A 480x270 magenta square (6.25% of the screen) on a transparent surface.
            patch = renderer.device.texture(480, 270, bind=0x20)
            renderer.device.upload(patch, bytes((255, 0, 255, 255)) * (480 * 270), 480 * 4)
            U = ctypes.c_uint
            ctx.call(46, None, [P, U, U, U, U, P, U, P], surface.texture.ptr, 0, 720, 400, 0,
                     patch.ptr, 0, None)
            surface.present()
            patch.release()
            layer.show()
            t.run_for(0.7)
            ok, data = capture(layer.progman, *size)
            ex = user32.GetWindowLongW(layer.hwnd, -20) & 0xFFFFFFFF
            print(f"{name} (actual style {ex:#x}): {bool(ok)} {summary(data, *size)}")
        except Exception as error:
            print(f"{name}: {type(error).__name__}: {error}")
        finally:
            for item in (surface, renderer, layer):
                if item:
                    item.close()
        t.run_for(0.2)


if __name__ == "__main__":
    main()
