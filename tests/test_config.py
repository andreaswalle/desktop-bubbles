import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bubbles import config  # noqa: E402


class ConfigFile(unittest.TestCase):
    def test_default_text_matches_built_in_defaults(self):
        self.assertEqual(config.parse(config.DEFAULT_TEXT), config.Config())
        self.assertEqual(config.parse(""), config.Config())

    def test_mistakes_are_explained(self):
        for text, reason in (("count = 99", "between"), ("count = 2.5", "whole"),
                             ("speed = 'fast'", "number"), ("sped = 3", "unknown"),
                             ("min_diameter = 300", "larger"), ("count = ", "")):
            with self.assertRaisesRegex(ValueError, reason):
                config.parse(text)

    def test_watcher_reports_each_change_once(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder, "config.toml")
            watcher = config.Watcher(file)
            self.assertEqual(watcher.poll(), config.Config())  # no file yet
            self.assertIsNone(watcher.poll())
            file.write_text("count = 3", encoding="utf-8-sig")
            self.assertEqual(watcher.poll().settings.count, 3)
            self.assertIsNone(watcher.poll())
            file.write_text("count = 0")
            os.utime(file, (1, 1))
            with self.assertRaises(ValueError):
                watcher.poll()
            self.assertIsNone(watcher.poll())


if __name__ == "__main__":
    unittest.main()
