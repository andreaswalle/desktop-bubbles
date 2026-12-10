import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bubbles.simulation import CURSOR_MAX_PUSH, Simulation  # noqa: E402

DT = 1 / 30


def simulate(seed, seconds, cursor=lambda t: None):
    sim = Simulation(1920, 1080, rng=random.Random(seed))
    for i in range(int(seconds / DT)):
        before = {id(b): (b, b.x, b.y, sim.opacity(b)) for b in sim.bubbles}
        sim.step(DT, cursor(i * DT))
        yield sim, before


class CalmMotion(unittest.TestCase):
    def test_slow_smooth_and_one_change_at_a_time(self):
        for seed in range(3):
            for sim, before in simulate(seed, 1200):
                self.assertLessEqual(len(sim.bubbles), sim.settings.count)
                fading = 0
                for b in sim.bubbles:
                    self.assertLessEqual(math.hypot(b.vx, b.vy), sim.settings.max_speed + 1e-6)
                    fading += b.age < sim.settings.fade_seconds or b.leaving is not None
                    old = before.get(id(b))
                    if old and old[0] is b:
                        self.assertLess(math.hypot(b.x - old[1], b.y - old[2]), 1)
                        self.assertLess(abs(sim.opacity(b) - old[3]), 0.02)
                    else:
                        self.assertLess(sim.opacity(b), 0.02)
                self.assertLessEqual(fading, 1)

    def test_bubbles_do_not_overlap(self):
        for seed in range(3):
            for sim, _ in simulate(seed, 1200):
                for i, a in enumerate(sim.bubbles):
                    for b in sim.bubbles[i + 1:]:
                        self.assertGreater(math.hypot(a.x - b.x, a.y - b.y), a.radius + b.radius)

    def test_desktop_stays_populated(self):
        counts = [len(sim.bubbles) for sim, _ in simulate(1, 3600)][int(120 / DT):]
        self.assertGreaterEqual(min(counts), 2)
        self.assertGreater(sum(counts) / len(counts), 4.5)

    def test_frantic_cursor_stays_gentle(self):
        def shake(t):
            return 960 + 900 * math.sin(t * 9), 540 + 500 * math.sin(t * 7)

        for sim, _ in simulate(2, 300, shake):
            for b in sim.bubbles:
                self.assertLessEqual(math.hypot(b.vx, b.vy),
                                     sim.settings.max_speed + CURSOR_MAX_PUSH + 1e-6)


if __name__ == "__main__":
    unittest.main()
