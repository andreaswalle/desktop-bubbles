# Desktop Bubbles

A few quiet soap bubbles drifting across the Windows desktop. They float in front
of the icons and behind all windows. The mouse passes through them, and moving it
nearby gently stirs the air. The wallpaper itself is never changed.

## Use

Start **Desktop Bubbles** from the Start menu. Click the bubble icon near the clock
(it may be behind the `^` arrow) for the menu:

- **Pause**: the bubbles fade away until you switch it off again.
- **Settings...**: opens the settings file. Changes apply when you save.
- **Start with Windows**: off by default.
- **Quit**

Bubbles rest while windows cover the desktop. They hold still in Battery Saver or
when Windows animation effects are off, and use a lower frame rate on battery.

## Install, update, remove

Needs Windows 11 and Python 3.11 or newer from python.org. No packages are used, and
nothing needs to be compiled, so it works with Smart App Control switched on.

In PowerShell, from this folder:

```powershell
python tools\install.py               # install, or update after changing the code
python tools\install.py --uninstall   # remove (quit the app first)
```

The app is copied to `%LOCALAPPDATA%\Programs\DesktopBubbles`. Quit and restart it
after an update. Settings and the log are in `%APPDATA%\desktop-bubbles`.

## Develop

```powershell
python -m bubbles                     # run from here, with status messages
python -m unittest discover tests
python tools\preview.py out.png       # render onto the wallpaper, off screen
```

| File | Purpose |
|---|---|
| `bubbles/__main__.py` | Main loop: pacing, pausing, recovery |
| `bubbles/desktop.py` | The click-through window inside Explorer's desktop |
| `bubbles/simulation.py` | Motion and life cycle |
| `shaders/bubble.hlsl` | The look |
| `bubbles/renderer.py`, `bubbles/d3d.py` | Drawing with Direct3D 11 |
| `bubbles/wallpaper.py` | Reads the wallpaper for reflections |
| `bubbles/tray.py`, `bubbles/config.py`, `bubbles/autostart.py`, `bubbles/power.py` | Everyday features |

The place inside Explorer's desktop window is not an official Windows feature, so a
future Windows update could require changes in `desktop.py`. Only the main display
is supported.
