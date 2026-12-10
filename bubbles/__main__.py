"""Run the desktop bubbles: python -m bubbles [--seconds N]"""

import argparse
import ctypes
import time

from . import desktop, power
from .d3d import TransparentSurface
from .renderer import Renderer
from .simulation import Simulation
from .wallpaper import Watcher


class Scene:
    """Everything tied to one desktop window and one graphics device."""

    def __init__(self, simulation=None):
        self.layer = self.renderer = self.surface = self.watcher = None
        try:
            self.layer = desktop.DesktopLayer()
            size = self.layer.width, self.layer.height
            self.renderer = Renderer(*size)
            self.surface = TransparentSurface(self.renderer.device, self.layer.hwnd, *size)
            self.simulation = simulation or Simulation(*size)
            self.simulation.width, self.simulation.height = size
            self.frame(full=True)
            self.layer.show()
            self.watcher = Watcher(*size)
        except BaseException:
            self.close()
            raise

    def frame(self, full=False):
        image = self.watcher.take() if self.watcher else None
        if image:
            self.renderer.set_wallpaper(image)
        dirty = self.renderer.draw(self.surface.target, self.simulation)
        if full or dirty:
            self.surface.present(None if full else dirty)

    def intact(self):
        if not self.layer.alive():
            return False
        rect = desktop.w.RECT()
        desktop.user32.GetClientRect(self.layer.progman, ctypes.byref(rect))
        return (rect.right, rect.bottom) == (self.layer.width, self.layer.height)

    def close(self):
        if self.watcher:
            self.watcher.stop()
        if self.surface:
            self.surface.close()
        if self.renderer:
            self.renderer.close()
        if self.layer:
            self.layer.close()


def run(seconds=None):
    end = time.monotonic() + seconds if seconds else float("inf")
    scene = Scene()
    simulation = scene.simulation
    try:
        next_check, rate, frames, status = 0.0, 0, 0, None
        last = deadline = time.perf_counter()
        while time.monotonic() < end:
            desktop.pump_messages()
            now = time.perf_counter()
            if now >= next_check:
                next_check = now + 0.5
                if scene and not scene.intact():  # Explorer restarted or resolution changed
                    scene.close()
                    scene = None
                if scene is None:
                    try:
                        scene = Scene(simulation)
                    except (OSError, RuntimeError):
                        next_check = now + 2
                visible = bool(scene and scene.layer.visible())
                rate = power.frame_rate() if visible else 0
                new_status = ("drawing" if rate else
                              "holding still (battery saver, or animations are off)" if visible else
                              "paused, windows cover the desktop" if scene else
                              "waiting for the desktop")
                if new_status != status:
                    status = new_status
                    print(f"{time.strftime('%H:%M:%S')} {status}; {frames} frames so far, "
                          f"{len(simulation.bubbles)} bubbles", flush=True)
            if not rate or scene is None:
                desktop.wait(0.25)
                last = deadline = time.perf_counter()  # resume without a jump
                continue

            simulation.step(now - last, scene.layer.cursor())
            last = now
            try:
                scene.frame()
                frames += 1
            except OSError as error:  # graphics device lost, for example after a driver update
                print(f"Restarting graphics: {error}")
                scene.close()
                scene = None
                continue
            deadline = max(deadline + 1 / rate, time.perf_counter() - 1 / rate)
            time.sleep(max(0.001, deadline - time.perf_counter()))
        return frames
    finally:
        if scene:
            scene.close()


def main():
    parser = argparse.ArgumentParser(prog="bubbles", description=__doc__)
    parser.add_argument("--seconds", type=float, help="stop by itself after this time")
    args = parser.parse_args()

    desktop.kernel32.CreateMutexW.restype = ctypes.c_void_p
    mutex = desktop.kernel32.CreateMutexW(None, False, "Local\\DesktopBubbles")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        raise SystemExit("Desktop Bubbles is already running.")
    desktop.use_physical_pixels()
    print("Bubbles are on your desktop. Press Ctrl+C here to stop.", flush=True)
    cpu = time.process_time()
    start = time.monotonic()
    try:
        frames = run(args.seconds)
        elapsed = time.monotonic() - start
        print(f"{frames} frames in {elapsed:.0f} s, "
              f"CPU {100 * (time.process_time() - cpu) / elapsed:.1f}% of one core")
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        del mutex


if __name__ == "__main__":
    main()
