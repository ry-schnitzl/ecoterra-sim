"""The body of a dead whale, which drifts until it washes up on land and decays there. Fish and sharks eat from it
while it is in the water."""
import math
import random

from pygame import Vector2

from entities.entity import Detail
from entities.moving_entity import LARGE, MovingEntity, is_sea

# Its column in the sprite sheet and how many tiles wide it is drawn, the same as a living whale
WHALE_COLUMN = 7
WHALE_TILES = 1.4
# How far it goes up and down, in tiles, and the range of how long that takes, in milliseconds
BOB_HEIGHT = 0.06
BOB_TIME = (12000, 18000)
# How many ticks it waits to try again when something is in the way, and how many tiles further on it looks for an open one
RETRY_TIME = 60
SKIP_TILES = 3


class WhaleCarcass(MovingEntity):
    """A dead whale. It keeps the health the whale had, and is gone when that has all been eaten, or when it has decayed on land."""

    tick_chance = 0.05
    max_level = 1
    max_health = 1000
    age_chance = 0
    lifetime_chance = 0
    # It drifts one tile in 10 seconds, without stopping
    glide_time = 10000
    # The shortest and longest time that it lies on land, in ticks, which are 200 and 260 seconds
    decay_time = (12000, 15600)

    def __init__(self, position, **options):
        super().__init__(position, **options)
        # The single direction that it drifts in, and how far it got, which isn't rounded to whole tiles
        angle = random.uniform(0, math.tau)
        self.direction = Vector2(math.cos(angle), math.sin(angle))
        self.drifted = Vector2(self.position) + (0.5, 0.5)
        self.is_beached = False
        # How many ticks it lies on land, counted from when it arrives there
        self.full_decay = random.randint(*self.decay_time)
        # How far it has decayed, from 0 to 1
        self.decay = 0
        self.floats = [(0.5, 0.5, random.random() < 0.5, random.uniform(*BOB_TIME), random.random())]

    def description(self):
        return "Dead whale" + (", washed up" if self.is_beached else "")

    def details(self, map):
        shown = [detail for detail in super().details(map) if detail.label != "Level"]
        if not self.is_beached: return shown + [Detail("Doing", "Drifting")]
        return shown[:2] + [Detail("Decayed", f"{self.decay:.0%}", self.decay), Detail("Doing", "Decaying")]

    def is_valid_location(self, map):
        # It can wash up on any land next to the sea
        return True

    def tick(self, map):
        super().tick(map)
        if not self.is_beached or not self.has_arrived(map): return
        self.decay = (map.ticks - self.arrives_at) / self.full_decay
        if self.decay >= 1: map.remove_entity(self)

    def plan_move(self, map, soon=False):
        if self.is_beached: return
        self.next_move = self.arrives_at if self.arrives_at > map.ticks else map.ticks + RETRY_TIME
        map.moves.setdefault(self.next_move, []).append(self)

    def move(self, map):
        """Drift to the next tile in its direction. If something is in the way, it drifts past it."""
        for tiles in range(1, SKIP_TILES + 1):
            spot = self.drifted + self.direction * tiles
            x, y = math.floor(spot.x), math.floor(spot.y)
            if map.moving_on_tile(x, y) is not None: continue
            here = math.floor(self.drifted.x), math.floor(self.drifted.y)
            # From the tile it is on, so that the glide goes the short way when the map wraps around
            if not self.move_to(map, self.position.x + x - here[0], self.position.y + y - here[1]): continue
            self.drifted = spot
            self.is_beached = not is_sea(map, x, y)
            return

    def images(self, graphics, offset=Vector2(0, 0)):
        height = 0 if self.is_beached and not any(self.glide_offset()) else BOB_HEIGHT
        images = self.bobbing_images(graphics, offset, self.floats, (LARGE,), WHALE_COLUMN, WHALE_TILES, height)
        if not self.decay: return images
        # It fades away while it decays
        faded = []
        for base, sprite, position in images:
            sprite = sprite.copy()
            sprite.set_alpha(round(255 * (1 - self.decay)))
            faded.append((base, sprite, position))
        return faded
