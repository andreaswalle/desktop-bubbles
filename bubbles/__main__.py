"""Run the desktop bubbles: python -m bubbles [--seconds N]"""

import argparse
import ctypes
import sys
import time
import traceback

from . import config, desktop, power
from .d3d import TransparentSurface
from .renderer import Renderer
from .simulation import Simulation, smoothstep
from .tray import Tray
from .wallpaper import Watcher

HAS_CONSOLE = sys.stdout is not None  # pythonw.exe has none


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


def run(tray, seconds=None):
    end = time.monotonic() + seconds if seconds else float("inf")
    watcher, settings = config.Watcher(), config.Config()
    scene = simulation = problem = status = None
    visible, rate, frames, next_check = False, 0, 0, 0.0
    level = 1.0  # overall presence; fades to 0 for pause and quit
    last = deadline = time.perf_counter()
    try:
        while True:
            desktop.pump_messages()
            now = time.perf_counter()
            leaving = tray.quit.is_set() or time.monotonic() >= end
            if now >= next_check:
                next_check = now + 0.5
                if scene and not scene.intact():  # Explorer restarted or resolution changed
                    scene.close()
                    scene = None
                if scene is None:
                    try:
                        scene = Scene(simulation)
                        simulation, problem = scene.simulation, None
                        apply(settings, scene)
                    except (OSError, RuntimeError) as error:  # e.g. Explorer is still starting
                        next_check = now + 2
                        if str(error) != problem:
                            problem = str(error)
                            print(f"Waiting for the desktop: {problem}", flush=True)
                try:
                    changed = watcher.poll()
                    if changed:
                        settings = changed
                        if scene:
                            apply(settings, scene)
                except ValueError as error:
                    print(f"Settings not applied: {error}", flush=True)
                    tray.message("Settings not applied", str(error))
                visible = bool(scene and scene.layer.visible())
                if visible:
                    scene.layer.keep_order()
                rate = power.frame_rate() if visible else 0
                new_status = ("waiting for the desktop" if scene is None else
                              "paused" if tray.paused.is_set() else
                              "resting while windows cover the desktop" if not visible else
                              "drifting" if rate else
                              "holding still (battery saver or animations off)")
                if new_status != status:
                    status = new_status
                    tray.set_status(status)
                    print(f"{time.strftime('%H:%M:%S')} {status}", flush=True)

            target = 0.0 if leaving or tray.paused.is_set() else 1.0
            fps = rate or (20 if visible and level != target else 0)
            if scene is None or level == target == 0:
                fps = 0
            if not fps:
                if leaving:
                    return frames
                if not visible:
                    level = target  # nobody is watching, so no fade is needed
                    if scene and target == 0 and scene.renderer.strength:
                        show_level(scene, settings, level)
                desktop.wait(0.25)
                last = deadline = time.perf_counter()  # resume without a jump
                continue

            dt, last = min(now - last, 0.1), now
            if rate:
                simulation.step(dt, scene.layer.cursor())
            level += max(-dt / 0.9, min(dt / 0.9, target - level))
            try:
                show_level(scene, settings, level)
                frames += 1
            except OSError as error:  # graphics device lost, for example after a driver update
                print(f"Restarting graphics: {error}", flush=True)
                scene.close()
                scene = None
                continue
            deadline = max(deadline + 1 / fps, time.perf_counter() - 1 / fps)
            time.sleep(max(0.001, deadline - time.perf_counter()))
    finally:
        if scene:
            scene.close()


def apply(settings, scene):
    scene.simulation.settings = settings.settings
    scene.renderer.iridescence = settings.iridescence
    scene.renderer.strength = settings.opacity


def show_level(scene, settings, level):
    scene.renderer.strength = settings.opacity * smoothstep(level)
    scene.frame()


def tell(text):
    """Tell the user something even when there is no console."""
    if HAS_CONSOLE:
        print(text)
    else:
        ctypes.windll.user32.MessageBoxW(None, text, "Desktop Bubbles", 0x40)


def main():
    parser = argparse.ArgumentParser(prog="bubbles", description=__doc__)
    parser.add_argument("--seconds", type=float, help="stop by itself after this time")
    args = parser.parse_args()

    desktop.kernel32.CreateMutexW.restype = ctypes.c_void_p
    desktop.kernel32.CreateMutexW(None, False, "Local\\DesktopBubbles")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        tell("Desktop Bubbles is already running. Look for the bubble icon near the clock.")
        return
    if not HAS_CONSOLE:
        config.FOLDER.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(config.FOLDER / "log.txt", "w", encoding="utf-8",
                                       buffering=1)
    desktop.use_physical_pixels()
    tray = Tray()
    try:
        run(tray, args.seconds)
    except KeyboardInterrupt:
        pass
    except Exception:
        traceback.print_exc()
        tell(f"Desktop Bubbles stopped because of an error.\nDetails: {config.FOLDER}\\log.txt")
    finally:
        tray.close()


if __name__ == "__main__":
    main()
