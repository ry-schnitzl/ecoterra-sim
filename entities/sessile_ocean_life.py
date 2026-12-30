"""Plants and animals that live attached to the sea floor: coral, shellfish, sponges, kelp, sea grass and others.

They work like forests: each one sits on a tile, grows, spreads, dies of old age and avoids crowds of its own species.
Unlike forests, every species has its own settings in SPECIES, only lives at some depths and in some patches of the
ocean, and can grow better or worse next to other species (RELATIONS). Some of them can live in rivers too."""
import bisect
import functools
import itertools
import math
import os
import random
from dataclasses import dataclass

import numpy as np

from pygame import SRCALPHA, Surface, Vector2, image, time, transform

import cfg
from entities.entity import Detail, Entity
from entities.forest import circle_offsets, scaled

SMALL, LARGE = 0, 1
inf = math.inf

# The sprites drawn at each level, from level 1 to level 3. FEW is the default, and MANY is for plants that grow thickly
FEW = ((SMALL,SMALL), (LARGE, SMALL,SMALL), (LARGE, LARGE,SMALL))
MANY = ((SMALL,) * 4, (LARGE,) * 2 + (SMALL,) * 3, (LARGE,) * 3 + (SMALL,) * 4)
MAX_LEVEL = len(FEW)

# The sprite sheets. STILL has a column for each kind of life, and a small row above a large row for each variety.
# ANIMATED has a small row above a large row for each species, with the frames of its animation from left to right
SPRITE_SIZE = 16
ASSETS = os.path.join(os.path.dirname(__file__), "..", "assets")
STILL, ANIMATED = "sessile_ocean_life.png", "sessile_ocean_animated.png"


@dataclass(frozen=True)
class Species:
    """The settings of one species. Every species in SPECIES can change any of them; the rest keep these defaults."""
    name: str
    # Where its sprites are: the sheet, the column (always 0 for ANIMATED), the row of the small sprite, and how many
    # frames its animation has. The large sprite is in the row below
    sheet: str
    column: int
    row: int
    frames: int = 1
    # Whether its sprites are turned to random angles, for things that lie on the sea floor instead of standing up
    rotates: bool = False
    # How big its sprites are drawn, compared to SPRITE_TILES
    sprite_scale: float = 1.0
    # It is only drawn when each tile is at least this many pixels wide, for things too small to make out from farther away.
    # Nothing is drawn below GraphicData.entity_min_scale, so lower numbers than that change nothing
    min_scale: float = 0
    # The sprites drawn at each level, and how far apart they are kept, as a share of their width. This also counts between
    # neighboring tiles. With None, they can grow in front of each other
    sprites_at_level: tuple = FEW
    sprite_gap: float = 0.5

    # The lowest and highest ocean tiles it lives on. The ocean goes from cfg.basal (0) up to just below cfg.beach (32).
    # Outside of them, new ones are less and less likely to take root, down to never at depth_fade tiles past them
    depth: tuple = (cfg.basal, cfg.beach - 1)
    depth_fade: int = 2
    # The share of its depths that has patches it can live in, and roughly how many tiles wide those patches are
    coverage: float = 0.06
    patch_size: float = 16
    # How well it can live in the lowest rivers, from 0 (never) to 1. It gets worse the higher the river is, see
    # RIVER_MOUNTAIN_QUALITY. river_coverage is the share of river tiles that has patches it can live in
    river_quality: float = 0.0
    river_coverage: float = 0.3

    # The chance each tick of getting older, and the share of those times that it counts up its lifetime
    age_chance: float = 0.001
    lifetime_chance: float = 0.4
    # The base age to grow a level, base age between spreads and base lifetime, and what each level multiplies them by,
    # from level 1 to 3. inf means that it never happens at that level
    age_to_grow: float = 100
    age_to_spread: float = 100
    lifetime: float = 100
    grow_lvl_mod: tuple = (0.5, 0.5, inf)
    spread_lvl_mod: tuple = (inf, inf, 0.2)
    lifetime_lvl_mod: tuple = (inf, 1, 1)

    # How far away it can spread in tiles, and how much more likely closer tiles are: 1 / distance ** spread_falloff
    spread_distance: int = 7
    spread_falloff: float = 2.0
    # How many young it tries to have each time it spreads
    young: int = 1
    # Whether how far away it spreads is up to a gene that its young inherit, instead of spread_distance. See inherit_gene
    has_spread_gene: bool = False
    # The chance that it spreads to a random patch anywhere on the map instead, like larvae and seeds that drift away.
    # This is how it comes back to patches where it died out
    drift_chance: float = 0.02
    # New ones are less likely to take root the more of their own species is within crowded_distance, down to never when
    # crowded_density of the tiles there that it can live on are taken
    crowded_distance: int = 4
    crowded_density: float = 0.3

    # What being right next to a river mouth or the shore multiplies its age_chance, its chance to count up its
    # lifetime, and its crowded_density by. This fades to nothing at EDGE_DISTANCE + 1 tiles away
    river_age_mod: float = 1.0
    river_lifetime_mod: float = 1.0
    river_density_mod: float = 1.0
    shore_age_mod: float = 1.0
    shore_lifetime_mod: float = 1.0
    shore_density_mod: float = 1.0

    @property
    def picture_tile(self):
        """How many pixels wide a tile is in its pictures, before they are scaled to the zoom. This keeps its sprites at
        the size they have in their sheet."""
        return SPRITE_SIZE / (SPRITE_TILES * self.sprite_scale)


# The gene for how far away a species with has_spread_gene spreads, in tiles. Most have one in CLOSE_GENE, and their young take root
# up to that far away. With a chance of FAR_CHANCE, the gene of a young one changes to one in FAR_GENE. It then takes root at least
# FAR_DISTANCE and at most that many tiles away, and so do its own young, until the gene changes back, with a chance of
# CLOSE_AGAIN_CHANCE for each of them. The diagnostic window doesn't show it
CLOSE_GENE = (2, 4)
FAR_GENE = (7, 14)
FAR_DISTANCE = 5
FAR_CHANCE = 0.1
CLOSE_AGAIN_CHANCE = 0.5

EDGE_DISTANCE = 3
# What a species' river_quality is multiplied by in rivers. It falls evenly from 1 at the height of the beach to
# RIVER_MOUNTAIN_QUALITY just below cfg.mountains. Any higher it is RIVER_PEAK_QUALITY, so life is rare there: most of
# them die before one of their young takes root
RIVER_MOUNTAIN_QUALITY = 0.2
RIVER_PEAK_QUALITY = 0.08

# Shellfish are half as big as the rest, so they only appear when tiles are at least this many pixels wide, which is much
# closer than GraphicData.entity_min_scale. Algae appear at the same zoom
SHELL_MIN_SCALE = 30
# Shellfish live, grow and spread 3 times as fast as the rest, because dolphins and stingrays eat them. This alone
# doesn't change how many there are where nothing eats them
SHELL_AGE_CHANCE = 0.003
# Sponges are twice as fast, because fish eat them now and then
SPONGE_AGE_CHANCE = 0.002

SPECIES = [
    # High ocean tiles: shellfish and sea grass
    Species("white_clam", STILL, 2, 0, rotates=True, sprite_scale=0.5, min_scale=SHELL_MIN_SCALE, age_chance=SHELL_AGE_CHANCE, young=2, has_spread_gene=True, depth=(27, 31), river_quality=0.9, lifetime=125, crowded_density=0.25),
    Species("brown_oyster", STILL, 2, 2, rotates=True, sprite_scale=0.5, min_scale=SHELL_MIN_SCALE, age_chance=SHELL_AGE_CHANCE, young=2, has_spread_gene=True, depth=(26, 31), river_quality=0.9, lifetime=150),
    Species("black_mussel", STILL, 2, 4, rotates=True, sprite_scale=0.5, min_scale=SHELL_MIN_SCALE, age_chance=SHELL_AGE_CHANCE, young=2, has_spread_gene=True, depth=(23, 31), river_quality=0.9, lifetime=125, crowded_density=0.35),
    Species("light_sea_grass", ANIMATED, 0, 14, 32, sprites_at_level=MANY, sprite_gap=None, depth=(25, 30), river_quality=0.9, age_to_grow=70, lifetime=85, crowded_density=0.4),
    Species("green_sea_grass", ANIMATED, 0, 10, 32, sprites_at_level=MANY, sprite_gap=None, depth=(24, 29), river_quality=0.9, age_to_grow=80, lifetime=90, crowded_density=0.4),
    Species("dark_sea_grass", ANIMATED, 0, 12, 32, sprites_at_level=MANY, sprite_gap=None, depth=(22, 27), river_quality=0.9, age_to_grow=80, lifetime=90, crowded_density=0.4),
    # Medium ocean tiles: garden eels, coral, anemones and sponges
    Species("garden_eel", ANIMATED, 0, 0, 100, depth=(21, 27), coverage=0.04, patch_size=12, crowded_density=0.35),
    Species("red_coral", STILL, 1, 0, depth=(18, 26), lifetime=140, age_to_grow=130),
    Species("brain_coral", STILL, 1, 2, depth=(18, 25), lifetime=160, age_to_grow=150, crowded_density=0.25),
    Species("table_coral", STILL, 1, 4, depth=(17, 24), lifetime=150, age_to_grow=140, crowded_density=0.25),
    Species("sea_anemone", ANIMATED, 0, 2, 32, depth=(17, 25), coverage=0.05, crowded_density=0.25),
    Species("orange_sponge", STILL, 0, 0, age_chance=SPONGE_AGE_CHANCE, young=2, has_spread_gene=True, depth=(15, 22), coverage=0.05, lifetime=120),
    Species("pink_sponge", STILL, 0, 4, age_chance=SPONGE_AGE_CHANCE, young=2, has_spread_gene=True, depth=(14, 21), coverage=0.05, lifetime=120),
    Species("yellow_sponge", STILL, 0, 2, age_chance=SPONGE_AGE_CHANCE, young=2, has_spread_gene=True, depth=(12, 19), coverage=0.05, lifetime=120),
    # Low ocean tiles: kelp
    Species("gold_kelp", ANIMATED, 0, 4, 32, sprites_at_level=MANY, sprite_gap=None, depth=(9, 17), coverage=0.1, patch_size=20, age_to_grow=60, lifetime=80, crowded_density=0.45),
    Species("green_kelp", ANIMATED, 0, 8, 32, sprites_at_level=MANY, sprite_gap=None, depth=(8, 16), coverage=0.1, patch_size=20, age_to_grow=60, lifetime=80, crowded_density=0.45),
    Species("brown_kelp", ANIMATED, 0, 6, 32, sprites_at_level=MANY, sprite_gap=None, depth=(5, 14), coverage=0.1, patch_size=20, age_to_grow=60, lifetime=80, crowded_density=0.45),
]

# Pairs of species that affect each other. Next to the other species, a new one's chance to take root is multiplied by
# this: above 1 they grow better together, and below 1 they keep each other away. Pairs above 1 also share the same
# patches of ocean, so that they get to meet
RELATIONS = {
    ("red_coral", "black_mussel"): 3.0,
    ("sea_anemone", "table_coral"): 2.5,
    ("garden_eel", "dark_sea_grass"): 2.5,
    ("yellow_sponge", "gold_kelp"): 2.5,
    ("red_coral", "brain_coral"): 0.1,
    ("white_clam", "brown_oyster"): 0.1,
    ("light_sea_grass", "green_sea_grass"): 0.15,
    ("orange_sponge", "pink_sponge"): 0.15,
    ("brown_kelp", "green_kelp"): 0.15,
}
# How many of the other species have to be nearby for the full effect. With fewer, it only partly applies
RELATION_NEIGHBORS = 3

SPECIES_INDEX = {species.name: index for index, species in enumerate(SPECIES)}
assert len(SPECIES_INDEX) == len(SPECIES), "Every species needs its own name"
for _species in SPECIES:
    assert all(len(mod) == MAX_LEVEL for mod in (_species.grow_lvl_mod, _species.spread_lvl_mod, _species.lifetime_lvl_mod)), \
        f"{_species.name} needs modifiers for every level"
    assert len(_species.sprites_at_level) == MAX_LEVEL, f"{_species.name} needs sprites for every level"
    assert _species.grow_lvl_mod[-1] == inf, f"{_species.name} can't grow past the top level"
# For each species, the (index, multiplier) of every species that affects it
RELATED = [[] for _ in SPECIES]
for (_one, _other), _multiplier in RELATIONS.items():
    RELATED[SPECIES_INDEX[_one]].append((SPECIES_INDEX[_other], _multiplier))
    RELATED[SPECIES_INDEX[_other]].append((SPECIES_INDEX[_one], _multiplier))

# How many moments of life are worked out for each species when a new world is populated. See Forest.sample_lives
LIFE_SAMPLES = 10000
# How many times a spreading one picks a tile at random before it checks every tile in reach instead
SPREAD_TRIES = 20

# How many tiles wide a sprite is drawn, the same as the trees
SPRITE_TILES = 0.35
# How many arrangements of sprites are worked out for each species. Each one on the map uses one of them, picked at random.
# Animated species have fewer, because every arrangement needs a picture for each frame
STILL_LAYOUTS = 64
ANIMATED_LAYOUTS = 16
# How many times an arrangement is started over to find one where the sprites are far enough apart
LAYOUT_TRIES = 200
# How many random spots are tried for each sprite, keeping the one farthest from the others. 1 is fully random
SPOT_CANDIDATES = 2
# How long each frame of the animations is shown, in milliseconds
FRAME_TIME = 270
# When a tile is drawn fewer than this many pixels wide, only every COARSE_FRAMES-th frame is shown. The sprites are too
# small to see the difference, and there are far fewer pictures to make
COARSE_SCALE = 20
COARSE_FRAMES = 4
MAX_FRAMES = max(species.frames for species in SPECIES)
# The most pixels of pictures and scaled pictures to keep. A full screen needs less than this at any zoom
MAX_PICTURE_PIXELS = 16_000_000
MAX_SCALED_PIXELS = 20_000_000


@functools.lru_cache
def load_sheet(name):
    """A whole sprite sheet, as it is in the file. This works before the window is open."""
    return image.load(os.path.join(ASSETS, name))


@functools.lru_cache(maxsize=None)
def sprite_box(species, size, flipped, angle):
    """The part of a sprite's picture that is used in any frame of its animation, as (left, top, width, height) in pixels.
    Sprites of species that rotate are cut out and turned, so their box starts at (0, 0)."""
    sheet = load_sheet(species.sheet)
    boxes = [sheet.subsurface(((species.column + frame) * SPRITE_SIZE, (species.row + size) * SPRITE_SIZE,
                               SPRITE_SIZE, SPRITE_SIZE)).get_bounding_rect() for frame in range(species.frames)]
    boxes = [box for box in boxes if box.width]
    box = boxes[0].unionall(boxes[1:])
    if species.rotates:
        sprite = sheet.subsurface((species.column * SPRITE_SIZE, (species.row + size) * SPRITE_SIZE, SPRITE_SIZE, SPRITE_SIZE))
        return (0, 0) + turn(transform.flip(sprite, flipped, False), angle).get_size()
    return SPRITE_SIZE - box.right if flipped else box.left, box.top, box.width, box.height


def turn(sprite, angle):
    """Cut out the part of a sprite that isn't empty and turn it."""
    sprite = transform.rotate(sprite.subsurface(sprite.get_bounding_rect()), angle)
    return sprite.subsurface(sprite.get_bounding_rect())


@functools.lru_cache(maxsize=None)
def species_layouts(species):
    """Work out the arrangements of a species. layouts[layout][level - 1] is the (size, spot, delay, flipped, angle) of
    every sprite at that level, from the back of the tile to the front. spot is where the bottom middle of the sprite is in
    the tile, from 0 to 1. delay is how far ahead its animation is, from 0 to 1, so that sprites on the same tile don't move
    in step. flipped ones are mirrored from left to right, and angle is how far species that rotate are turned. All of
    these stay the same as it grows.

    Every sprite fits inside the tile. If the species has a sprite_gap, sprites are also that far apart, and half of it from
    the edges of the tile, so that the ones on the next tile are far enough away too.
    Each species has its own random number generator, so the arrangements are the same every game."""
    rng = random.Random(species.name)
    levels = species.sprites_at_level
    gap = species.sprite_gap or 0
    # The biggest that each sprite gets
    sizes = [max(sprites[place] for sprites in levels if place < len(sprites)) for place in range(max(map(len, levels)))]

    def place_box(width, height, margin):
        """A random spot for the bottom middle of a box. Boxes that are too big for the tile go in the middle."""
        def low_edge(length):
            room = 1 - length - 2 * margin
            return margin + rng.random() * room if room > 0 else (1 - length) / 2
        return low_edge(width) + width / 2, low_edge(height) + height

    def distance(one, other):
        """How far apart two (spot, width, height) boxes are, along the axis where they are farthest. Below 0, they overlap."""
        (x1, y1), w1, h1 = one
        (x2, y2), w2, h2 = other
        return max(abs(x1 - x2) - (w1 + w2) / 2, abs(y1 - h1 / 2 - y2 + h2 / 2) - (h1 + h2) / 2)

    def arrange():
        """One random arrangement, and how much closer than the gap its closest sprites are."""
        looks, boxes, worst = [], [], 0
        for size in sizes:
            flipped, angle = rng.random() < 0.5, rng.randrange(360) if species.rotates else 0
            # Over the whole sprite, because the small one it grows from can be turned to be wider than the big one
            used = [sprite_box(species, each, flipped, angle)[2:] for each in range(size + 1)]
            width, height = (max(lengths) / species.picture_tile for lengths in zip(*used))
            options = [(place_box(width, height, gap * width / 2), width, height) for _ in range(SPOT_CANDIDATES)]
            box = max(options, key=lambda option: min((distance(option, other) for other in boxes), default=0))
            if gap:
                for other in boxes: worst = max(worst, gap * max(width, other[1]) - distance(box, other))
            boxes.append(box)
            looks.append((box[0], rng.random(), flipped, angle))
        return worst, looks

    layouts = []
    for _ in range(STILL_LAYOUTS if species.frames == 1 else ANIMATED_LAYOUTS):
        best = None
        for _ in range(LAYOUT_TRIES):
            arrangement = arrange()
            if best is None or arrangement[0] < best[0]: best = arrangement
            if best[0] <= 1e-9: break
        layouts.append([sorted(((size,) + look for size, look in zip(sprites, best[1])), key=lambda sprite: sprite[1][1])
                        for sprites in levels])
    return layouts


@functools.lru_cache
def spread_offsets(distance, falloff, nearest=1, farthest=inf):
    """The (dx, dy) of every tile within distance in any direction, and the running total of their weights, for random.choices.
    nearest and farthest leave out the ones closer or farther away than that in a straight line."""
    reach = range(-distance, distance + 1)
    offsets = [(dx, dy) for dx in reach for dy in reach if nearest <= math.hypot(dx, dy) <= farthest]
    return offsets, list(itertools.accumulate(math.hypot(dx, dy) ** -falloff for dx, dy in offsets))


def smooth_noise(size, noise):
    """Blur random noise into blobs about size tiles wide, wrapping around the map."""
    fx = np.fft.fftfreq(noise.shape[0])[:, None]
    fy = np.fft.fftfreq(noise.shape[1])[None, :]
    # A Gaussian blur. Blobs come out around 3 times as wide as its standard deviation
    blur = np.exp(-2 * (math.pi * size / 3) ** 2 * (fx ** 2 + fy ** 2))
    return np.fft.ifft2(np.fft.fft2(noise) * blur).real


def distance_to(mask, reach):
    """How far each tile is from the nearest True tile, wrapping around the map. Farther than reach is inf."""
    distance = np.full(mask.shape, inf)
    for dx, dy in zip(*circle_offsets(reach)):
        distance = np.where(np.roll(mask, (-dx, -dy), axis=(0, 1)), np.minimum(distance, math.hypot(dx, dy)), distance)
    return distance


class OceanHabitat:
    """What the map remembers about its ocean life. The arrays with a value per species start with its index.

    grid: the index + 1 of the species on each tile, or 0 where there is none.
    nearby: how many of each species are within its crowded_distance of each tile.
    quality: how well each species can live on each tile, from 0 (never) to 1. It is the chance that a new one takes root
        there if there is nothing nearby.
    room: how many tiles within its crowded_distance each species can live on.
    tiles: for each species, a list of all the (x, y) it can live on.
    river, shore: how strongly a river or the shore affects each tile, from 0 to 1.
    density: the crowded_density of each species on each tile, with the effects of rivers and the shore.
    covered: for each (x, y) with a rock on it, the quality it would have for every species without the rock."""

    def __init__(self, map):
        tiles = np.asarray(map.tile)
        shape = (len(SPECIES),) + tiles.shape
        self.grid = np.zeros(tiles.shape, dtype=np.int8)
        self.nearby = np.zeros(shape, dtype=np.int16)
        self.quality = np.zeros(shape, dtype=np.float32)
        self.room = np.zeros(shape, dtype=np.int16)
        self.density = np.zeros(shape, dtype=np.float32)
        self.tiles = []

        def edge_effect(mask):
            return np.clip(1 - (distance_to(mask, EDGE_DISTANCE + 1) - 1) / EDGE_DISTANCE, 0.0, 1.0)
        rivers = cfg.get_biome(tiles) == cfg.river // cfg.biome_slice
        self.river = edge_effect(rivers)
        self.shore = edge_effect((tiles >= cfg.beach) & ~rivers)
        # How good each river tile is for its height, for the species that can live in rivers
        heights = (tiles - cfg.beach) % cfg.biome_slice + cfg.beach
        climb = (heights - cfg.beach) / (cfg.mountains - cfg.beach)
        river_heights = np.where(heights < cfg.mountains, 1 - (1 - RIVER_MOUNTAIN_QUALITY) * climb, RIVER_PEAK_QUALITY) * rivers

        rng = np.random.default_rng(random.getrandbits(32))
        noises = {}
        for index, species in enumerate(SPECIES):
            low, high = species.depth
            outside = np.maximum(np.maximum(low - tiles, tiles - high), 0)
            depth = np.where(tiles < cfg.beach, np.clip(1 - outside / (species.depth_fade + 1), 0.0, 1.0), 0.0)
            # Species that grow better together use the same noise, so their patches are in the same places
            group = self.patch_group(index)
            if group not in noises: noises[group] = rng.standard_normal(tiles.shape)
            noise = smooth_noise(species.patch_size, noises[group])
            # Rivers get their own share of patches, because they are so small that the ocean's would often miss them
            self.quality[index] = (depth * self.patches(noise, depth > 0, species.coverage)
                                   + species.river_quality * river_heights * self.patches(noise, rivers, species.river_coverage))
            livable = self.quality[index] > 0
            self.tiles.append(np.argwhere(livable).tolist())
            for dx, dy in zip(*circle_offsets(species.crowded_distance)):
                self.room[index] += np.roll(livable, (-dx, -dy), axis=(0, 1))
            self.density[index] = (species.crowded_density * scaled(species.river_density_mod, self.river)
                                   * scaled(species.shore_density_mod, self.shore))

        # Nothing can live on the tiles that rocks take up
        self.covered = {}
        for x, y in np.argwhere(map.rock_grid).tolist(): self.cover_tile(x, y)

    def cover_tile(self, x, y):
        """Make a tile unusable, because there is a rock on it now."""
        self.covered[x, y] = self.quality[:, x, y].copy()
        for index in np.flatnonzero(self.quality[:, x, y] > 0).tolist():
            self.tiles[index].remove([x, y])
            self.room[self.area(index, x, y)] -= 1
        self.quality[:, x, y] = 0

    def uncover_tile(self, x, y):
        """Make a tile as good as it was before there was a rock on it."""
        self.quality[:, x, y] = self.covered.pop((x, y))
        for index in np.flatnonzero(self.quality[:, x, y] > 0).tolist():
            self.tiles[index].append([x, y])
            self.room[self.area(index, x, y)] += 1

    def area(self, index, x, y):
        """The tiles within a species' crowded_distance of a tile, wrapping around the map, for indexing the arrays."""
        dx, dy = circle_offsets(SPECIES[index].crowded_distance)
        width, height = self.grid.shape
        return index, (x + dx) % width, (y + dy) % height

    @staticmethod
    def patches(noise, area, coverage):
        """How good each tile is, from 0 to 1, when a share of an area is covered in patches. They are where the noise is
        highest, and are best in the middle and fade towards their edge."""
        if coverage <= 0 or not area.any(): return np.zeros(noise.shape)
        edge, middle = np.quantile(noise[area], (1 - min(coverage, 1), 1 - min(coverage, 1) / 2))
        return np.clip((noise - edge) / max(middle - edge, 1e-9), 0.0, 1.0)

    @staticmethod
    def patch_group(index):
        """The lowest index of all the species that are linked to this one by relations above 1."""
        group, waiting = {index}, [index]
        while waiting:
            for other, multiplier in RELATED[waiting.pop()]:
                if multiplier > 1 and other not in group:
                    group.add(other)
                    waiting.append(other)
        return min(group)


class SessileOceanLife(Entity):
    """One tile of a species that lives on the sea floor. It grows through 3 levels, with more and bigger sprites.

    Use SessileOceanLife.place to put one on the map, such as place(map, (x, y), "red_coral"). It does the same as
    map.add_entity, but also applies the effects of rivers and the shore."""

    # The sprites of each sheet, and the pictures of whole tiles, made from them the first time they are seen.
    # scaled_pictures has the same pictures at the zoom they were last drawn at
    sheets = {}
    pictures = {}
    picture_pixels = 0
    scaled_pictures = {}
    scaled_zoom = None
    scaled_pixels = 0

    def __init__(self, position, species, level=1, age=0, lifetime=0, spread_age=0, health=100, spread_gene=None):
        """position: its tile. It is rounded down to whole numbers.
        species: which species it is, as a name such as "red_coral" or an index in SPECIES.
        level: how big it has grown, from 1 to 3.
        age, lifetime, spread_age: how far it is towards growing a level, dying of old age and spreading again. They work
            the same as for forests, with the settings of its species.
        spread_gene: how far away it spreads, if its species has that gene, or None for a random close one."""
        super().__init__((int(position[0]), int(position[1])), health)
        self.index = SPECIES_INDEX[species] if isinstance(species, str) else species
        self.species = SPECIES[self.index]
        self.level = level
        self.age = age
        self.lifetime = lifetime
        self.spread_age = spread_age
        self.spread_gene = random.randint(*CLOSE_GENE) if spread_gene is None else spread_gene
        # Its own chances each tick, which on_add changes near rivers and the shore. The map updates it on a tick_chance
        # share of the ticks, so that has to be at least as high as both of them
        self.age_chance = self.tick_chance = self.species.age_chance
        self.lifetime_chance = self.species.age_chance * self.species.lifetime_chance
        self.layout = random.randrange(STILL_LAYOUTS if self.species.frames == 1 else ANIMATED_LAYOUTS)
        # Which frame its animation starts at, so that neighbors don't all move in step
        self.first_frame = random.randrange(self.species.frames)

    def description(self):
        return f"{self.species.name.replace('_', ' ').capitalize()}, level {self._level}"

    def details(self, map):
        species, level = self.species, self._level - 1
        return super().details(map) + [
            Detail.count("Level", self._level, MAX_LEVEL),
            Detail.count("Growing", self.age, species.age_to_grow * species.grow_lvl_mod[level]),
            Detail.count("Spreading", self.spread_age, species.age_to_spread * species.spread_lvl_mod[level]),
            Detail.count("Lifetime", self.lifetime, species.lifetime * species.lifetime_lvl_mod[level])]

    @property
    def level(self):
        return self._level

    @level.setter
    def level(self, level):
        self._level = max(1, min(MAX_LEVEL, int(level)))

    @staticmethod
    def habitat(map):
        """The map's OceanHabitat, which is worked out the first time it is needed after the terrain is generated."""
        if map.ocean_habitat is None: map.ocean_habitat = OceanHabitat(map)
        return map.ocean_habitat

    def is_valid_location(self, map):
        return self.habitat(map).quality[self.index, int(self.position.x), int(self.position.y)] > 0

    def crowding_area(self, map):
        """The tiles within crowded_distance, wrapping around the map, for indexing the habitat's arrays."""
        return self.habitat(map).area(self.index, int(self.position.x), int(self.position.y))

    def on_add(self, map):
        habitat = self.habitat(map)
        x, y = int(self.position.x), int(self.position.y)
        habitat.grid[x, y] = self.index + 1
        habitat.nearby[self.crowding_area(map)] += 1

    def on_remove(self, map):
        habitat = self.habitat(map)
        habitat.grid[int(self.position.x), int(self.position.y)] = 0
        habitat.nearby[self.crowding_area(map)] -= 1

    def set_chances(self, map):
        """Work out its chances to get older from the rivers and shore around it. The map groups entities by their
        tick_chance, so this has to happen before it is added."""
        species, habitat = self.species, self.habitat(map)
        x, y = map.ix(self.position.x), map.iy(self.position.y)
        river, shore = float(habitat.river[x, y]), float(habitat.shore[x, y])
        base = species.age_chance
        self.age_chance = base * scaled(species.river_age_mod, river) * scaled(species.shore_age_mod, shore)
        self.lifetime_chance = (base * species.lifetime_chance * scaled(species.river_lifetime_mod, river)
                                * scaled(species.shore_lifetime_mod, shore))

    def tick(self, map):
        # The map calls this on a tick_chance share of the ticks, so dividing by it gives each its own chances
        if random.random() < self.lifetime_chance / self.tick_chance: self.lifetime += 1
        if random.random() < self.age_chance / self.tick_chance: self.get_older(map)
        if self.is_too_old(): map.remove_entity(self)

    def is_too_old(self):
        return self.lifetime >= self.species.lifetime * self.species.lifetime_lvl_mod[self._level - 1]

    def get_older(self, map):
        """Count towards spreading and growing a level, and spread or grow when it is old enough."""
        species, level = self.species, self._level - 1
        spread_every = species.age_to_spread * species.spread_lvl_mod[level]
        if spread_every != inf:
            self.spread_age += 1
            if self.spread_age >= spread_every:
                self.spread_age = 0
                for _ in range(species.young): self.spread(map)
        grow_every = species.age_to_grow * species.grow_lvl_mod[level]
        if grow_every != inf:
            self.age += 1
            if self.age >= grow_every:
                self.age = 0
                self.spread_age = 0
                self.level += 1

    def inherit_gene(self):
        """The spread_gene for one of its young: the same as its own, unless it changes."""
        if self.spread_gene >= FAR_DISTANCE:
            return random.randint(*CLOSE_GENE) if random.random() < CLOSE_AGAIN_CHANCE else self.spread_gene
        return random.randint(*FAR_GENE) if random.random() < FAR_CHANCE else self.spread_gene

    def spread(self, map):
        """Try to start a new level 1 of the same species nearby, or sometimes far away. It only takes root with the
        rooting_chance of its tile. Returns the new one, or None if it couldn't spread."""
        species, habitat = self.species, self.habitat(map)
        quality, grid = habitat.quality[self.index], habitat.grid
        width, height = grid.shape
        left, top = int(self.position.x), int(self.position.y)
        gene = self.inherit_gene() if species.has_spread_gene else None
        if random.random() < species.drift_chance:
            x, y = random.choice(habitat.tiles[self.index])
            if grid[x, y]: return None
        else:
            # The same as Forest.spread: pick nearby tiles until one is open, and only check them all if that fails
            if gene is None: offsets, weights = spread_offsets(species.spread_distance, species.spread_falloff)
            else: offsets, weights = spread_offsets(gene, species.spread_falloff, FAR_DISTANCE if gene >= FAR_DISTANCE else 1, gene)
            for _ in range(SPREAD_TRIES):
                # The same as random.choices with these weights, but faster. This runs very often while the world generates
                dx, dy = offsets[bisect.bisect(weights, random.random() * weights[-1], 0, len(weights) - 1)]
                x, y = (left + dx) % width, (top + dy) % height
                if not grid[x, y] and quality[x, y] > 0: break
            else:
                open_spots = []
                for dx, dy in offsets:
                    x, y = (left + dx) % width, (top + dy) % height
                    if not grid[x, y] and quality[x, y] > 0:
                        open_spots.append(((x, y), math.hypot(dx, dy) ** -species.spread_falloff))
                if not open_spots: return None
                x, y = random.choices(*zip(*open_spots))[0]
        if random.random() >= self.rooting_chance(map, self.index, x, y): return None
        return self.place(map, (x, y), self.index, spread_gene=gene)

    @staticmethod
    def place(map, position, species, **options):
        """Add a new one to the map. Takes the same options as SessileOceanLife. Returns it, or None if it can't be there."""
        life = SessileOceanLife(position, species, **options)
        life.set_chances(map)
        life.tick_chance = min(1.0, max(life.age_chance, life.lifetime_chance))
        life = map.add_entity(life)
        # add_entity returns an error number instead if it refuses it
        return None if isinstance(life, int) else life

    @staticmethod
    def rooting_chance(map, index, x, y):
        """The chance that a new one of a species takes root on a tile, from 0 to 1. It is the quality of the tile, lowered
        by how crowded it is with the same species, and raised or lowered by the other species nearby."""
        habitat = SessileOceanLife.habitat(map)
        nearby = habitat.nearby
        chance = float(habitat.quality[index, x, y])
        if chance <= 0: return 0.0
        share = nearby[index, x, y] / max(habitat.room[index, x, y], 1)
        chance *= max(0.0, 1 - share / max(habitat.density[index, x, y], 1e-9))
        for other, multiplier in RELATED[index]:
            chance *= scaled(multiplier, min(1.0, nearby[other, x, y] / RELATION_NEIGHBORS))
        return min(1.0, chance)

    @staticmethod
    def sample_lives(index):
        """Play out single lives of a species to find out what a settled population looks like. Returns (moments, spreads):
        a list of (level, age, lifetime, spread_age), and how often one tries to spread in its life on average.
        See Forest.sample_lives."""
        moments = []
        lives = spreads = 0

        def count_spread(map):
            nonlocal spreads
            spreads += 1

        while len(moments) < LIFE_SAMPLES:
            life = SessileOceanLife((0, 0), index)
            life.spread = count_spread
            lives += 1
            for _ in range(LIFE_SAMPLES):
                moments.append((life.level, life.age, life.lifetime, life.spread_age))
                if random.random() < life.species.lifetime_chance: life.lifetime += 1
                life.get_older(None)
                if life.is_too_old(): break
        return moments, spreads / lives

    @staticmethod
    def populate(map, graphics, generations=1):
        """Fill a new world's ocean with life that is already close to how it ends up after a long simulation. It works the
        same way as MapData.populate_world does for forests, but with all the species at once, because they affect each other."""
        habitat = SessileOceanLife.habitat(map)
        spots = [(index, x, y) for index in range(len(SPECIES)) for x, y in habitat.tiles[index]]
        random.shuffle(spots)
        living = []
        for index, x, y in spots:
            if not habitat.grid[x, y] and random.random() < SessileOceanLife.rooting_chance(map, index, x, y):
                living.append(SessileOceanLife.place(map, (x, y), index))

        lives = [SessileOceanLife.sample_lives(index) for index in range(len(SPECIES))]
        # Each one tries to spread some number of times in its life and dies once, so this share of the events are deaths
        death_chance = [1 / (1 + spreads) for moments, spreads in lives]
        events = int(generations * sum(1 / death_chance[life.index] for life in living))
        for event in range(events):
            if event % 5000 == 0: graphics.update_with_loading_bar(event / events)
            if not living: break
            picked = random.randrange(len(living))
            life = living[picked]
            if random.random() < death_chance[life.index]:
                map.remove_entity(life)
                # The order doesn't matter, so the last one can fill the gap
                living[picked] = living[-1]
                living.pop()
            else:
                new = life.spread(map)
                if new: living.append(new)
        for life in living:
            life.level, life.age, life.lifetime, life.spread_age = random.choice(lives[life.index][0])
        graphics.update_with_loading_bar(1)

    def images(self, graphics, offset=Vector2(0, 0)):
        cls = SessileOceanLife
        scale = graphics.scale
        if scale < self.species.min_scale: return []
        if scale != cls.scaled_zoom or cls.scaled_pixels > MAX_SCALED_PIXELS:
            # The zoom can change every frame, so only the pictures for the latest one are kept
            cls.scaled_pictures = {}
            cls.scaled_pixels = 0
            cls.scaled_zoom = scale
        frames = self.species.frames
        frame = 0
        if frames > 1:
            frame = (time.get_ticks() // FRAME_TIME + self.first_frame) % frames
            if scale < COARSE_SCALE: frame -= frame % COARSE_FRAMES
        # Everything that changes how it looks, packed into one number, because that is faster to look up
        key = ((self.index * STILL_LAYOUTS + self.layout) * MAX_LEVEL + self._level - 1) * MAX_FRAMES + frame
        found = cls.scaled_pictures.get(key)
        if found is None: found = self.scale_picture(key, frame, scale)
        picture, left, top = found
        # Hidden garden eels have nothing to draw
        if picture is None: return []
        position, origin = self.position, graphics.origin
        x = (position.x + offset.x - origin.x) * scale
        y = (position.y + offset.y - origin.y) * scale
        return [(y, picture, (x + left, y + top))]

    def scale_picture(self, key, frame, scale):
        """Scale its picture to the zoom and remember it. Returns (picture, left, top), where left and top are how many
        pixels the picture's corner is from the corner of its tile."""
        cls = SessileOceanLife
        if key not in cls.pictures:
            if cls.picture_pixels > MAX_PICTURE_PIXELS:
                cls.pictures = {}
                cls.picture_pixels = 0
            made = cls.pictures[key] = self.create_picture(frame)
            if made[0]: cls.picture_pixels += made[0].get_width() * made[0].get_height()
        picture, left, top = cls.pictures[key]
        if picture is None: found = None, 0, 0
        else:
            zoom = scale / self.species.picture_tile
            size = max(1, round(picture.get_width() * zoom)), max(1, round(picture.get_height() * zoom))
            found = transform.scale(picture, size), left * zoom, top * zoom
            cls.scaled_pixels += size[0] * size[1]
        cls.scaled_pictures[key] = found
        return found

    def create_picture(self, frame):
        """Draw all of the tile's sprites into one picture, from back to front. Returns (picture, left, top), where left
        and top are where its corner is compared to the tile. picture is None if there is nothing to see."""
        # Sprites can only reach out of the tile if their size in tiles makes them bigger than it
        margin = 2 * SPRITE_SIZE
        canvas = Surface((2 * margin + math.ceil(self.species.picture_tile),) * 2, SRCALPHA)
        for size, (x, y), delay, flipped, angle in species_layouts(self.species)[self.layout][self._level - 1]:
            sprite = self.get_sprite(self.species, size, (frame + int(delay * self.species.frames)) % self.species.frames)
            if flipped: sprite = transform.flip(sprite, True, False)
            if self.species.rotates: sprite = turn(sprite, angle)
            left, top, width, height = sprite_box(self.species, size, flipped, angle)
            corner = math.floor(x * self.species.picture_tile - width / 2) - left, math.floor(y * self.species.picture_tile - height) - top
            canvas.blit(sprite, (corner[0] + margin, corner[1] + margin))
        used = canvas.get_bounding_rect()
        if not used.width: return None, 0, 0
        return canvas.subsurface(used).copy(), used.left - margin, used.top - margin

    @classmethod
    def get_sprite(cls, species, size, frame=0):
        """The sprite of a species at a size (SMALL or LARGE) and frame of its animation."""
        # Loaded on first use, because convert_alpha needs the window to be open
        if species.sheet not in cls.sheets:
            cls.sheets[species.sheet] = load_sheet(species.sheet).convert_alpha()
        return cls.sheets[species.sheet].subsurface(((species.column + frame) * SPRITE_SIZE, (species.row + size) * SPRITE_SIZE,
                                                     SPRITE_SIZE, SPRITE_SIZE))
