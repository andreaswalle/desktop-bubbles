"""Draws assets/bubble.ico."""

import colorsys
import math
import struct
import zlib
from pathlib import Path


def pixel(x, y, size):
    """Straight-alpha RGBA of the icon at x, y in -1..1."""
    r = math.hypot(x, y) / 0.94
    if r > 1:
        return 0, 0, 0, 0
    width = max(0.16, 3.4 / size)
    rim = max(0.0, 1 - (1 - r) / width) ** 0.8
    hue = (0.55 + 0.22 * math.sin(math.atan2(y, x) * 1.0 + 0.6) + 0.1 * y) % 1
    color = colorsys.hsv_to_rgb(hue, 0.55, 0.95)
    alpha = 0.28 + 0.72 * rim
    shine = math.exp(-(((x + 0.36) / 0.2) ** 2 + ((y + 0.42) / 0.16) ** 2))
    color = [c + (1 - c) * shine for c in color]
    return (*color, alpha + (1 - alpha) * shine)


def png(size, samples=4):
    rows = bytearray()
    for py in range(size):
        rows.append(0)
        for px in range(size):
            total = [0.0] * 4
            for k in range(samples * samples):
                x = (px + (k % samples + 0.5) / samples) / size * 2 - 1
                y = (py + (k // samples + 0.5) / samples) / size * 2 - 1
                *c, a = pixel(x, y, size)
                for i in range(3):
                    total[i] += c[i] * a
                total[3] += a
            a = total[3]
            rows += bytes(round(255 * min(1, c / a)) if a else 0 for c in total[:3])
            rows.append(round(255 * a / samples**2))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


sizes = (16, 20, 24, 32, 48, 64, 256)
images = [png(s) for s in sizes]
offset = 6 + 16 * len(sizes)
ico = struct.pack("<HHH", 0, 1, len(sizes))
for size, data in zip(sizes, images):
    ico += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
    offset += len(data)
out = Path(__file__).resolve().parent.parent / "assets" / "bubble.ico"
out.write_bytes(ico + b"".join(images))
