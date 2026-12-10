"""Render bubbles over the wallpaper into a PNG, without touching the desktop.

Usage: python tools/preview.py output.png [--plain R G B] [--seed N]
"""

import argparse
import random
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bubbles import wallpaper  # noqa: E402
from bubbles.d3d import P, UINT  # noqa: E402
from bubbles.renderer import Renderer  # noqa: E402
from bubbles.simulation import Simulation  # noqa: E402


def save_png(path, width, height, bgra):
    rgb = bytearray(width * height * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    rows = b"".join(b"\0" + rgb[y * width * 3:(y + 1) * width * 3] for y in range(height))

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    Path(path).write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output")
    parser.add_argument("--plain", nargs=3, type=int, metavar=("R", "G", "B"))
    parser.add_argument("--seed", type=int, default=4)
    args = parser.parse_args()

    width, height = 1920, 1080
    description = (None, 0, tuple(args.plain), 0) if args.plain else wallpaper.describe()
    simulation = Simulation(width, height, rng=random.Random(args.seed))
    for _ in range(30 * 90):
        simulation.step(1 / 30)

    renderer = Renderer(width, height)
    renderer.set_wallpaper(wallpaper.render(description, width, height))
    texture = renderer.device.texture(width, height, bind=0x20)
    target = renderer.device.render_target(texture)
    renderer.device.ctx.call(46, None, [P, UINT, UINT, UINT, UINT, P, UINT, P], texture.ptr,
                             0, 0, 0, 0, renderer._wallpaper[0].ptr, 0, None)
    renderer.draw(target, simulation, clear=False)
    save_png(args.output, width, height, renderer.device.read_back(texture, width, height))
    target.release()
    texture.release()
    renderer.close()
    for b in simulation.bubbles:
        print(f"bubble at {b.x:.0f},{b.y:.0f} radius {b.radius:.0f}")


if __name__ == "__main__":
    main()
