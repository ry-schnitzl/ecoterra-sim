"""Clouds of algae that drift around the sea in clumps of their own color. Fish eat them."""
import math
import random

import numpy as np

from pygame import Vector2, time

import cfg
from entities.entity import Detail
from entities.moving_entity import LARGE, NEIGHBORS, SMALL, MovingEntity
from entities.sessile_ocean_life import SHELL_MIN_SCALE

# The colors, in the order of their columns in the sprite sheet, and the column of the first one
COLORS = ["Red", "Green", "Purple"]
FIRST_COLUMN = 12

# The sprites drawn at each level, from level 1 to level 3
SPRITES_AT_LEVEL = [(SMALL, SMALL, SMALL), (LARGE, SMALL, SMALL), (LARGE, LARGE, SMALL, SMALL)]
# How many tiles wide a sprite is drawn
SPRITE_TILES = 0.35
# Algae are only drawn when each tile is at least this many pixels wide, the same as shellfish
MIN_SCALE = SHELL_MIN_SCALE

# How far away other algae count as nearby, in tiles in any direction
NEARBY_DISTANCE = 10
# Algae stop growing and making new algae while at least this many others of any color are nearby. Only one algae of any color can be level 3 in
# the same area: the others can't grow to level 3 near it, and it never drifts close to another one
CROWDED_COUNT = 15
# How many times as likely algae are to drift to a tile that is closer to the highest level algae of their color nearby
# than to one that isn't. 1 would make them drift at random, so higher numbers make tighter clumps
CLUMPING = 4

# How far each sprite bobs up and down, in tiles, and the range of how long that takes, in milliseconds
BOB_HEIGHT = 0.07
BOB_TIME = (5000, 8000)

# How many clumps a new world starts with for every 1000 tiles of sea, and the fewest and most algae in each
CLUMPS_PER_1000 = 7
CLUMP_SIZE = (3, 8)


def grid_around(map, x, y, distance):
    """The square of map.algae_grid within a distance of a tile, wrapping around the map."""
    grid = map.algae_grid
    width, height = grid.shape
    if distance <= x < width - distance and distance <= y < height - distance:
        return grid[x - distance:x + distance + 1, y - distance:y + distance + 1]
    reach = np.arange(-distance, distance + 1)
    return grid.take((x + reach) % width, axis=0).take((y + reach) % height, axis=1)


def square_around(map, x, y, distance):
    """The tiles within a distance of a tile, wrapping around the map, for indexing the map's grids."""
    width, height = map.algae_grid.shape
    if distance <= x < width - distance and distance <= y < height - distance:
        return slice(x - distance, x + distance + 1), slice(y - distance, y + distance + 1)
    # Each tile only once, even if the map is smaller than the square
    return np.ix_(np.unique(np.arange(x - distance, x + distance + 1) % width),
                  np.unique(np.arange(y - distance, y + distance + 1) % height))


def offsets_of(mask, distance):
    """The (dx, dy) of every True tile in a square made with grid_around, compared to its middle."""
    size = 2 * distance + 1
    return [(index // size - distance, index % size - distance) for index in mask.ravel().nonzero()[0].tolist()]


def algae_nearby(map, x, y, distance):
    """The (dx, dy) of every algae within a distance of a tile in any direction, leaving out the tile itself."""
    return [offset for offset in offsets_of(grid_around(map, int(x), int(y), distance), distance) if offset != (0, 0)]


class Algae(MovingEntity):
    """The algae on one tile. It grows through 3 levels by itself, and at level 3, it makes a new algae each time its age
    is full. It does neither while it is crowded."""

    # This has to be at least as high as age_chance
    tick_chance = 0.3
    max_level = len(SPRITES_AT_LEVEL)
    # It grows a level in about 330 ticks and lives for about 33,000, which are 6 seconds and 9 minutes. Fish need algae to
    # grow this fast: in tests of 10 hours they lasted at 0.3, but slowly faded at 0.2
    age_chance = 0.3
    full_age = 100
    lifetime_chance = 0.003
    full_lifetime = 100
    # It heals completely in about 6,000 ticks, which are 100 seconds
    heal_chance = 1 / 60
    # It drifts to a neighboring tile every 50 to 80 seconds, and glides there in 6.5 seconds
    move_time = (3000, 4800)
    glide_time = 6500

    def __init__(self, position, color, **options):
        """color: which color it is, as a name such as "Red" or an index in COLORS.
        options: the same as for MovingEntity."""
        super().__init__(position, **options)
        self.color = COLORS.index(color) if isinstance(color, str) else color
        # Where each of its sprites is in the tile, whether it is mirrored, how long it takes to bob up and down, and where in
        # that it starts
        self.floats = [(random.uniform(0.25, 0.75), random.uniform(0.3, 0.7), random.random() < 0.5,
                        random.uniform(*BOB_TIME), random.random()) for _ in SPRITES_AT_LEVEL[-1]]

    def description(self):
        return f"{COLORS[self.color]} algae, level {self._level}"

    def details(self, map):
        nearby = len(algae_nearby(map, *self.position, NEARBY_DISTANCE))
        if nearby >= CROWDED_COUNT: state = "Too crowded to grow"
        elif self._level == self.max_level: state = "Making new algae"
        elif self._level == self.max_level - 1 and self.leaders_nearby(map): state = "Too close to a level 3"
        else: state = "Growing"
        return super().details(map) + [Detail("Algae nearby", str(nearby)), Detail("Doing", state)]

    def set_tile(self, map, x, y, level):
        """Write its color and a level to a tile of the map's algae_grid, or 0 for no algae, and keep the counts of the algae
        nearby up to date. This has to happen whenever it moves or its level changes on the map."""
        old = map.algae_grid[x, y]
        map.algae_grid[x, y] = self.color * self.max_level + level if level else 0
        added = (level > 0) - int(old > 0)
        leaders = (level == self.max_level) - int(old > 0 and old % self.max_level == 0)
        if not added and not leaders: return
        around = square_around(map, x, y, NEARBY_DISTANCE)
        if added: map.algae_nearby[around] += added
        if leaders: map.algae_leaders_nearby[around] += leaders

    def on_add(self, map):
        super().on_add(map)
        self.set_tile(map, int(self.position.x), int(self.position.y), self._level)

    def on_remove(self, map):
        self.set_tile(map, int(self.position.x), int(self.position.y), 0)

    def on_move(self, map, old):
        self.set_tile(map, *old, 0)
        self.set_tile(map, int(self.position.x), int(self.position.y), self._level)

    def leaders_nearby(self, map, distance=NEARBY_DISTANCE):
        """The (dx, dy) of every other level 3 algae of any color within a distance."""
        around = grid_around(map, int(self.position.x), int(self.position.y), distance)
        leaders = offsets_of((around > 0) & (around % self.max_level == 0), distance)
        return [offset for offset in leaders if offset != (0, 0)]

    def get_older(self, map):
        """Grow when its age is full, or make a new algae at level 3. While it can't, its age stays full and it keeps trying."""
        super().get_older(map)
        if self.age < self.full_age: return
        x, y = int(self.position.x), int(self.position.y)
        # It counts itself too
        if map.algae_nearby[x, y] - 1 >= CROWDED_COUNT: return
        if self._level == self.max_level:
            if self.place_young(map, Algae(self.position, self.color)): self.age = 0
            return
        if self._level == self.max_level - 1 and map.algae_leaders_nearby[x, y]: return
        self.age = 0
        self.level += 1
        self.set_tile(map, x, y, self._level)

    def move(self, map):
        """Drift to a neighboring tile, more likely towards the highest level algae of its color. Level 3 algae drift at
        random and the rest of the clump follows, but they stay away from other level 3 algae."""
        x, y = int(self.position.x), int(self.position.y)
        spots = [(dx, dy) for dx, dy in NEIGHBORS if self.is_open(map, x + dx, y + dy)]
        weights = None
        if self._level == self.max_level:
            leaders = self.leaders_nearby(map, NEARBY_DISTANCE + 1)
            spots = [(dx, dy) for dx, dy in spots
                     if all(max(abs(far_x - dx), abs(far_y - dy)) > NEARBY_DISTANCE for far_x, far_y in leaders)]
        elif spots:
            goal = self.clump_middle(map, x, y)
            if goal:
                # Tiles right next to it are always close enough
                distance = max(math.hypot(*goal), 1.5)
                weights = [CLUMPING if math.hypot(goal[0] - dx, goal[1] - dy) < distance else 1 for dx, dy in spots]
        if not spots: return
        dx, dy = random.choices(spots, weights)[0]
        self.move_to(map, x + dx, y + dy)

    def clump_middle(self, map, x, y):
        """The (dx, dy) of the closest of the highest level algae of its color nearby, or None if it is alone."""
        around = grid_around(map, x, y, NEARBY_DISTANCE)
        for level in range(self.max_level, 0, -1):
            same = [offset for offset in offsets_of(around == self.color * self.max_level + level, NEARBY_DISTANCE)
                    if offset != (0, 0)]
            if same: return min(same, key=lambda offset: offset[0] ** 2 + offset[1] ** 2)
        return None

    @staticmethod
    def populate(map):
        """Scatter clumps of algae of random ages over a new world's sea."""
        sea = np.argwhere(map.tile < cfg.beach).tolist()
        for x, y in random.sample(sea, round(len(sea) * CLUMPS_PER_1000 / 1000)):
            color = random.randrange(len(COLORS))
            for _ in range(random.randint(*CLUMP_SIZE)):
                spot = x + random.randint(-2, 2), y + random.randint(-2, 2)
                algae = Algae(spot, color, level=random.randint(1, 3), age=random.randrange(Algae.full_age),
                              lifetime=random.randrange(Algae.full_lifetime))
                if algae.level == Algae.max_level and algae.leaders_nearby(map): algae.level -= 1
                # Spots on land or with something else on them are refused, which makes some clumps smaller
                map.add_entity(algae)

    def images(self, graphics, offset=Vector2(0, 0)):
        if graphics.scale < MIN_SCALE: return []
        now = time.get_ticks()
        glide_x, glide_y = self.glide_offset()
        return [self.sprite_image(graphics, offset, x + glide_x,
                                  y + glide_y + BOB_HEIGHT * math.sin(math.tau * (now / bob_time + start)),
                                  FIRST_COLUMN + self.color, size, flipped, SPRITE_TILES)
                for size, (x, y, flipped, bob_time, start) in zip(SPRITES_AT_LEVEL[self._level - 1], self.floats)]
