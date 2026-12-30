"""Tight groups of jellyfish that drift around the sea and sting algae next to them. Fish eat them."""
import math
import random

import numpy as np

from pygame import Vector2

import cfg
from entities.algae import Algae
from entities.entity import Detail
from entities.moving_entity import LARGE, NEIGHBORS, SMALL, MovingEntity, is_sea, offsets_within

# The kinds, in the order of their columns in the sprite sheet, and the column of the first one. They only look different
KINDS = ["Moon jellyfish", "Red jellyfish"]
FIRST_COLUMN = 9
SPRITES_AT_LEVEL = [
    (SMALL, SMALL),
    (SMALL, SMALL, SMALL),
    (LARGE, SMALL, SMALL),
    (LARGE, LARGE, SMALL, SMALL),
    (LARGE, LARGE, LARGE, SMALL, SMALL),
]
SPRITE_TILES = 0.42

# How far away others of its kind belong to its group, in tiles in any direction, and how big a group can grow
GROUP_DISTANCE = 6
GROUP_SIZE = 9
# How many times as likely it is to drift to a tile that is closer to the middle of its group than to one that isn't
CLUMPING = 12
# In a full group, the young drift away instead with this chance, to start a new group this many tiles away. They only settle where
# no other jellyfish are within SETTLE_ROOM tiles
SETTLE_CHANCE = 0.25
SETTLE_DISTANCE = (15, 45)
SETTLE_ROOM = 28

# How much health a sting takes from every algae next to it, and the chance each tick of one, which is every 2 seconds
STING_DAMAGE = 10
STING_CHANCE = 1 / 120

# How far each sprite bobs up and down, in tiles, and the range of how long that takes, in milliseconds. The same as for algae
BOB_HEIGHT = 0.07
BOB_TIME = (5000, 8000)

# How many groups a new world starts with for every 1000 tiles of sea, and the fewest and most jellyfish in each
GROUPS_PER_1000 = 0.8
START_SIZE = (4, 9)


class Jellyfish(MovingEntity):
    """The jellyfish on one tile. They grow through 5 levels by themselves, and at level 5, they have young each time their age is
    full, while there is room in their group."""

    # This has to be at least as high as age_chance and STING_CHANCE
    tick_chance = 0.05
    max_level = len(SPRITES_AT_LEVEL)
    # They grow a level in about 2,000 ticks and live for about 33,000, which are 33 seconds and 9 minutes
    age_chance = 0.05
    full_age = 100
    lifetime_chance = 0.003
    full_lifetime = 100
    heal_chance = 1 / 60
    # They drift the same way as algae
    move_time = (3000, 4800)
    glide_time = 6500

    def __init__(self, position, kind, **options):
        """kind: an index in KINDS.
        options: the same as for MovingEntity."""
        super().__init__(position, **options)
        self.kind = kind
        self.floats = self.make_floats(len(SPRITES_AT_LEVEL[-1]), BOB_TIME)

    def description(self):
        return f"{KINDS[self.kind]}, level {self._level}"

    def details(self, map):
        if self.algae_beside(map): state = "Stinging algae"
        elif self._level < self.max_level: state = "Growing"
        else: state = "Having young" if len(self.group_around(map)) + 1 < GROUP_SIZE else "In a full group"
        return super().details(map) + [Detail("Group", str(len(self.group_around(map)) + 1)), Detail("Doing", state)]

    def group_around(self, map):
        """The (dx, dy) of every other one of its kind in its group."""
        x, y = int(self.position.x), int(self.position.y)
        found = ((dx, dy, map.moving_on_tile(x + dx, y + dy)) for dx, dy in offsets_within(GROUP_DISTANCE))
        return [(dx, dy) for dx, dy, other in found if isinstance(other, Jellyfish) and other.kind == self.kind]

    def algae_beside(self, map):
        x, y = int(self.position.x), int(self.position.y)
        around = [map.moving_on_tile(x + dx, y + dy) for dx, dy in NEIGHBORS]
        return [entity for entity in around if isinstance(entity, Algae)]

    def tick(self, map):
        super().tick(map)
        if not self.on_map or not self.roll(STING_CHANCE): return
        for algae in self.algae_beside(map): algae.take_damage(map, STING_DAMAGE)

    def get_older(self, map):
        super().get_older(map)
        if self.age < self.full_age: return
        self.age = 0
        if self._level < self.max_level: self.level += 1
        elif len(self.group_around(map)) + 1 < GROUP_SIZE: self.place_young(map, Jellyfish(self.position, self.kind))
        elif random.random() < SETTLE_CHANCE: self.start_group(map)

    def start_group(self, map):
        """Let young drift to a random place farther away, if there is room for a new group there."""
        angle, distance = random.uniform(0, math.tau), random.uniform(*SETTLE_DISTANCE)
        spot = round(self.position.x + math.cos(angle) * distance), round(self.position.y + math.sin(angle) * distance)
        if not is_sea(map, *spot): return
        young = Jellyfish((map.ix(spot[0]), map.iy(spot[1])), self.kind)
        if not young.others_within(map, SETTLE_ROOM): map.add_entity(young)

    def move(self, map):
        """Drift to a neighboring tile, most likely towards the middle of its group."""
        x, y = int(self.position.x), int(self.position.y)
        spots = [(dx, dy) for dx, dy in NEIGHBORS if self.is_open(map, x + dx, y + dy)]
        if not spots: return
        group = self.group_around(map)
        weights = None
        if group:
            # The middle of the group includes itself
            middle = [sum(offset[axis] for offset in group) / (len(group) + 1) for axis in (0, 1)]
            distance = math.hypot(*middle)
            weights = [CLUMPING if math.hypot(middle[0] - dx, middle[1] - dy) < max(distance, 1.5) else 1 for dx, dy in spots]
        dx, dy = random.choices(spots, weights)[0]
        self.move_to(map, x + dx, y + dy)

    @staticmethod
    def populate(map):
        """Scatter groups of jellyfish of random ages over a new world's sea."""
        sea = np.argwhere(map.tile < cfg.beach).tolist()
        for x, y in random.sample(sea, round(len(sea) * GROUPS_PER_1000 / 1000)):
            kind = random.randrange(len(KINDS))
            for _ in range(random.randint(*START_SIZE)):
                # Spots on land or with something else on them are refused, which makes some groups smaller
                map.add_entity(Jellyfish((x + random.randint(-1, 1), y + random.randint(-1, 1)), kind,
                                         level=random.randint(1, Jellyfish.max_level), age=random.randrange(Jellyfish.full_age),
                                         lifetime=random.randrange(Jellyfish.full_lifetime)))

    def images(self, graphics, offset=Vector2(0, 0)):
        return self.bobbing_images(graphics, offset, self.floats, SPRITES_AT_LEVEL[self._level - 1], FIRST_COLUMN + self.kind,
                                   SPRITE_TILES, BOB_HEIGHT)
