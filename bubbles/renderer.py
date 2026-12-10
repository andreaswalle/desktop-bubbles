"""Draws the bubbles of a Simulation into a transparent Direct3D target."""

import ctypes
from pathlib import Path

from .d3d import FLOAT, P, UINT, VIEWPORT, Device, ref

MAX_BUBBLES = 16
SHADER = Path(__file__).resolve().parent.parent / "shaders" / "bubble.hlsl"


class Renderer:
    def __init__(self, width, height, iridescence=0.55):
        self.width, self.height = width, height
        self.iridescence = iridescence
        self.strength = 1.0
        self.device = Device()
        self._constants = (FLOAT * (4 + 8 * MAX_BUBBLES))()
        self._wallpaper = None
        self._previous = []
        try:
            d = self.device
            self._vs, self._ps = d.shaders(SHADER.read_bytes())
            self._buffer = d.constant_buffer(ctypes.sizeof(self._constants))
            self._blend = d.premultiplied_blend()
            self._sampler = d.linear_sampler()
        except BaseException:
            self.device.close()
            raise

    def set_wallpaper(self, bgra):
        if self._wallpaper:
            for obj in self._wallpaper:
                obj.release()
        self._wallpaper = self.device.image(self.width, self.height, bgra)

    def draw(self, target, simulation, clear=True):
        """Draw one frame. Returns the rectangles that changed since the last one."""
        bubbles = simulation.bubbles[:MAX_BUBBLES]
        c = self._constants
        c[0:4] = (self.width, self.height, 1 if self._wallpaper else 0, self.iridescence)
        rects = []
        for i, b in enumerate(bubbles):
            c[4 + i * 8:12 + i * 8] = (b.x, b.y, b.radius, simulation.opacity(b) * self.strength, b.seed, b.age,
                                       2.6 - 1.0 * b.depth, 0)
            reach = b.radius * 1.04 + 4
            rect = (max(0, int(b.x - reach)), max(0, int(b.y - reach)),
                    min(self.width, int(b.x + reach) + 1), min(self.height, int(b.y + reach) + 1))
            if rect[0] < rect[2] and rect[1] < rect[3]:
                rects.append(rect)

        ctx = self.device.ctx
        self.device.upload(self._buffer, c)
        one = lambda obj: ref(P(obj.ptr if obj else None))  # noqa: E731
        if clear:
            ctx.call(50, None, [P, P], target.ptr, (FLOAT * 4)())
        ctx.call(33, None, [UINT, P, P], 1, one(target), None)  # OMSetRenderTargets
        ctx.call(44, None, [UINT, P], 1, ref(VIEWPORT(0, 0, self.width, self.height, 0, 1)))
        ctx.call(35, None, [P, P, UINT], self._blend.ptr, None, 0xFFFFFFFF)
        ctx.call(24, None, [UINT], 4)  # triangle list
        ctx.call(11, None, [P, P, UINT], self._vs.ptr, None, 0)
        ctx.call(9, None, [P, P, UINT], self._ps.ptr, None, 0)
        ctx.call(7, None, [UINT, UINT, P], 0, 1, one(self._buffer))
        ctx.call(16, None, [UINT, UINT, P], 0, 1, one(self._buffer))
        ctx.call(8, None, [UINT, UINT, P], 0, 1, one(self._wallpaper and self._wallpaper[1]))
        ctx.call(10, None, [UINT, UINT, P], 0, 1, one(self._sampler))
        if bubbles:
            ctx.call(13, None, [UINT, UINT], 6 * len(bubbles), 0)

        changed, self._previous = self._previous + rects, rects
        return changed

    def close(self):
        for obj in (*(self._wallpaper or ()), self._sampler, self._blend, self._buffer,
                    self._ps, self._vs):
            obj.release()
        self._wallpaper = None
        self.device.close()
