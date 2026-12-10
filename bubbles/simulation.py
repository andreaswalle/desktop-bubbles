"""How bubbles drift, appear and leave. Pure Python with no Windows dependencies."""

import math
import random
from dataclasses import dataclass, field


@dataclass
class Settings:
    count: int = 7
    min_diameter: float = 60
    max_diameter: float = 190
    speed: float = 12            # typical drift, pixels per second
    max_speed: float = 18        # drift limit without the cursor
    cursor_strength: float = 1   # 0 turns the cursor's air current off
    fade_seconds: float = 4.5
    min_life: float = 150
    max_life: float = 420


CURSOR_REACH = 220       # pixels
CURSOR_MAX_PUSH = 12     # pixels per second
RESPONSE_SECONDS = 2.5   # how lazily bubbles follow the air


@dataclass
class Bubble:
    x: float
    y: float
    radius: float
    depth: float             # 0 far away, 1 near
    seed: float
    life: float
    vx: float = 0.0
    vy: float = 0.0
    age: float = 0.0
    leaving: float | None = field(default=None)  # seconds since it began to fade out


def smoothstep(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def limit(x, y, maximum):
    size = math.hypot(x, y)
    if size <= maximum:
        return x, y
    return x * maximum / size, y * maximum / size


class Simulation:
    def __init__(self, width, height, settings=None, rng=None):
        self.width, self.height = width, height
        self.settings = settings or Settings()
        self.rng = rng or random.Random()
        self.bubbles = []
        self.time = self.rng.uniform(0, 1000)
        self._next_spawn = 0.5
        self._filling = True  # the first bubbles follow each other closely
        self._cursor = None
        self._wind = (0.0, 0.0)
        # A stream function made of slow waves gives divergence-free air:
        # bubbles circulate instead of collecting in one place.
        self._waves = []
        for wavelength, weight in ((1500, 1.0), (1050, 0.7), (640, 0.35)):
            for _ in range(2):
                angle = self.rng.uniform(0, math.tau)
                k = math.tau / (wavelength * self.rng.uniform(0.85, 1.15))
                self._waves.append((k * math.cos(angle), k * math.sin(angle), weight,
                                    self.rng.uniform(0.02, 0.05) * self.rng.choice((-1, 1)),
                                    self.rng.uniform(0, math.tau)))

    def air(self, x, y):
        """Air direction and strength; magnitude is roughly one."""
        u = v = 0.0
        for kx, ky, weight, omega, phase in self._waves:
            c = math.cos(kx * x + ky * y + omega * self.time + phase) * weight
            k = math.hypot(kx, ky)
            u += c * ky / k
            v -= c * kx / k
        return u, v

    def opacity(self, b):
        fade = smoothstep(b.age / self.settings.fade_seconds)
        if b.leaving is not None:
            fade *= 1 - smoothstep(b.leaving / self.settings.fade_seconds)
        return fade * (0.8 + 0.2 * b.depth)

    def step(self, dt, cursor=None):
        """Advance by dt seconds. `cursor` is its position over the bare desktop."""
        dt = min(dt, 0.1)
        self.time += dt
        self._update_wind(dt, cursor)
        for b in self.bubbles:
            self._move(b, dt)
        self._life_cycle(dt)

    def _update_wind(self, dt, cursor):
        target = (0.0, 0.0)
        if cursor and self._cursor and dt > 0:
            target = limit((cursor[0] - self._cursor[0]) / dt,
                           (cursor[1] - self._cursor[1]) / dt, 900)
        self._cursor = cursor or self._cursor
        if cursor is None:
            self._cursor = None
        blend = 1 - math.exp(-dt / 0.35)
        self._wind = tuple(a + (b - a) * blend for a, b in zip(self._wind, target))

    def _move(self, b, dt):
        s = self.settings
        pace = s.speed * (0.6 + 0.4 * b.depth)
        u, v = self.air(b.x, b.y)
        tx, ty = u * pace, v * pace - 0.3 * pace

        for other in self.bubbles:
            if other is b:
                continue
            dx, dy = b.x - other.x, b.y - other.y
            distance = math.hypot(dx, dy) or 1.0
            comfort = (b.radius + other.radius) * 1.15 + 40
            if distance < comfort:
                push = 2.2 * s.max_speed * (1 - distance / comfort)
                tx += dx / distance * push
                ty += dy / distance * push
        tx, ty = limit(tx, ty, s.max_speed)

        if self._cursor:
            distance = math.hypot(b.x - self._cursor[0], b.y - self._cursor[1])
            near = math.exp(-(distance / CURSOR_REACH) ** 2)
            wx, wy = limit(self._wind[0] * 0.05, self._wind[1] * 0.05, CURSOR_MAX_PUSH)
            tx += wx * near * s.cursor_strength
            ty += wy * near * s.cursor_strength

        blend = 1 - math.exp(-dt / RESPONSE_SECONDS)
        b.vx += (tx - b.vx) * blend
        b.vy += (ty - b.vy) * blend
        b.x += b.vx * dt
        b.y += b.vy * dt

    def _life_cycle(self, dt):
        fade = self.settings.fade_seconds
        for b in self.bubbles:
            b.age += dt
            if b.leaving is not None:
                b.leaving += dt

        def gone(b):
            margin = b.radius * 1.1 + 4
            outside = (b.x < -margin or b.x > self.width + margin
                       or b.y < -margin or b.y > self.height + margin)
            return outside or (b.leaving is not None and b.leaving >= fade)

        self.bubbles = [b for b in self.bubbles if not gone(b)]
        self._next_spawn -= dt
        if any(b.age < fade or b.leaving is not None for b in self.bubbles):
            return  # only one bubble appears or disappears at a time

        expired = [b for b in self.bubbles if b.age > b.life]
        if expired or len(self.bubbles) > self.settings.count:
            max(expired or self.bubbles, key=lambda b: b.age).leaving = 0.0
        elif len(self.bubbles) < self.settings.count and self._next_spawn <= 0:
            self._spawn()
            self._filling = self._filling and len(self.bubbles) < self.settings.count
            self._next_spawn = 0 if self._filling else fade + self.rng.uniform(1, 7)

    def _spawn(self):
        s, rng = self.settings, self.rng
        size = rng.random() ** 1.5  # more small than large
        radius = (s.min_diameter + (s.max_diameter - s.min_diameter) * size) / 2
        best, best_room = None, -math.inf
        for _ in range(24):  # the emptiest of several random places
            x = rng.uniform(radius * 1.5, max(radius * 1.5, self.width - radius * 1.5))
            y = rng.uniform(self.height * 0.2, max(self.height * 0.2, self.height - radius * 1.5))
            room = min((math.hypot(x - b.x, y - b.y) - b.radius - radius
                        for b in self.bubbles), default=0)
            if room > best_room:
                best, best_room = (x, y), room
        if self.bubbles and best_room < 40:
            return
        depth = min(1.0, max(0.0, size ** 0.5 + rng.uniform(-0.1, 0.1)))
        b = Bubble(*best, radius, depth, rng.uniform(0, 100), rng.uniform(s.min_life, s.max_life))
        u, v = self.air(b.x, b.y)
        pace = s.speed * (0.6 + 0.4 * depth)
        b.vx, b.vy = limit(u * pace, (v - 0.3) * pace, s.max_speed)
        self.bubbles.append(b)
