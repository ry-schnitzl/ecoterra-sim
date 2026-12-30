import functools
import itertools
import math
import os
import random

import numpy as np

from pygame import SRCALPHA, Surface, Vector2, image, transform

import cfg
from entities.entity import Detail, Entity

SMALL, MEDIUM, LARGE = 0, 1, 2

# The trees drawn at each level, from level 1 to level 5
TREES_AT_LEVEL = [
    [SMALL, SMALL],
    [MEDIUM, SMALL],
    [LARGE, MEDIUM, SMALL],
    [LARGE, MEDIUM, MEDIUM],
    [LARGE, LARGE, MEDIUM, MEDIUM],
]
MAX_LEVEL = len(TREES_AT_LEVEL)
MAX_TREES = max(len(trees) for trees in TREES_AT_LEVEL)
# The fewest and most extra small trees that stand on the neighboring tiles at each level, from level 1 to level 5.
# These are only drawn: they don't take up the neighboring tile or change how forests grow and spread
OUTER_TREES_AT_LEVEL = [(0, 0), (0, 0), (1, 2), (2, 3), (3, 4)]

# Each tick, a forest has an AGE_CHANCE of getting older, towards growing a level and towards spreading a new forest
# nearby, each with its own counter that goes back to 0 when it happens. It also has AGE_CHANCE * LIFETIME_CHANCE of
# counting up its lifetime, so on average it counts its lifetime on LIFETIME_CHANCE of the times it gets older
AGE_CHANCE = 0.001
LIFETIME_CHANCE=0.4
# The biomes that can grow forests are Generic up to just below River. The tree sheet has a column for each of them
FOREST_BIOMES = cfg.river // cfg.biome_slice
# Forests close to a river or the ocean multiply both chances by the age and lifetime modifiers when they are created.
# A modifier above 1 makes them get older or count their lifetime faster, and one below 1 slower. The effect is strongest
# right next to the water and fades evenly with distance, to nothing at WATER_DISTANCE + 1 tiles away, so a modifier only
# partly applies in between. A forest close to both gets both.
# The density modifiers multiply CROWDED_DENSITY for the tile a new forest would be planted on, so river banks can hold
# denser forests and coasts sparser ones. Dry biomes have high river modifiers, because water is what their trees lack:
# their river banks are about 40% forest, however bare the rest of the biome is.
# All of these are in biome order and go by the biome of the land, not the forest's trees, like CROWDED_DENSITY.
#                      Generic Desert Scrub Montane Medit Steppe Tundra Savan Thorn Taiga Tropics Rain Decid
WATER_DISTANCE     = [3,      3,     3,    3,      3,    3,     3,     3,    3,    3,    3,      3,   3]
RIVER_AGE_MOD      = [1.0,    1.0,   1.0,  1.0,    1.0,  1.0,   1.0,   1.0,  1.0,  1.0,  1.0,    1.0, 1.0]
RIVER_LIFETIME_MOD = [1.0,    1.0,   1.0,  1.0,    1.0,  1.0,   1.0,   1.0,  1.0,  1.0,  1.0,    1.0, 1.0]
RIVER_DENSITY_MOD  = [2,      6.5,   2,    2,      2,    4,     3.5,   2.7,  2.7,  2,    2,      2,   2]
OCEAN_AGE_MOD      = [1.0,    1.0,   1.0,  1.0,    1.0,  1.0,   1.0,   1.0,  1.0,  1.0,  1.0,    1.0, 1.0]
OCEAN_LIFETIME_MOD = [1.0,    1.0,   1.0,  1.0,    1.0,  1.0,   1.0,   1.0,  1.0,  1.0,  1.0,    1.0, 1.0]
OCEAN_DENSITY_MOD  = [0.75,   0.75,  0.75, 0.75,   0.75, 0.75,  0.75,  0.75, 0.75, 0.75, 0.75,   0.75, 0.75]
# Each biome's base age to grow a level, base age between spreads, and base lifetime, in biome order.
# A forest is removed from the map when it reaches its lifetime. It still gets its last chance to grow or spread first
#                Generic Desert Scrub Montane Medit Steppe Tundra Savan Thorn Taiga Tropics Rain Decid
AGE_TO_GROW   = [100,      100,     100,    100,      100,    100,     100,     100,    100,    100,    100,      100,   100]
AGE_TO_SPREAD = [100,      100,     100,    100,      100,    100,     100,     100,    100,    100,    100,      100,   100]
LIFETIME      = [100,     100,    100,   100,     100,   100,    100,    100,   100,   100,   100,     100,  100]
# Each level multiplies its biome's base by its modifier, from level 1 to 5. inf means forests at that level never
# grow, spread or die of old age. Levels after the last one that grows only come from forests that are created at them
inf = math.inf
GROW_LVL_MOD = [0.25, 0.25, 0.25, 0.25, inf]
SPREAD_LVL_MOD = [inf, inf, inf, inf, 0.2]
LIFETIME_LVL_MOD = [inf, 1, 1, 1, 1]

assert all(len(base) == FOREST_BIOMES for base in (AGE_TO_GROW, AGE_TO_SPREAD, LIFETIME)), "Every forest biome needs bases"
assert all(len(mod) == FOREST_BIOMES for mod in (WATER_DISTANCE, RIVER_AGE_MOD, RIVER_LIFETIME_MOD, RIVER_DENSITY_MOD,
                                                OCEAN_AGE_MOD, OCEAN_LIFETIME_MOD, OCEAN_DENSITY_MOD)), "Every forest biome needs water modifiers"
assert min(WATER_DISTANCE) >= 1, "Water has to affect at least the tiles next to it"
assert min(RIVER_DENSITY_MOD + OCEAN_DENSITY_MOD) > 0, "Density modifiers have to be above 0"
assert all(len(mod) == MAX_LEVEL for mod in (GROW_LVL_MOD, SPREAD_LVL_MOD, LIFETIME_LVL_MOD)), "Every level needs modifiers"
assert GROW_LVL_MOD[-1] == inf, "The top level can't grow"
# How each biome's forests spread and how dense they get, in biome order. Together these shape the forests: a low density
# with a long reach scatters lone trees, and a high density with a short reach grows thick, closed woods.
# SPREAD_DISTANCE and SPREAD_FALLOFF go by the biome of the forest that is spreading, because they are about its trees.
# CROWDED_DENSITY goes by the biome of the land the new forest would be planted on, because it is about how many trees
# the land can feed. So trees that spread over a border keep their own reach, but can't overfill a dry biome.
#
# SPREAD_DISTANCE: how far away a forest can spread a new one, in tiles in any direction.
# SPREAD_FALLOFF: how much more likely closer tiles are to get the new forest. Each tile's chance of being tried first
# is 1 / distance ** SPREAD_FALLOFF, so 0 makes every tile in reach equally likely.
# CROWDED_DENSITY: the more crowded the tiles around a spot are, the less likely a new forest is to be planted there.
# The chance falls evenly from 100% where none of the tiles around it that can grow trees have a forest, to 0% where
# CROWDED_DENSITY of them do. A gradual chance instead of a hard cutoff keeps forests from settling into stripes over
# many generations. It has to be above 0. Forests settle a bit below it.
#                  Generic Desert Scrub Montane Medit Steppe Tundra Savan Thorn Taiga Tropics Rain Decid
SPREAD_DISTANCE = [6,      10,    7,    5,      6,    9,     6,     9,    5,    6,    6,      4,   6]
SPREAD_FALLOFF  = [3.5,    2.0,   3.0,  4.0,    3.5,  2.5,   3.0,   2.0,  4.0,  3.0,  3.5,    3.5, 3.5]
CROWDED_DENSITY = [0.4,    0.06,  0.2,  0.4,    0.3,  0.1,   0.12,  0.15, 0.15,  0.55, 0.5,    0.7, 0.5]
# The tiles around a spot that count for crowding are the circle within CROWDED_DISTANCE. It is the same in every biome
CROWDED_DISTANCE = 4

assert all(len(base) == FOREST_BIOMES for base in (SPREAD_DISTANCE, SPREAD_FALLOFF, CROWDED_DENSITY)), "Every forest biome needs spreading and density values"
assert min(SPREAD_DISTANCE) >= 1, "Forests need at least one tile to spread to"
assert min(CROWDED_DENSITY) > 0, "Every forest biome needs a density above 0"

# How many moments of forests' lives are worked out for each biome when a new world is populated. The starting forests
# are each given one of them, so that they are a realistic mix of ages
LIFE_SAMPLES = 20000
# How many times a spreading forest picks a tile at random before it checks every tile in reach instead
SPREAD_TRIES = 20

# The tree sheet has a column for every biome in FOREST_BIOMES, starting with Generic, and a row for every size
SPRITE_PATH = os.path.join(os.path.dirname(__file__), "..", "assets", "tree.png")
SPRITE_SIZE = 16

# How many tiles wide a tree sprite is drawn. The trees only fill part of their sprite, so 1 lets them fit in a tile
TREE_SPRITE_TILES = 1.5
# How many pixels wide a tile is in the forest pictures, before they are scaled to the zoom. This keeps the tree sprites
# at their original size
PICTURE_TILE = SPRITE_SIZE / TREE_SPRITE_TILES
# The most pixels of scaled forest pictures to keep. A full screen only needs a fraction of this at any zoom
MAX_SCALED_PIXELS = 20_000_000
# Where the base of a tree's trunk can be placed within its tile, as fractions of the tile.
# The top of the tile is left out, so the trees stay mostly inside their own tile
SPOT_X_RANGE = (0.2, 0.8)
SPOT_Y_RANGE = (0.35, 0.95)
# Where the base of an extra tree's trunk can be, as fractions of the tile it belongs to: inside the outer ranges, but not
# inside the inner ones. The trees rise up from their base, so they start lower below the tile than above it
OUTER_X_RANGE, INNER_X_RANGE = (-0.55, 1.55), (-0.15, 1.15)
OUTER_Y_RANGE, INNER_Y_RANGE = (-0.45, 1.65), (-0.05, 1.3)
# How many random spots are tried for each extra tree. Fewer than for the main trees, so that they look more scattered
OUTER_SPOT_CANDIDATES = 4
# How many random spots are tried for each tree, keeping the one farthest from the others.
# More makes the trees spread out more evenly, but also makes their layout less random
SPOT_CANDIDATES = 30
# How many tree layouts are worked out when the game starts. Every forest uses one of them, picked at random
LAYOUT_COUNT = 64


def spread_spots(count, candidates=SPOT_CANDIDATES, rng=random):
    """Pick count random spots in a tile that are spread out as far from each other as possible.

    Each spot is the best of several random candidates: the one farthest from the spots picked before it. Because the
    spots are picked in order, any number of spots from the start of the list are also spread out, so the trees stay
    apart at every level. The first spot has no others to keep away from, so it keeps away from the middle of the
    tile instead, which makes the second spot land on the far side.

    rng: the random number generator to use, so that the layouts can be made without changing the game's own."""
    middle = Vector2(sum(SPOT_X_RANGE) / 2, sum(SPOT_Y_RANGE) / 2)
    spots = []
    for _ in range(count):
        options = [Vector2(rng.uniform(*SPOT_X_RANGE), rng.uniform(*SPOT_Y_RANGE)) for _ in range(candidates)]
        if spots: spots.append(max(options, key=lambda option: min(option.distance_to(spot) for spot in spots)))
        else: spots.append(max(options, key=lambda option: option.distance_to(middle)))
    return spots


def create_layouts(count=LAYOUT_COUNT):
    """Work out count tree layouts. layouts[layout][level - 1] is the (size, spot, flipped) of every tree drawn at that
    level, where flipped trees are mirrored from left to right. They are already sorted from the back of the tile to the front. All the levels of a layout share the same spots,
    so the trees don't jump around when a forest grows.
    The layouts use their own random number generator, so they are the same every game and don't use up the
    random numbers that world generation relies on."""
    rng = random.Random(0)
    flip_rng = random.Random(3)
    layouts = []
    for _ in range(count):
        spots = spread_spots(MAX_TREES, rng=rng)
        spots = [(spot.x, spot.y) for spot in spots]
        flips = [flip_rng.random() < 0.5 for _ in spots]
        layouts.append([sorted(zip(trees, spots, flips), key=lambda tree: tree[1][1]) for trees in TREES_AT_LEVEL])
    return layouts


def create_outer_layouts(count=LAYOUT_COUNT):
    """Work out where the extra small trees around each tree layout go. The result has a list for every layout, with
    the (level, spot, flipped) of each extra tree: the first level it is drawn at, its place compared to the forest's
    tile, and whether it is mirrored.
    Trees stay in place as a forest grows, and more are added around them.
    They have their own random number generator, so they don't change the main layouts or world generation."""
    rng = random.Random(1)
    flip_rng = random.Random(4)

    def random_spot():
        while True:
            spot = Vector2(rng.uniform(*OUTER_X_RANGE), rng.uniform(*OUTER_Y_RANGE))
            if not (INNER_X_RANGE[0] < spot.x < INNER_X_RANGE[1] and INNER_Y_RANGE[0] < spot.y < INNER_Y_RANGE[1]):
                return spot

    layouts = []
    for _ in range(count):
        # Whether this layout has closer to the fewest or the most trees, at every level
        fullness = rng.random()
        trees = []
        for level, (fewest, most) in enumerate(OUTER_TREES_AT_LEVEL, start=1):
            while len(trees) < fewest + round(fullness * (most - fewest)):
                options = [random_spot() for _ in range(OUTER_SPOT_CANDIDATES)]
                # Like the main trees, each one goes on the option that is farthest from the others
                spot = max(options, key=lambda option: min((option.distance_to(other) for _, other in trees), default=0))
                trees.append((level, spot))
        layouts.append([(level, (spot.x, spot.y), flip_rng.random() < 0.5) for level, spot in trees])
    return layouts


LAYOUTS = create_layouts()
OUTER_LAYOUTS = create_outer_layouts()


def water_effect(distance, reach):
    """How strongly water this far away affects a forest: 1 right next to it, falling evenly to 0 at reach + 1
    tiles away, where reach is the WATER_DISTANCE of the land's biome. Forests can't grow on water, so the closest they can be is 1 tile. Works on whole arrays too."""
    return np.clip(1 - (distance - 1) / reach, 0.0, 1.0)


def scaled(modifier, effect):
    """A modifier applied as strongly as the effect: all of it at 1, and none (a modifier of 1) at 0."""
    return 1 + (modifier - 1) * effect


@functools.lru_cache
def circle_offsets(radius):
    """The (dx, dy) offsets of every tile in a circle around a tile, as two arrays. A tile is inside when its distance
    is at most radius + 0.5, which rounds off the circle's edge instead of leaving single tiles poking out of it."""
    reach = np.arange(-radius, radius + 1)
    dx, dy = (offset.ravel() for offset in np.meshgrid(reach, reach, indexing="ij"))
    inside = dx ** 2 + dy ** 2 <= (radius + 0.5) ** 2
    return dx[inside], dy[inside]


@functools.lru_cache
def spread_offsets(biome):
    """The (dx, dy) of every tile that a biome's forests can spread to, and the running total of their weights, for
    picking one with random.choices. Closer tiles weigh more: each has a weight of 1 / distance ** SPREAD_FALLOFF."""
    distance, falloff = SPREAD_DISTANCE[biome], SPREAD_FALLOFF[biome]
    reach = range(-distance, distance + 1)
    offsets = [(dx, dy) for dx in reach for dy in reach if dx or dy]
    return offsets, list(itertools.accumulate(math.hypot(dx, dy) ** -falloff for dx, dy in offsets))


class Forest(Entity):
    """A forest on one tile. It grows through 5 levels, drawing more and bigger trees at each one."""

    # The map updates forests on this share of the ticks. It is the highest chance any forest can have of getting
    # older, so each forest then rolls its own age_chance and lifetime_chance against it
    tick_chance = min(1.0, AGE_CHANCE * max(max(1, river, ocean, river * ocean)
                                            for river, ocean in zip(RIVER_AGE_MOD, OCEAN_AGE_MOD)))

    # The tree sheet, cut into sprites
    sprites = None
    # The sprite map of whole forests: a picture with all of a forest's trees for each different looking forest, made the
    # first time it is seen. looks numbers each combination of biome and trees. scaled_pictures has the same pictures at
    # the zoom they were last drawn at
    looks = {}
    pictures = {}
    scaled_pictures = {}
    scaled_zoom = None
    scaled_pixels = 0

    def __init__(self, position, biome, level=1, age=0, lifetime=0, spread_age=0, health=100):
        """position: the forest's tile. It is rounded down to whole numbers, because forests only sit on tiles.
        biome: the biome number of the forest's trees, from Generic (0) up to just below River.
        level: how big the forest has grown, from 1 to 5.
        age: how far the forest is towards growing its next level, from 0 to its biome's AGE_TO_GROW times its
            level's GROW_LVL_MOD.
            It only counts at levels that can grow.
        lifetime: how long the forest has lived, counted up at random. It is removed when this reaches its biome's
            LIFETIME times its level's LIFETIME_LVL_MOD.
        spread_age: how far the forest is towards spreading again, from 0 to its biome's AGE_TO_SPREAD times its
            level's SPREAD_LVL_MOD.
            It only counts at levels that can spread."""
        super().__init__((int(position[0]), int(position[1])), health)
        if not self.is_valid_biome(biome):
            raise ValueError(f"Forests can't grow in the {cfg.biome_name[biome]} biome")
        self.biome = biome
        self.level = level
        self.age = age
        self.lifetime = lifetime
        self.spread_age = spread_age
        # The forest's own chances each tick of getting older and of counting up its lifetime. They depend on whether
        # it is close to a river or the ocean, so they are worked out when it is added to the map
        # How far the forest is from the nearest river and ocean tile, and how strongly each affects it, from 0 to 1
        self.river_distance = self.ocean_distance = inf
        self.river_effect = self.ocean_effect = 0.0
        self.age_chance = AGE_CHANCE
        self.lifetime_chance = AGE_CHANCE * LIFETIME_CHANCE

        # Which of the precomputed tree layouts the forest uses. It stays the same as the forest grows
        self.layout = random.randrange(len(LAYOUTS))
        # The (level, spot, flipped) of the extra small trees on neighboring tiles. Which ones have ground to stand on is worked
        # out when the forest is added to the map
        self.outer_trees = ()
        self.look = None

    @property
    def level(self):
        return self._level

    @level.setter
    def level(self, level):
        self._level = max(1, min(MAX_LEVEL, int(level)))

    def description(self):
        name = cfg.biome_name[self.biome]
        # Some biomes, such as Rainforest, already say that they are forests
        if not name.endswith("forest"): name += " forest"
        return f"{name}, level {self._level}"

    def details(self, map):
        level = self._level - 1
        return super().details(map) + [
            Detail.count("Level", self._level, MAX_LEVEL),
            Detail.count("Growing", self.age, AGE_TO_GROW[self.biome] * GROW_LVL_MOD[level]),
            Detail.count("Spreading", self.spread_age, AGE_TO_SPREAD[self.biome] * SPREAD_LVL_MOD[level]),
            Detail.count("Lifetime", self.lifetime, LIFETIME[self.biome] * LIFETIME_LVL_MOD[level])]

    @staticmethod
    def is_valid_biome(biome):
        return 0 <= biome < FOREST_BIOMES

    @staticmethod
    def is_valid_height(tile):
        return cfg.lowlands <= cfg.get_height(tile) < cfg.mountains

    def is_valid_location(self, map):
        return self.is_valid_biome(map.get_biome(self.position.x, self.position.y))

    def on_add(self, map):
        x, y = int(self.position.x), int(self.position.y)
        map.forest_grid[x, y] = self.biome + 1
        map.forests_nearby[self.crowding_area(map, x, y)] += 1
        if map.forest_room is None: Forest.prepare_map(map)
        self.update_outer_trees(map)
        # Work out the forest's own chances from the water around it
        self.river_distance, self.ocean_distance = float(map.river_distance[x, y]), float(map.ocean_distance[x, y])
        land = map.get_biome(x, y)
        self.river_effect = float(water_effect(self.river_distance, WATER_DISTANCE[land]))
        self.ocean_effect = float(water_effect(self.ocean_distance, WATER_DISTANCE[land]))
        age_mod = scaled(RIVER_AGE_MOD[land], self.river_effect) * scaled(OCEAN_AGE_MOD[land], self.ocean_effect)
        lifetime_mod = (scaled(RIVER_LIFETIME_MOD[land], self.river_effect)
                        * scaled(OCEAN_LIFETIME_MOD[land], self.ocean_effect))
        self.age_chance = AGE_CHANCE * age_mod
        self.lifetime_chance = AGE_CHANCE * LIFETIME_CHANCE * lifetime_mod

    def update_outer_trees(self, map):
        """Work out which extra trees have ground to stand on, and with that, how the forest looks."""
        x, y = int(self.position.x), int(self.position.y)
        # Leave out the extra trees that would stand somewhere trees can't grow, such as in a river
        self.outer_trees = tuple((level, spot, flipped) for level, spot, flipped in OUTER_LAYOUTS[self.layout]
                                 if map.forest_growable[map.ix(x + math.floor(spot[0])), map.iy(y + math.floor(spot[1]))])
        # Forests with the same key look the same at the same level. It is an index, because looking up a number is faster
        look = (self.biome, self.layout, self.outer_trees)
        self.look = Forest.looks.setdefault(look, len(Forest.looks))

    def on_remove(self, map):
        x, y = int(self.position.x), int(self.position.y)
        map.forest_grid[x, y] = 0
        map.forests_nearby[self.crowding_area(map, x, y)] -= 1

    def tick(self, map):
        # The map calls this on a tick_chance share of the ticks, so dividing by it gives each forest its own chances
        if random.random() < self.lifetime_chance / Forest.tick_chance: self.lifetime += 1
        if random.random() < self.age_chance / Forest.tick_chance: self.get_older(map)
        if self.is_too_old(): map.remove_entity(self)

    def is_too_old(self):
        """Whether the forest has reached the end of its lifetime."""
        return self.lifetime >= LIFETIME[self.biome] * LIFETIME_LVL_MOD[self.level - 1]

    @staticmethod
    def sample_lives(biome):
        """Play out the lives of single forests of a biome, without a map, to find out what a settled population of
        them looks like.

        Returns (moments, spreads). moments is a list of (level, age, lifetime, spread_age), one for each time the
        forests got older. A random one of them is what a random forest in a settled population is like, because the
        longer forests spend at a stage of life, the more often it is in the list. spreads is how many times a forest
        tries to spread in its life, on average.
        The effect of water on how fast forests age is left out."""
        moments = []
        lives = spreads = 0

        def count_spread(map):
            nonlocal spreads
            spreads += 1

        while len(moments) < LIFE_SAMPLES:
            forest = Forest((0, 0), biome)
            forest.spread = count_spread
            lives += 1
            # The limit is for forests that never die of old age
            for _ in range(LIFE_SAMPLES):
                moments.append((forest.level, forest.age, forest.lifetime, forest.spread_age))
                if random.random() < LIFETIME_CHANCE: forest.lifetime += 1
                forest.get_older(None)
                if forest.is_too_old(): break
        return moments, spreads / lives

    def get_older(self, map):
        """Count towards spreading and growing a level, and spread or grow when the forest is old enough."""
        # Spreading goes by the level the forest had at the start of the update, so a forest that just grew into a
        # level that can spread starts counting on its next update
        spread_every = AGE_TO_SPREAD[self.biome] * SPREAD_LVL_MOD[self.level - 1]
        if spread_every != inf:
            self.spread_age += 1
            if self.spread_age >= spread_every:
                self.spread_age = 0
                self.spread(map)
        grow_every = AGE_TO_GROW[self.biome] * GROW_LVL_MOD[self.level - 1]
        if grow_every != inf:
            self.age += 1
            if self.age >= grow_every:
                # The new level spreads at its own rate, so it starts counting towards its first spread from 0
                self.age = 0
                self.spread_age = 0
                self.level += 1

    def spread(self, map):
        """Try to plant a new level 1 forest on a random tile up to its biome's SPREAD_DISTANCE away, closer
        tiles more likely.
        The new forest only takes root with the planting_chance of its tile, so spreading into crowded areas often fails.
        Returns the new forest, or None if it couldn't spread."""
        if map.forest_room is None: Forest.prepare_map(map)
        width, height = int(map.dim.x), int(map.dim.y)
        left, top = int(self.position.x), int(self.position.y)
        offsets, weights = spread_offsets(self.biome)

        def is_open(offset):
            """Forests must be able to grow on the tile (the right biome and height), and none can be there yet."""
            x, y = (left + offset[0]) % width, (top + offset[1]) % height
            return map.forest_growable[x, y] and not map.forest_grid[x, y]

        # Pick a tile, closer ones more likely, and pick again if it isn't open. That gives every open tile the same
        # chance as finding them all first and picking one of those, but it is much faster because most tiles are open
        for _ in range(SPREAD_TRIES):
            offset = random.choices(offsets, cum_weights=weights)[0]
            if is_open(offset): break
        else:
            # There are few open tiles or none, so find them all
            open_spots = [(offset, math.hypot(*offset) ** -SPREAD_FALLOFF[self.biome]) for offset in offsets if is_open(offset)]
            if not open_spots: return None
            offset = random.choices(*zip(*open_spots))[0]
        x, y = (left + offset[0]) % width, (top + offset[1]) % height
        if random.random() >= self.planting_chance(map, x, y): return None
        forest = map.add_entity(Forest((x, y), self.biome))
        # add_entity returns an error number instead of the forest if it refuses it
        return None if isinstance(forest, int) else forest

    @staticmethod
    def crowding_area(map, x, y):
        """The tiles in the circle within CROWDED_DISTANCE of a tile, wrapping around the map, for indexing the map's
        grids. A circle treats every direction the same; a square would count farther along its diagonals, which
        over many generations pushes forests into lines."""
        dx, dy = circle_offsets(CROWDED_DISTANCE)
        return (int(x) + dx) % int(map.dim.x), (int(y) + dy) % int(map.dim.y)

    @staticmethod
    def planting_chance(map, x, y):
        """The chance that a new forest takes root on a tile, from 0 to 1. It falls evenly from 1 where none of the
        tiles within CROWDED_DISTANCE that forests can grow on (the right biome and height) have a forest, to 0 where
        the tile's crowded density of them do: the CROWDED_DENSITY of the land's biome, raised near rivers and lowered
        near the ocean.
        The map keeps all of these for every tile, so this is quick."""
        if map.forest_room is None: Forest.prepare_map(map)
        x, y = map.ix(x), map.iy(y)
        share = map.forests_nearby[x, y] / max(map.forest_room[x, y], 1)
        return max(0.0, 1 - share / map.crowded_density[x, y])

    @staticmethod
    def prepare_map(map):
        """Work out which tiles forests can grow on, for every tile how many of those are within CROWDED_DISTANCE of it,
        and which tiles are close to a river or the ocean, wrapping around the map. The terrain doesn't
        change, so this only happens once per map. update_tile keeps it right when rocks are added or removed later."""
        tiles = np.asarray(map.tile)
        biomes = cfg.get_biome(tiles)
        heights = np.where(tiles < cfg.beach + cfg.biome_slice, tiles, (tiles - cfg.beach) % cfg.biome_slice + cfg.beach)
        # The same rules as is_valid_biome and is_valid_height, for the whole map at once. Tiles with rocks are taken
        map.forest_growable = ((biomes >= 0) & (biomes < FOREST_BIOMES) & (heights >= cfg.lowlands) & (heights < cfg.mountains)
                               & ~map.rock_grid)
        # Add up the circle around each tile, one offset at a time. Rolling by -offset brings the tile that far away
        # onto each tile
        growable = map.forest_growable.astype(np.int32)
        room = np.zeros_like(growable)
        for dx, dy in zip(*circle_offsets(CROWDED_DISTANCE)):
            room += np.roll(growable, (-dx, -dy), axis=(0, 1))
        map.forest_room = room

        # How far each tile is from the nearest river tile, and from the ocean: anything below the beach. Only distances
        # where the water still has an effect are worked out; anything farther is inf
        rivers = biomes == cfg.river // cfg.biome_slice
        ocean = tiles < cfg.beach
        map.river_distance = np.full(rivers.shape, inf)
        map.ocean_distance = np.full(ocean.shape, inf)
        for dx, dy in zip(*circle_offsets(max(WATER_DISTANCE) + 1)):
            distance = math.hypot(dx, dy)
            map.river_distance = np.where(np.roll(rivers, (-dx, -dy), axis=(0, 1)),
                                          np.minimum(map.river_distance, distance), map.river_distance)
            map.ocean_distance = np.where(np.roll(ocean, (-dx, -dy), axis=(0, 1)),
                                          np.minimum(map.ocean_distance, distance), map.ocean_distance)
        # The limit for each tile's own biome. Tiles where forests can't grow, such as water, get one too, but never use it
        land = np.clip(biomes, 0, FOREST_BIOMES - 1)
        reach = np.array(WATER_DISTANCE)[land]
        map.crowded_density = (np.array(CROWDED_DENSITY)[land]
                               * scaled(np.array(RIVER_DENSITY_MOD)[land], water_effect(map.river_distance, reach))
                               * scaled(np.array(OCEAN_DENSITY_MOD)[land], water_effect(map.ocean_distance, reach)))

    @staticmethod
    def update_tile(map, x, y):
        """Update what prepare_map worked out for a tile after a rock was put on it or taken off it, so that forests can
        grow there again once it is free. Forests next to it also get or lose the extra trees they have on it."""
        # Before prepare_map there is nothing to update
        if map.forest_room is None: return
        growable = Forest.is_valid_biome(map.get_biome(x, y)) and Forest.is_valid_height(map.r((x, y))) and not map.rock_grid[x, y]
        if growable == map.forest_growable[x, y]: return
        map.forest_growable[x, y] = growable
        map.forest_room[Forest.crowding_area(map, x, y)] += 1 if growable else -1
        for dx, dy in itertools.product((-1, 0, 1), repeat=2):
            for entity in map.entities_on_tile(x + dx, y + dy):
                if isinstance(entity, Forest): entity.update_outer_trees(map)

    def trees(self):
        """The (size, spot, flipped) of every tree drawn at the current level. Spots outside of 0 to 1 are on neighboring tiles."""
        outer = [(SMALL, spot, flipped) for level, spot, flipped in self.outer_trees if level <= self.level]
        return LAYOUTS[self.layout][self.level - 1] + outer

    def images(self, graphics, offset=Vector2(0, 0)):
        # This runs for every forest on the screen on every frame, so it uses plain numbers instead of vectors
        scale = graphics.scale
        if scale != Forest.scaled_zoom or Forest.scaled_pixels > MAX_SCALED_PIXELS:
            # The zoom can change every frame, so only the pictures for the latest one are kept
            Forest.scaled_pictures = {}
            Forest.scaled_pixels = 0
            Forest.scaled_zoom = scale
        key = self.look * (MAX_LEVEL + 1) + self._level
        found = Forest.scaled_pictures.get(key)
        if found is None: found = self.scale_picture(key, scale)
        picture, left, top = found
        position, origin = self.position, graphics.origin
        x = (position.x + offset.x - origin.x) * scale
        y = (position.y + offset.y - origin.y) * scale
        return [(y, picture, (x + left, y + top))]

    def scale_picture(self, key, scale):
        """Scale the forest's picture to the zoom and remember it. Returns (picture, left, top), where left and top are
        how many pixels the picture's corner is from the corner of the forest's tile."""
        if key not in Forest.pictures: Forest.pictures[key] = self.create_picture()
        picture, left, top = Forest.pictures[key]
        zoom = scale / PICTURE_TILE
        size = max(1, round(picture.get_width() * zoom)), max(1, round(picture.get_height() * zoom))
        found = transform.scale(picture, size), left * zoom, top * zoom
        Forest.scaled_pictures[key] = found
        Forest.scaled_pixels += size[0] * size[1]
        return found

    def create_picture(self):
        """Draw all of the forest's trees into one picture, from back to front.
        Returns (picture, left, top), where left and top are where its corner is compared to the forest's tile."""
        Forest.load_sprites()
        # Trees are drawn up to a sprite away from their spots, which can be on the neighboring tiles
        margin = math.ceil(PICTURE_TILE) + SPRITE_SIZE
        canvas = Surface((2 * margin + math.ceil(PICTURE_TILE),) * 2, SRCALPHA)
        for tree_size, (x, y), flipped in sorted(self.trees(), key=lambda tree: tree[1][1]):
            # The trunk's base is at the bottom middle of the sprite
            corner = round(x * PICTURE_TILE - SPRITE_SIZE / 2), round(y * PICTURE_TILE - SPRITE_SIZE)
            sprite = Forest.sprites[self.biome][tree_size]
            if flipped: sprite = transform.flip(sprite, True, False)
            canvas.blit(sprite, (corner[0] + margin, corner[1] + margin))
        # Cut off the empty edges, so there is less to draw
        used = canvas.get_bounding_rect()
        return canvas.subsurface(used).copy(), used.left - margin, used.top - margin

    @classmethod
    def load_sprites(cls):
        """Load the tree sheet and cut it up: sprites[biome][tree size]. This happens on first use, because
        convert_alpha needs the window to be open."""
        if cls.sprites is not None: return
        sheet = image.load(SPRITE_PATH).convert_alpha()
        cls.sprites = [[sheet.subsurface((column * SPRITE_SIZE, row * SPRITE_SIZE, SPRITE_SIZE, SPRITE_SIZE))
                        for row in range(sheet.get_height() // SPRITE_SIZE)]
                       for column in range(sheet.get_width() // SPRITE_SIZE)]
