import os
import random

from pygame import Vector2, image, transform

import cfg
from entities.entity import Entity

SMALL, MEDIUM, LARGE = 0, 1, 2

# The trees drawn at each level, from level 1 to level 5
TREES_AT_LEVEL = [
    [SMALL, SMALL],
    [MEDIUM, SMALL, SMALL],
    [MEDIUM, MEDIUM, SMALL, SMALL],
    [LARGE, MEDIUM, MEDIUM, SMALL, SMALL],
    [LARGE, LARGE, MEDIUM, MEDIUM],
]
MAX_LEVEL = len(TREES_AT_LEVEL)
MAX_TREES = max(len(trees) for trees in TREES_AT_LEVEL)

# Each tick, a forest has this chance of getting one tick older. When its age reaches AGE_TO_GROW, the age goes
# back to 0 and the forest grows a level, or, at the top level, spreads a new forest nearby
AGE_CHANCE = 0.1
AGE_TO_GROW = 1
# How far away a forest can spread a new one, in tiles in any direction
SPREAD_DISTANCE = 3
# A forest stops spreading once this share of the tiles around it that can grow trees already have a forest
CROWDED_DISTANCE = 5
CROWDED_DENSITY = 0.1

# The tree sheet has a column for every biome that can grow trees, starting with Generic, and a row for every size.
# Rivers, volcanoes and everything after them have no column
SPRITE_PATH = os.path.join(os.path.dirname(__file__), "..", "assets", "tree.png")
SPRITE_SIZE = 16
FOREST_BIOMES = cfg.river // cfg.biome_slice

# How many tiles wide a tree sprite is drawn. The trees only fill part of their sprite, so 1 lets them fit in a tile
TREE_SPRITE_TILES = 1.5
# Where the base of a tree's trunk can be placed within its tile, as fractions of the tile.
# The top of the tile is left out, so the trees stay mostly inside their own tile
SPOT_X_RANGE = (0.2, 0.8)
SPOT_Y_RANGE = (0.35, 0.95)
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
    """Work out count tree layouts. layouts[layout][level - 1] is the (size, spot) of every tree drawn at that level,
    already sorted from the back of the tile to the front. All the levels of a layout share the same spots,
    so the trees don't jump around when a forest grows.
    The layouts use their own random number generator, so they are the same every game and don't use up the
    random numbers that world generation relies on."""
    rng = random.Random(0)
    layouts = []
    for _ in range(count):
        spots = spread_spots(MAX_TREES, rng=rng)
        layouts.append([sorted(zip(trees, spots), key=lambda tree: tree[1].y) for trees in TREES_AT_LEVEL])
    return layouts


LAYOUTS = create_layouts()


class Forest(Entity):
    """A forest on one tile. It grows through 5 levels, drawing more and bigger trees at each one."""

    # The map only updates a forest on this share of the ticks, so every update makes it one tick older
    tick_chance = AGE_CHANCE

    # The tree sheet, cut into sprites, and those sprites scaled to the size they were last drawn at
    sprites = None
    scaled_sprites = {}
    scaled_size = None

    def __init__(self, position, biome, level=1, age=0, health=100):
        """position: the forest's tile. It is rounded down to whole numbers, because forests only sit on tiles.
        biome: the biome number of the forest's trees, from Generic (0) up to just below River.
        level: how big the forest has grown, from 1 to 5.
        age: how far the forest is towards growing its next level, from 0 to AGE_TO_GROW."""
        super().__init__((int(position[0]), int(position[1])), health)
        if not self.is_valid_biome(biome):
            raise ValueError(f"Forests can't grow in the {cfg.biome_name[biome]} biome")
        self.biome = biome
        self.level = level
        self.age = age

        # Which of the precomputed tree layouts the forest uses. It stays the same as the forest grows
        self.layout = random.randrange(len(LAYOUTS))

    @property
    def level(self):
        return self._level

    @level.setter
    def level(self, level):
        self._level = max(1, min(MAX_LEVEL, int(level)))

    @staticmethod
    def is_valid_biome(biome):
        return 0 <= biome < FOREST_BIOMES

    @staticmethod
    def is_valid_height(tile):
        return cfg.lowlands <= cfg.get_height(tile) < cfg.mountains

    def is_valid_location(self, map):
        return self.is_valid_biome(map.get_biome(self.position.x, self.position.y))

    def overlaps(self, other):
        return isinstance(other, Forest) and other.position == self.position

    def tick(self, map):
        self.age += 1
        if self.age < AGE_TO_GROW: return
        self.age = 0
        if self.level < MAX_LEVEL: self.level += 1
        elif not self.is_crowded(map): self.spread(map)

    def spread(self, map):
        """Plant a new level 1 forest on a random tile up to SPREAD_DISTANCE away. Every tile in reach is tried in a
        random order, so the forest only fails to spread if there is nowhere left to put one.
        Returns the new forest, or None if it couldn't spread."""
        reach = range(-SPREAD_DISTANCE, SPREAD_DISTANCE + 1)
        spots = [(dx, dy) for dx in reach for dy in reach if dx or dy]
        random.shuffle(spots)
        for dx, dy in spots:
            x, y = self.position.x + dx, self.position.y + dy
            biome = map.get_biome(x, y)
            if not self.is_valid_biome(biome): continue
            if not self.is_valid_height(map.get_height(x, y)): continue
            # add_entity returns an error number instead of the forest if the tile is taken
            forest = map.add_entity(Forest((x, y), self.biome))
            if not isinstance(forest, int): return forest
        return None

    def is_crowded(self, map):
        """Whether at least CROWDED_DENSITY of the tiles within CROWDED_DISTANCE that can grow trees have a forest."""
        x, y = int(self.position.x), int(self.position.y)
        reach = range(-CROWDED_DISTANCE, CROWDED_DISTANCE + 1)
        room = sum(self.is_valid_biome(map.get_biome(x + dx, y + dy)) for dx in reach for dy in reach)
        area = (x - CROWDED_DISTANCE, y - CROWDED_DISTANCE, x + CROWDED_DISTANCE, y + CROWDED_DISTANCE)
        # The chunks reach past the area, so only count the forests inside it
        forests = sum(1 for entity, offset in map.entities_in_area(*area) if isinstance(entity, Forest)
                      and area[0] <= entity.position.x + offset.x <= area[2]
                      and area[1] <= entity.position.y + offset.y <= area[3])
        return forests >= CROWDED_DENSITY * room

    def trees(self):
        """The (size, spot) of every tree drawn at the current level, from the back of the tile to the front."""
        return LAYOUTS[self.layout][self.level - 1]

    def display(self, graphics, offset=Vector2(0, 0)):
        corner = self.screen_position(graphics, offset)
        size = max(1, round(graphics.scale * TREE_SPRITE_TILES))
        for tree_size, spot in self.trees():
            sprite = Forest.get_sprite(self.biome, tree_size, size)
            # The trunk's base is at the bottom middle of the sprite
            base = corner + spot * graphics.scale
            graphics.screen.blit(sprite, (base.x - size / 2, base.y - size))

    @classmethod
    def get_sprite(cls, biome, tree_size, size):
        """The sprite for a biome's tree of the given size (SMALL, MEDIUM or LARGE), scaled to size pixels."""
        if cls.sprites is None:
            # Loaded on first use, because convert_alpha needs the window to be open
            sheet = image.load(SPRITE_PATH).convert_alpha()
            cls.sprites = [[sheet.subsurface((column * SPRITE_SIZE, row * SPRITE_SIZE, SPRITE_SIZE, SPRITE_SIZE))
                            for row in range(sheet.get_height() // SPRITE_SIZE)]
                           for column in range(sheet.get_width() // SPRITE_SIZE)]
        # The zoom can change every frame, so only the sprites for the latest size are kept
        if size != cls.scaled_size:
            cls.scaled_sprites = {}
            cls.scaled_size = size
        key = (biome, tree_size)
        if key not in cls.scaled_sprites:
            cls.scaled_sprites[key] = transform.scale(cls.sprites[biome][tree_size], (size, size))
        return cls.scaled_sprites[key]
