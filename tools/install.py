"""Install Desktop Bubbles for the current user, or remove it again.

Usage: python tools/install.py [--uninstall]

Copies the app to %LOCALAPPDATA%\\Programs\\DesktopBubbles and adds a Start menu
entry. Nothing starts with Windows unless it is switched on in the tray menu.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent
TARGET = Path(os.environ["LOCALAPPDATA"], "Programs", "DesktopBubbles")
SHORTCUT = Path(os.environ["APPDATA"], "Microsoft/Windows/Start Menu/Programs/Desktop Bubbles.lnk")
LAUNCHER = "Desktop Bubbles.pyw"

SCRIPT = """
$ErrorActionPreference = 'Stop'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:DB_LINK)
$s.TargetPath = $env:DB_PYTHON
$s.Arguments = '"' + $env:DB_LAUNCHER + '"'
$s.WorkingDirectory = $env:DB_FOLDER
$s.IconLocation = $env:DB_ICON
$s.Description = 'Quiet soap bubbles on the desktop'
$s.Save()
"""


def install():
    for folder in ("bubbles", "shaders", "assets"):
        shutil.copytree(SOURCE / folder, TARGET / folder, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(SOURCE / LAUNCHER, TARGET / LAUNCHER)
    env = dict(os.environ, DB_LINK=str(SHORTCUT),
               DB_PYTHON=str(Path(sys.executable).with_name("pythonw.exe")),
               DB_LAUNCHER=str(TARGET / LAUNCHER), DB_FOLDER=str(TARGET),
               DB_ICON=str(TARGET / "assets" / "bubble.ico"))
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", SCRIPT],
                   env=env, cwd=TARGET, check=True)
    print(f"Installed to {TARGET}\nStart menu entry: {SHORTCUT}")


def uninstall():
    sys.path.insert(0, str(SOURCE))
    from bubbles import autostart
    autostart.disable()
    SHORTCUT.unlink(missing_ok=True)
    if TARGET.exists():
        shutil.rmtree(TARGET)
    print("Removed. Your settings are kept in %APPDATA%\\desktop-bubbles.")


if __name__ == "__main__":
    uninstall() if "--uninstall" in sys.argv[1:] else install()
