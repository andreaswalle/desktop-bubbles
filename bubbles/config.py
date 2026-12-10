"""The user's settings file. Changes apply as soon as the file is saved."""

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .simulation import Settings

FOLDER = Path(os.environ.get("APPDATA", Path.home()), "desktop-bubbles")
FILE = FOLDER / "config.toml"

DEFAULT_TEXT = """\
# Desktop Bubbles settings. Save this file and the changes apply right away.
# Delete it to get the defaults back.

count = 7              # how many bubbles, 1 to 15
min_diameter = 60      # smallest bubble in pixels (applies to new bubbles)
max_diameter = 190     # largest bubble in pixels (applies to new bubbles)
speed = 12             # drift in pixels per second, 2 to 60
opacity = 1.0          # 0.2 is barely there, 1.0 is the normal look
iridescence = 0.55     # rainbow colours, 0.0 to 1.0
cursor_strength = 1.0  # how much the mouse stirs the air, 0.0 is off, up to 3.0
"""

LIMITS = {
    "count": (1, 15), "min_diameter": (20, 400), "max_diameter": (20, 400), "speed": (2, 60),
    "opacity": (0.2, 1), "iridescence": (0, 1), "cursor_strength": (0, 3),
}


@dataclass
class Config:
    settings: Settings = field(default_factory=Settings)
    opacity: float = 1.0
    iridescence: float = 0.55


def parse(text):
    """Turn the file's text into a Config. Raises ValueError with a readable reason."""
    values = tomllib.loads(text)  # TOMLDecodeError is a ValueError
    for name, value in values.items():
        if name not in LIMITS:
            raise ValueError(f"unknown setting '{name}'")
        low, high = LIMITS[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} must be a number")
        if not low <= value <= high:
            raise ValueError(f"{name} must be between {low} and {high}")
    if not isinstance(values.get("count", 1), int):
        raise ValueError("count must be a whole number")
    config = Config()
    config.opacity = values.pop("opacity", config.opacity)
    config.iridescence = values.pop("iridescence", config.iridescence)
    for name, value in values.items():
        setattr(config.settings, name, value)
    if config.settings.min_diameter > config.settings.max_diameter:
        raise ValueError("min_diameter is larger than max_diameter")
    config.settings.max_speed = 1.5 * config.settings.speed
    return config


def ensure_file():
    FOLDER.mkdir(parents=True, exist_ok=True)
    if not FILE.exists():
        FILE.write_text(DEFAULT_TEXT, encoding="utf-8")


class Watcher:
    def __init__(self, file=FILE):
        self._file, self._seen = file, object()

    def poll(self):
        """A new Config if the file changed, otherwise None. Raises ValueError once
        per faulty version of the file."""
        try:
            stamp = self._file.stat().st_mtime_ns
        except OSError:
            stamp = None
        if stamp == self._seen:
            return None
        if stamp is None:
            self._seen = stamp
            return Config()
        try:
            text = self._file.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as error:
            self._seen = stamp
            raise ValueError("the file is not saved as UTF-8 text") from error
        except OSError:
            return None  # being written right now; try again at the next poll
        self._seen = stamp
        return parse(text)
