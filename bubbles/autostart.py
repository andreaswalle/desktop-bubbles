"""Start with Windows, for the current user only. Off unless switched on in the menu."""

import sys
import winreg
from pathlib import Path

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Task Manager records here when the user disables a startup app.
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
NAME = "DesktopBubbles"
LAUNCHER = Path(__file__).resolve().parent.parent / "Desktop Bubbles.pyw"


def _read(key, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except FileNotFoundError:
        return None


def _delete(key, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as handle:
            winreg.DeleteValue(handle, name)
    except FileNotFoundError:
        pass


def available():
    """Only an installed copy: a project on a network or WSL path may be missing at logon."""
    return LAUNCHER.is_file() and not str(LAUNCHER).startswith("\\\\")


def enabled():
    if _read(RUN, NAME) is None:
        return False
    approved = _read(APPROVED, NAME)
    return not (approved and approved[0] & 1)


def enable():
    python = Path(sys.executable).with_name("pythonw.exe")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as handle:
        winreg.SetValueEx(handle, NAME, 0, winreg.REG_SZ, f'"{python}" "{LAUNCHER}"')
    _delete(APPROVED, NAME)


def disable():
    _delete(RUN, NAME)
    _delete(APPROVED, NAME)
