"""What everything that moves around the map shares: counters, moving between tiles, being attacked and being drawn.

Moving entities are in a layer above the others. They can be on the same tile as things that stay in place, such as kelp
and rocks, but only one moving entity fits on a tile. What each kind does with its moves is in its own file."""
import math
import os
import random

from pygame import Vector2, image, time, transform

import cfg
from entities.entity import Detail, Entity

SMALL, LARGE = 0, 1

# The sheet of everything that swims or floats. It has a column for each variety, and a small row above a large row.
# Its animals face left
SPRITE_PATH = os.path.join(os.path.dirname(__file__), "..", "assets", "swimming_ocean_life.png")
SPRITE_SIZE = 16

# The (dx, dy) of the 8 tiles around a tile
NEIGHBORS = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]
# How long something still counts as being attacked after it was last hurt, in milliseconds
ATTACKED_TIME = 2500
# How many ticks the game runs each second, for showing times in seconds
TICKS_PER_SECOND = 60
# The shortest a tick can take, in milliseconds. The game's clock rounds down to whole ones, so it can run a little faster
# than TICKS_PER_SECOND
SHORTEST_TICK = 1000 // TICKS_PER_SECOND


def is_sea(map, x, y):
    """Whether a tile, which may be past the edges of the map, is ocean. Rivers don't count."""
    return map.tile[map.ix(x), map.iy(y)] < cfg.beach


class MovingEntity(Entity):
    """Something that moves from tile to tile. Kinds of it set the numbers below and override move, get_older and images.

    Its counters go up at random: each tick, it has a chance to count towards its age and its lifetime. It moves after a
    random time between the shortest and the longest in move_time.
    position is always the tile it is on for the simulation. On the screen it glides there from the tile it left."""

    is_moving = True
    # Images can be this many tiles away from the entity's tile while it glides to it, and they hang over a little
    draw_margin = 8

    # The map updates it on this share of the ticks. It has to be at least as high as every chance below
    tick_chance = 0.05
    max_level = 3
    # The chances each tick of counting towards its age and lifetime, and how high each of those counts. What happens at a
    # full age is up to each kind. It dies at a full lifetime. Kinds with a lifetime_chance of 0 don't die of old age
    age_chance = 0.01
    full_age = 100
    lifetime_chance = 0.001
    full_lifetime = 100
    # The chance each tick of getting back 1 health while it is hurt
    heal_chance = 0
    # The shortest and longest time between two moves, in ticks. There are 60 ticks in a second
    move_time = (120, 300)
    # How long it takes to glide one tile, in milliseconds
    glide_time = 1000

    # The sprite sheet, and its sprites at the sizes they were last drawn at
    sheet = None
    scaled_sprites = {}
    scaled_zoom = None

    def __init__(self, position, level=1, age=0, lifetime=0, health=100):
        super().__init__((int(position[0]), int(position[1])), health)
        self.level = level
        self.age = age
        self.lifetime = lifetime
        # The ticks of its last and next move. The next one is chosen when it is added to the map
        self.last_move = self.next_move = 0
        # Where it was on the screen when it started to glide, compared to its tile, and when that was
        self.glide_from = (0.0, 0.0)
        self.glide_start = 0
        self.glide_length = 0
        # The tick when it has finished gliding, so that the simulation can wait for that without depending on the clock
        self.arrives_at = 0
        # When it was last hurt, or None if it never was
        self.attacked_at = None

    @property
    def level(self):
        return self._level

    @level.setter
    def level(self, level):
        self._level = max(1, min(self.max_level, int(level)))

    def is_valid_location(self, map):
        return is_sea(map, self.position.x, self.position.y)

    def details(self, map):
        wait = max(0, self.next_move - map.ticks)
        return super().details(map) + [
            Detail.count("Level", self._level, self.max_level),
            Detail.count("Age", self.age, self.full_age),
            *([Detail.count("Lifetime", self.lifetime, self.full_lifetime)] if self.lifetime_chance else []),
            Detail("Could move at" if self.is_staying(map) else "Moves at", f"tick {self.next_move:,}"),
            Detail("Time until then", f"{wait:,} ticks ({wait / TICKS_PER_SECOND:.1f} s)")]

    def on_add(self, map):
        self.last_move = map.ticks
        self.plan_move(map)

    # ---- simulation ----

    def roll(self, chance):
        """Whether something with this chance each tick happens. The map only updates it on a tick_chance share of the
        ticks, so dividing by that gives the right chance."""
        return random.random() < chance / self.tick_chance

    def tick(self, map):
        if self.roll(self.lifetime_chance):
            self.lifetime += 1
            if self.lifetime >= self.full_lifetime:
                map.remove_entity(self)
                return
        if self.roll(self.age_chance): self.get_older(map)
        if self.health < self.max_health and self.roll(self.heal_chance): self.health += 1

    def plan_move(self, map, soon=False):
        """Choose when to move next: a random time between the shortest and longest after the last move, or with soon, as early
        as that allows."""
        shortest, longest = self.move_time
        wait = shortest if soon else random.randint(shortest, longest)
        self.next_move = max(self.last_move + wait, map.ticks + 1)
        map.moves.setdefault(self.next_move, []).append(self)

    def start_move(self, map):
        """Called by the map when it is time to move."""
        self.last_move = map.ticks
        self.move(map)
        self.plan_move(map)

    def get_older(self, map):
        """Count towards a full age. The count stays full until something uses it up."""
        self.age = min(self.age + 1, self.full_age)

    def is_staying(self, map):
        """Whether it would stay where it is if its time to move came now. Kinds that sometimes choose to stay override this."""
        return False

    def move(self, map):
        """Choose a tile and go there with move_to. Every kind has its own way to choose."""

    def is_open(self, map, x, y):
        """Whether it could move to a tile: it has to be sea, with no other moving entity on it."""
        return is_sea(map, x, y) and map.moving_on_tile(x, y) is None

    def move_to(self, map, x, y):
        """Move to a tile, which may be past the edges of the map, and start gliding there. Returns whether it could."""
        left, top = self.position
        if not map.move_entity(self, x, y): return False
        self.glide(map, left - x, top - y)
        return True

    def take_damage(self, map, amount):
        """Lose health to an attack, and die when it runs out. Returns whether it died."""
        self.health -= amount
        self.attacked_at = time.get_ticks()
        if self.health > 0: return False
        map.remove_entity(self)
        return True

    def is_attacked(self):
        """Whether it was hurt a moment ago."""
        return self.attacked_at is not None and time.get_ticks() - self.attacked_at < ATTACKED_TIME

    def place_young(self, map, young):
        """Put a new entity on a random open tile next to this one, gliding out of it. Returns whether there was room."""
        x, y = int(self.position.x), int(self.position.y)
        spots = [(x + dx, y + dy) for dx, dy in NEIGHBORS if self.is_open(map, x + dx, y + dy)]
        if not spots: return False
        spot = random.choice(spots)
        young.position = Vector2(spot)
        if isinstance(map.add_entity(young), int): return False
        young.glide(map, x - spot[0], y - spot[1])
        return True

    # ---- drawing ----

    def glide(self, map, dx, dy):
        """Start gliding to its tile from (dx, dy) tiles away. If it was still gliding, it carries on from where it was."""
        old_x, old_y = self.glide_offset()
        self.glide_from = dx + old_x, dy + old_y
        self.glide_start = time.get_ticks()
        self.glide_length = self.glide_time * max(1.0, math.hypot(*self.glide_from))
        self.arrives_at = map.ticks + math.ceil(self.glide_length / SHORTEST_TICK)

    def has_arrived(self, map):
        """Whether it has finished gliding to its tile."""
        return map.ticks >= self.arrives_at

    def glide_offset(self):
        """How far it is from its tile on the screen, in tiles."""
        passed = time.get_ticks() - self.glide_start
        if passed >= self.glide_length: return 0.0, 0.0
        left = 1 - passed / self.glide_length
        return self.glide_from[0] * left, self.glide_from[1] * left

    def health_bar_spot(self, graphics, offset, images):
        # Always the top of its tile, so that the bar glides along with it but doesn't shake as its sprites swim around
        x, y = self.screen_position(graphics, offset)
        glide_x, glide_y = self.glide_offset()
        return x + (0.5 + glide_x) * graphics.scale, y + glide_y * graphics.scale

    @classmethod
    def get_sprite(cls, column, size, flipped, tiles, scale):
        """A sprite from the sheet, drawn tiles wide at a zoom of scale pixels per tile. The sprites for the latest zoom are
        remembered."""
        base = MovingEntity
        if scale != base.scaled_zoom:
            base.scaled_sprites = {}
            base.scaled_zoom = scale
        key = column, size, flipped, tiles
        sprite = base.scaled_sprites.get(key)
        if sprite is None:
            # Loaded on first use, because convert_alpha needs the window to be open
            if base.sheet is None: base.sheet = image.load(SPRITE_PATH).convert_alpha()
            sprite = base.sheet.subsurface((column * SPRITE_SIZE, size * SPRITE_SIZE, SPRITE_SIZE, SPRITE_SIZE))
            width = max(1, round(tiles * scale))
            sprite = transform.scale(transform.flip(sprite, flipped, False), (width, width))
            base.scaled_sprites[key] = sprite
        return sprite

    def sprite_image(self, graphics, offset, x, y, column, size, flipped, tiles):
        """The (base, image, position) to draw a sprite with its middle at (x, y), in tiles from the corner of its tile."""
        scale = graphics.scale
        sprite = self.get_sprite(column, size, flipped, tiles, scale)
        left = (self.position.x + offset.x + x - graphics.origin.x) * scale
        top = (self.position.y + offset.y + y - graphics.origin.y) * scale
        half = sprite.get_width() / 2
        return top, sprite, (round(left - half), round(top - half))
