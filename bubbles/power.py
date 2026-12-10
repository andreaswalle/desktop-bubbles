"""Windows settings that ask for less motion or less power use."""

import ctypes
from ctypes import wintypes as w


class POWER_STATUS(ctypes.Structure):
    _fields_ = [("ACLineStatus", w.BYTE), ("BatteryFlag", w.BYTE), ("BatteryLifePercent", w.BYTE),
                ("SystemStatusFlag", w.BYTE), ("LifeTime", w.DWORD), ("FullLifeTime", w.DWORD)]


def frame_rate():
    """Frames per second to aim for; 0 means hold still."""
    animations = w.BOOL(True)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(animations), 0)
    status = POWER_STATUS()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
    if not animations.value or status.SystemStatusFlag == 1:  # battery saver
        return 0
    return 20 if status.ACLineStatus == 0 else 30
