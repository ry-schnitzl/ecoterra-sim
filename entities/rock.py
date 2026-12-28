"""Rocks that lie in clusters on the land, and some kinds in the shallowest water. Unlike forests and ocean life, they never grow, spread or die."""
import math
import os
import random
from dataclasses import dataclass

import numpy as np

from pygame import SRCALPHA, Surface, Vector2, image, transform

import cfg
from entities.entity import Detail, Entity
from entities.forest import INNER_X_RANGE, INNER_Y_RANGE, MAX_SCALED_PIXELS, OUTER_X_RANGE, OUTER_Y_RANGE, Forest, circle_offsets

SMALL, MEDIUM, LARGE = 0, 1, 2

# The rocks drawn at each level, from level 1 to level 5
ROCKS_AT_LEVEL = [
    [SMALL],
    [SMALL, SMALL, SMALL],
    [MEDIUM, SMALL, SMALL],
    [MEDIUM, MEDIUM, SMALL, SMALL],
    [LARGE, MEDIUM, SMALL, SMALL],
]
MAX_LEVEL = len(ROCKS_AT_LEVEL)
# The fewest and most extra small rocks that lie on the neighboring tiles at each level, like the extra trees of forests.
# They are only drawn, and don't take up the neighboring tile: they are hidden while something else is on it
OUTER_ROCKS_AT_LEVEL = [(0, 0), (0, 0), (1, 2), (2, 3), (3, 4)]
assert len(OUTER_ROCKS_AT_LEVEL) == MAX_LEVEL, "Every level needs a number of extra rocks"


@dataclass(frozen=True)
class RockKind:
    name: str
    # The biomes where it is natural, and how common it is there compared to the other kinds that are natural there.
    # "Tides" is the shallowest ocean, from cfg.tides up to the beach. Only the kinds that have it can be in the water
    biomes: dict


# In the order of the columns in the rock sheet
KINDS = [
    RockKind("Blue gray", {"Generic": 1, "Montane": 2, "Mediterranean": 1, "Steppe": 2, "Taiga": 2, "Deciduous": 2, "River": 2}),
    RockKind("Mossy", {"Montane": 1, "Taiga": 2, "Tropics": 3, "Rainforest": 5, "Deciduous": 3, "River": 2}),
    RockKind("Sandstone", {"Desert": 3, "Scrubland": 2, "Mediterranean": 2, "Savannah": 3, "Thornforest": 1,
                           "Tides": 1}),
    RockKind("Sharp", {"Montane": 2, "Steppe": 1, "Tundra": 2, "Taiga": 1}),
    RockKind("Granite", {"Generic": 1, "Scrubland": 1, "Montane": 2, "Mediterranean": 2, "Steppe": 2, "Tundra": 1,
                         "Savannah": 1, "Thornforest": 2, "Tropics": 1, "Rainforest": 1, "Deciduous": 1}),
    RockKind("Basalt", {"Volcano": 1}),
    RockKind("Red rock", {"Desert": 3, "Scrubland": 2, "Savannah": 2, "Thornforest": 1}),
    RockKind("Snowy", {"Montane": 1, "Tundra": 4, "Taiga": 1}),
]
KIND_INDEX = {kind.name: index for index, kind in enumerate(KINDS)}

# How many clusters start on every 1000 tiles of each biome. Lava flows are small, so volcanoes need many more to have any
CLUSTERS_PER_1000 = {"Generic": 3, "Desert": 6, "Scrubland": 5, "Montane": 7, "Mediterranean": 4, "Steppe": 4, "Tundra": 6,
                     "Savannah": 4, "Thornforest": 3, "Taiga": 4, "Tropics": 3, "Rainforest": 3, "Deciduous": 3,
                     "River": 4, "Volcano": 45, "Tides": 4}
# Mountains have this many times as many clusters as the lower parts of their biome
MOUNTAIN_CLUSTER_MOD = 3
# The chance that a cluster is of a kind that isn't natural in its biome. These clusters are also smaller
STRAY_CHANCE = 0.03
# The fewest and most tiles with rocks in a cluster, and in one that isn't natural
CLUSTER_SIZE = (2, 8)
STRAY_CLUSTER_SIZE = (1, 4)
# The farthest a rock can be from the middle of its cluster, in tiles, and the range of how spread out clusters are
CLUSTER_RADIUS = 8
CLUSTER_SPREAD = (3.2, 5.8)
# The range of the level in the middle of a cluster. Levels get lower towards its edge, and vary by LEVEL_VARIATION
CLUSTER_LEVEL = (2.5, 5.5)
LEVEL_VARIATION = 2.5

# The places rocks can be: every biome except Ocean, with their usual numbers, and then the tides
PLACES = cfg.biome_name[:-1] + ["Tides"]
TIDES = len(PLACES) - 1
assert all(place in PLACES for kind in KINDS for place in kind.biomes), "Rocks need places they can be"
assert set(CLUSTERS_PER_1000) == set(PLACES), "Every place needs a number of clusters"

# WEIGHTS[kind][place] is how common a kind is in a place, or 0 where it isn't natural
WEIGHTS = np.array([[kind.biomes.get(place, 0) for place in PLACES] for kind in KINDS])
# ALLOWED[kind][place] is whether a kind can be there at all: anywhere on land, but only in the tides if it is natural there
ALLOWED = WEIGHTS > 0
ALLOWED[:, :TIDES] = True

# The rock sheet has a column for every kind in KINDS, and a row for every size
SPRITE_PATH = os.path.join(os.path.dirname(__file__), "..", "assets", "rock.png")
SPRITE_SIZE = 16
# How many tiles wide a rock sprite is drawn, and how many pixels wide that makes a tile in the pictures
ROCK_SPRITE_TILES = 0.8
PICTURE_TILE = SPRITE_SIZE / ROCK_SPRITE_TILES
# About how wide and tall each size of rock is, in tiles
ROCK_WIDTH = [pixels / PICTURE_TILE for pixels in (5, 9, 13)]
ROCK_HEIGHT = [pixels / PICTURE_TILE for pixels in (4, 7, 10)]
# How far rocks can hang over the sides and the back of their tile, in tiles. Their base always stays inside it
OVERHANG = 0.2
# How many random spots are tried for each rock, keeping the one farthest from the others. 1 is fully random. It is as low
# as for sea grass and kelp, so that the rocks look scattered instead of evenly spaced
SPOT_CANDIDATES = 2
# How many arrangements of rocks are worked out for each level when the game starts
LAYOUT_COUNT = 64


def create_layouts(count=LAYOUT_COUNT):
    """Work out count arrangements of rocks. layouts[layout][level - 1] is (rocks, outer_rocks) for that level: lists of the
    (size, spot) of the rocks on the tile and of the extra ones around it. spot is where the bottom middle of the rock is,
    compared to the tile. Rocks never change level, so every level has its own spots.
    Unlike trees, rocks are never mirrored, because their light would then come from the wrong side.
    The layouts have their own random number generator, so they are the same every game."""
    rng = random.Random(5)

    def inner_spot(size):
        side, top = ROCK_WIDTH[size] / 2 - OVERHANG, ROCK_HEIGHT[size] - OVERHANG
        return rng.uniform(max(side, 0.02), min(1 - side, 0.98)), rng.uniform(max(top, 0.02), 0.98)

    def outer_spot(size):
        while True:
            x, y = rng.uniform(*OUTER_X_RANGE), rng.uniform(*OUTER_Y_RANGE)
            if not (INNER_X_RANGE[0] < x < INNER_X_RANGE[1] and INNER_Y_RANGE[0] < y < INNER_Y_RANGE[1]): return x, y

    def arrange(sizes, random_spot):
        rocks = []
        for size in sizes:
            def room(spot):
                """How far a spot is from the closest rock, leaving out the width of the rocks."""
                return min((math.dist(spot, other) - (ROCK_WIDTH[size] + ROCK_WIDTH[other_size]) / 2
                            for other_size, other in rocks), default=0)
            rocks.append((size, max((random_spot(size) for _ in range(SPOT_CANDIDATES)), key=room)))
        return rocks

    return [[(arrange(sizes, inner_spot), arrange([SMALL] * rng.randint(*outer), outer_spot))
             for sizes, outer in zip(ROCKS_AT_LEVEL, OUTER_ROCKS_AT_LEVEL)] for _ in range(count)]


LAYOUTS = create_layouts()


def find_places(tiles):
    """The number in PLACES of each tile, or -1 for ocean that is too deep for rocks. Works on whole maps and single tiles."""
    return np.where((tiles >= cfg.tides) & (tiles < cfg.beach), TIDES, cfg.get_biome(tiles))


class Rock(Entity):
    """The rocks on one tile. Their level, from 1 to 5, is how many and how big they are, and it never changes by itself.
    Nothing else that stays in place can be on the same tile. When the rocks are removed with map.remove_entity, forests and ocean life can
    spread to the tile again."""

    # Rocks never change, so the map never has to update them
    tick_chance = 0.0

    # The rock sheet, cut into sprites, and the pictures of whole tiles, made the first time they are seen.
    # scaled_pictures has the same pictures at the zoom they were last drawn at
    sprites = None
    pictures = {}
    scaled_pictures = {}
    scaled_zoom = None
    scaled_pixels = 0

    def __init__(self, position, kind, level=1, health=100):
        """position: the tile the rocks are on. It is rounded down to whole numbers.
        kind: which kind they are, as a name such as "Basalt" or an index in KINDS.
        level: how many and how big they are, from 1 to 5."""
        super().__init__((int(position[0]), int(position[1])), health)
        self.index = KIND_INDEX[kind] if isinstance(kind, str) else kind
        self.kind = KINDS[self.index]
        self.level = level
        self.layout = random.randrange(LAYOUT_COUNT)
        # Which tile each extra rock around it is on, or None where it can't be, and the map's record of taken tiles. These
        # are filled in when it is added to the map
        self.outer_tiles = ()
        self.occupied = None

    @property
    def level(self):
        return self._level

    @level.setter
    def level(self, level):
        self._level = max(1, min(MAX_LEVEL, int(level)))

    def description(self):
        name = self.kind.name
        if not name.endswith("rock"): name += " rock"
        return f"{name}, level {self._level}"

    def details(self, map):
        return super().details(map) + [Detail.count("Level", self._level, MAX_LEVEL)]

    def is_valid_location(self, map):
        """Rocks can be anywhere on land, even where their kind isn't natural. Some kinds can also be in the tides."""
        return self.can_be_on(map, self.position)

    def can_be_on(self, map, tile):
        place = int(find_places(map.r(tile)))
        return place >= 0 and bool(ALLOWED[self.index, place])

    def on_add(self, map):
        left, top = int(self.position.x), int(self.position.y)
        map.rock_grid[left, top] = True
        Forest.update_tile(map, left, top)
        if map.ocean_habitat is not None: map.ocean_habitat.cover_tile(left, top)
        self.occupied = map.occupied
        # Leave out the extra rocks that would be in water where this kind can't be
        tiles = [(map.ix(left + math.floor(x)), map.iy(top + math.floor(y))) for _, (x, y) in self.layout_rocks()[1]]
        self.outer_tiles = tuple(tile if self.can_be_on(map, tile) else None for tile in tiles)

    def on_remove(self, map):
        x, y = int(self.position.x), int(self.position.y)
        map.rock_grid[x, y] = False
        Forest.update_tile(map, x, y)
        if map.ocean_habitat is not None: map.ocean_habitat.uncover_tile(x, y)

    @staticmethod
    def populate(map):
        """Scatter clusters of rocks over a new world. Each cluster is a single kind, nearly always one that is natural in
        the place of its middle tile."""
        tiles = np.asarray(map.tile)
        places = find_places(tiles)
        possible = places >= 0
        heights = np.where(tiles < cfg.beach + cfg.biome_slice, tiles, (tiles - cfg.beach) % cfg.biome_slice + cfg.beach)
        chances = np.array([CLUSTERS_PER_1000[place] / 1000 for place in PLACES])[places] * possible
        chances = np.where(heights >= cfg.mountains, chances * MOUNTAIN_CLUSTER_MOD, chances)
        for x, y in np.argwhere(possible).tolist():
            if random.random() < chances[x, y]: Rock.place_cluster(map, x, y, places)

    @staticmethod
    def place_cluster(map, x, y, places):
        """Add a cluster of one kind of rock around a tile. places is the number in PLACES of every tile on the map.
        Natural clusters stop at the edge of the places where their kind is natural, so they follow the shape of thin ones
        such as lava flows. The others can be anywhere on land, but never start in the tides."""
        weights = WEIGHTS[:, places[x, y]]
        stray = places[x, y] != TIDES and random.random() < STRAY_CHANCE
        if stray: weights = weights == 0
        kind = random.choices(range(len(KINDS)), weights.tolist())[0]
        allowed = ALLOWED[kind] if stray else WEIGHTS[kind] > 0

        # Every tile in reach that the rocks can be on, with how close it is to the middle, from 1 down towards 0
        spread = random.uniform(*CLUSTER_SPREAD)
        spots = []
        for dx, dy in zip(*(offsets.tolist() for offsets in circle_offsets(CLUSTER_RADIUS))):
            spot = map.ix(x + dx), map.iy(y + dy)
            if places[spot] >= 0 and allowed[places[spot]]:
                spots.append((spot, math.exp(-(dx ** 2 + dy ** 2) / (2 * spread ** 2))))

        # Pick tiles without repeats, closer ones more likely: the highest of random() ** (1 / weight) are such a pick
        spots.sort(key=lambda spot: math.log(1 - random.random()) / spot[1], reverse=True)
        middle_level = random.uniform(*CLUSTER_LEVEL)
        for spot, closeness in spots[:random.randint(*(STRAY_CLUSTER_SIZE if stray else CLUSTER_SIZE))]:
            level = round(random.gauss(middle_level * math.sqrt(closeness), LEVEL_VARIATION))
            # Tiles that another cluster already has rocks on are refused, and stay as they are
            map.add_entity(Rock(spot, kind, level))

    def layout_rocks(self):
        """The (size, spot) of the rocks on its tile, and of the extra ones around it, as two lists."""
        return LAYOUTS[self.layout][self._level - 1]

    def images(self, graphics, offset=Vector2(0, 0)):
        scale = graphics.scale
        if scale != Rock.scaled_zoom or Rock.scaled_pixels > MAX_SCALED_PIXELS:
            # The zoom can change every frame, so only the pictures for the latest one are kept
            Rock.scaled_pictures = {}
            Rock.scaled_pixels = 0
            Rock.scaled_zoom = scale
        # Extra rocks are hidden while their tile is taken, which can change as forests and river life spread and die
        outer = tuple(tile is not None and not self.occupied[tile] for tile in self.outer_tiles)
        key = self.index, self.layout, self._level, outer
        found = Rock.scaled_pictures.get(key)
        if found is None: found = self.scale_picture(key, outer, scale)
        picture, left, top = found
        x, y = self.screen_position(graphics, offset)
        return [(y, picture, (x + left, y + top))]

    def scale_picture(self, key, outer, scale):
        """Scale the rocks' picture to the zoom and remember it. Returns (picture, left, top), where left and top are how
        many pixels the picture's corner is from the corner of the tile."""
        if key not in Rock.pictures: Rock.pictures[key] = self.create_picture(outer)
        picture, left, top = Rock.pictures[key]
        zoom = scale / PICTURE_TILE
        size = max(1, round(picture.get_width() * zoom)), max(1, round(picture.get_height() * zoom))
        found = transform.scale(picture, size), left * zoom, top * zoom
        Rock.scaled_pictures[key] = found
        Rock.scaled_pixels += size[0] * size[1]
        return found

    def create_picture(self, outer):
        """Draw all of the rocks into one picture, from back to front. outer is whether each extra rock is shown.
        Returns (picture, left, top), where left and top are where its corner is compared to the tile."""
        Rock.load_sprites()
        # Rocks are drawn up to a sprite away from their spots, which can be on the neighboring tiles
        margin = math.ceil(PICTURE_TILE) + SPRITE_SIZE
        canvas = Surface((2 * margin + math.ceil(PICTURE_TILE),) * 2, SRCALPHA)
        rocks, outer_rocks = self.layout_rocks()
        rocks = rocks + [rock for rock, shown in zip(outer_rocks, outer) if shown]
        for size, (x, y) in sorted(rocks, key=lambda rock: rock[1][1]):
            # The spot is the bottom middle of the sprite
            corner = round(x * PICTURE_TILE - SPRITE_SIZE / 2), round(y * PICTURE_TILE - SPRITE_SIZE)
            canvas.blit(Rock.sprites[self.index][size], (corner[0] + margin, corner[1] + margin))
        # Cut off the empty edges, so there is less to draw
        used = canvas.get_bounding_rect()
        return canvas.subsurface(used).copy(), used.left - margin, used.top - margin

    @classmethod
    def load_sprites(cls):
        """Load the rock sheet and cut it up: sprites[kind][size]. This happens on first use, because convert_alpha needs
        the window to be open."""
        if cls.sprites is not None: return
        sheet = image.load(SPRITE_PATH).convert_alpha()
        cls.sprites = [[sheet.subsurface((column * SPRITE_SIZE, row * SPRITE_SIZE, SPRITE_SIZE, SPRITE_SIZE))
                        for row in range(LARGE + 1)] for column in range(len(KINDS))]
