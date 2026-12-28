"""Schools of fish that swim around the sea looking for algae to eat."""
import math
import random
from dataclasses import dataclass

import numpy as np

from pygame import Vector2, time

import cfg
from entities.algae import Algae, algae_nearby
from entities.entity import Detail
from entities.moving_entity import LARGE, NEIGHBORS, SMALL, MovingEntity, is_sea


@dataclass(frozen=True)
class FishKind:
    name: str
    # Its column in the sprite sheet, and how many tiles wide its sprites are drawn
    column: int
    sprite_tiles: float


# All the kinds behave the same, and only look different
KINDS = [
    FishKind("Tuna", 0, 0.55),
    FishKind("Clownfish", 1, 0.36),
    FishKind("Angelfish", 2, 0.42),
    FishKind("Grouper", 3, 0.55),
    FishKind("Blue tang", 4, 0.42),
]
KIND_INDEX = {kind.name: index for index, kind in enumerate(KINDS)}

# The fish drawn at each level, from level 1 to level 5
SPRITES_AT_LEVEL = [
    (SMALL, SMALL),
    (SMALL, SMALL, SMALL),
    (LARGE, SMALL, SMALL),
    (LARGE, LARGE, SMALL, SMALL),
    (LARGE, LARGE, LARGE, SMALL, SMALL),
]
# Fish above this level have young when they eat with a full age
YOUNG_ABOVE_LEVEL = 2

# How far fish swim in one move, and how far away they notice algae, in tiles in any direction
MOVE_DISTANCE = 5
# How many random tiles a fish tries before it stays where it is
MOVE_TRIES = 20
# How many ticks a hungry fish waits to try again when it had nowhere to go
RETRY_TIME = 60
# How much health each bite takes from an algae at each level, from level 1 to level 5, and the chance each tick of a bite.
# Algae have 100 health, so eating one takes about 17 seconds at level 1, and 7.5 seconds at level 5
BITE_DAMAGE_AT_LEVEL = [3, 4, 5, 6, 7]
assert len(BITE_DAMAGE_AT_LEVEL) == len(SPRITES_AT_LEVEL), "Every level needs a bite damage"
BITE_CHANCE = 1 / 30
# The hunger of fish is FULL after eating and for new young, and counts down with a HUNGER_CHANCE each tick. They look for food
# once it is 0, after about 2,000 ticks, which are 33 seconds. It keeps falling below 0 until they eat. At STARVING they lose
# a level and start again from 0, and at level 1 they die. This is the only thing that fish die of
FULL = 750
HUNGER_CHANCE = 1 / 20
STARVING = -150

# The range of how wide the circles are that the fish of a school swim in, from their middle, in tiles, how much flatter than
# wide they are, and how long one takes, in milliseconds. While they feed or are attacked, they swim FAST times as fast
CIRCLE_SIZE = (0.1, 0.26)
CIRCLE_FLATNESS = 0.6
CIRCLE_TIME = (9000, 16000)
FAST = 8

# How many schools a new world starts with for every 1000 tiles of sea
SCHOOLS_PER_1000 = 4


class Fish(MovingEntity):
    """A school of one kind of fish on one tile. It has 5 levels, with more and bigger fish.

    It only grows when it finishes eating an algae with a full age. Above level 2, that also gives it a school of young.
    It doesn't die of old age, but it loses levels while it can't find food."""

    # This has to be at least as high as age_chance, HUNGER_CHANCE and BITE_CHANCE
    tick_chance = 0.05
    max_level = len(SPRITES_AT_LEVEL)
    # Its age is full after about 2,200 ticks, which are 37 seconds. With the HUNGER_CHANCE above, this kept fish steady in
    # tests of 6 hours on open sea. Slower hunger made them boom and crash, and faster hunger made them die out
    age_chance = 0.045
    full_age = 100
    lifetime_chance = 0
    # It swims to another tile every 20 to 35 seconds, and glides 7.5 seconds for each tile. While it looks for food, it doesn't
    # wait between moves, see plan_move
    move_time = (1200, 2100)
    glide_time = 7500

    def __init__(self, position, kind, hunger=0, **options):
        """kind: which kind of fish it is, as a name such as "Tuna" or an index in KINDS.
        hunger: from FULL when it just ate, to 0 when it looks for food, down to STARVING.
        options: the same as for MovingEntity."""
        super().__init__(position, **options)
        self.index = KIND_INDEX[kind] if isinstance(kind, str) else kind
        self.kind = KINDS[self.index]
        self.hunger = hunger
        # The algae it is eating or on its way to, or None, and whether it has reached it. It only bites once it has
        self.food = None
        self.is_feeding = False
        # The circle each fish swims in: its middle, its size, and its speed in circles per millisecond, which is below 0 for
        # the ones that go the other way around. angles is how far around it each of them is
        self.circles = [(random.uniform(0.3, 0.7), random.uniform(0.3, 0.7), random.uniform(*CIRCLE_SIZE),
                         random.choice((-1, 1)) / random.uniform(*CIRCLE_TIME)) for _ in SPRITES_AT_LEVEL[-1]]
        self.angles = [random.random() for _ in self.circles]
        self.drawn_at = time.get_ticks()

    def description(self):
        return f"{self.kind.name}, level {self._level}" + (", feeding" if self.food and self.is_feeding else "")

    def details(self, map):
        if self.food: state = f"{'Eating' if self.is_feeding else 'Going to'} {self.food.description()}"
        else: state = "Not hungry" if self.hunger > 0 else "Looking for food"
        return super().details(map) + [Detail.count("Hunger", self.hunger, FULL if self.hunger > 0 else STARVING), Detail("Doing", state)]

    # ---- simulation ----

    def tick(self, map):
        super().tick(map)
        # It doesn't get hungrier while it eats
        if not (self.food and self.is_feeding) and self.roll(HUNGER_CHANCE):
            self.hunger -= 1
            # It just got hungry, so it doesn't wait for the move it had planned
            if self.hunger == 0: self.plan_move(map)
        if self.hunger > 0: return
        if self.hunger <= STARVING:
            self.starve(map)
            if not self.on_map: return
        if self.food and not self.can_reach(map, self.food):
            # It drifted away, or another school finished it. Look for more as soon as it can move again
            self.food = None
            self.plan_move(map, soon=True)
        if self.food is None: self.food = self.find_food(map)
        self.is_feeding = self.food is not None and self.has_arrived(map)
        if self.is_feeding and self.roll(BITE_CHANCE):
            if self.food.take_damage(map, BITE_DAMAGE_AT_LEVEL[self._level - 1]): self.finish_meal(map)

    def starve(self, map):
        """Lose a level, or die at level 1."""
        self.hunger = 0
        if self._level == 1: map.remove_entity(self)
        else: self.level -= 1

    def can_reach(self, map, algae):
        """Whether an algae is still alive and on a neighboring tile."""
        if not algae.on_map: return False
        dx, dy = algae.position - self.position
        return all(min(abs(distance), size - abs(distance)) <= 1 for distance, size in ((dx, map.dim.x), (dy, map.dim.y)))

    def find_food(self, map):
        """An algae on a neighboring tile, or None."""
        x, y = int(self.position.x), int(self.position.y)
        found = [map.moving_on_tile(x + dx, y + dy) for dx, dy in NEIGHBORS]
        found = [algae for algae in found if isinstance(algae, Algae)]
        return random.choice(found) if found else None

    def finish_meal(self, map):
        """Use up a full age to grow a level, and to have young if it was already big enough."""
        self.food = None
        self.hunger = FULL
        if self.age < self.full_age: return
        self.age = 0
        if self._level > YOUNG_ABOVE_LEVEL: self.place_young(map, Fish(self.position, self.index, hunger=self.hunger))
        self.level += 1

    def plan_move(self, map, soon=False):
        """While it is hungry and has no food, it moves again as soon as it arrives, so that it never stops looking."""
        super().plan_move(map, soon)
        if self.hunger > 0 or self.food: return
        arrival = self.arrives_at if self.arrives_at > map.ticks else map.ticks + RETRY_TIME
        if arrival < self.next_move:
            # The map skips the move that was planned above, because next_move is no longer the same
            self.next_move = arrival
            map.moves.setdefault(arrival, []).append(self)

    def is_staying(self, map):
        # The same as in move: it stays with its food, and next to algae that it is about to eat
        return self.food is not None or (self.hunger <= 0 and self.find_food(map) is not None)

    def move(self, map):
        """Swim next to the closest algae if it is hungry and there is one in reach, or else to a random tile of the sea."""
        # Fish that are eating stay with their food
        if self.food: return
        x, y = int(self.position.x), int(self.position.y)
        if self.hunger <= 0:
            for dx, dy in sorted(algae_nearby(map, x, y, MOVE_DISTANCE), key=lambda offset: math.hypot(*offset)):
                # Already next to it
                if max(abs(dx), abs(dy)) <= 1: return
                spots = [(dx + side_x, dy + side_y) for side_x, side_y in NEIGHBORS]
                for spot in sorted(spots, key=lambda spot: math.hypot(*spot)):
                    if self.can_swim(map, *spot):
                        self.move_to(map, x + spot[0], y + spot[1])
                        return
        for _ in range(MOVE_TRIES):
            dx, dy = random.randint(-MOVE_DISTANCE, MOVE_DISTANCE), random.randint(-MOVE_DISTANCE, MOVE_DISTANCE)
            if (dx or dy) and self.can_swim(map, dx, dy):
                self.move_to(map, x + dx, y + dy)
                return

    def can_swim(self, map, dx, dy):
        """Whether the tile (dx, dy) away is open and in reach, with only sea on the straight line to it."""
        x, y = int(self.position.x), int(self.position.y)
        steps = max(abs(dx), abs(dy))
        return (steps <= MOVE_DISTANCE and self.is_open(map, x + dx, y + dy)
                and all(is_sea(map, x + round(dx * step / steps), y + round(dy * step / steps)) for step in range(1, steps)))

    @staticmethod
    def populate(map):
        """Scatter schools of fish of random kinds and ages over a new world's sea."""
        sea = np.argwhere(map.tile < cfg.beach).tolist()
        for spot in random.sample(sea, round(len(sea) * SCHOOLS_PER_1000 / 1000)):
            # Tiles with algae are refused
            map.add_entity(Fish(spot, random.randrange(len(KINDS)), hunger=random.randint(0, FULL),
                                level=random.randint(1, Fish.max_level), age=random.randrange(Fish.full_age)))

    # ---- drawing ----

    def images(self, graphics, offset=Vector2(0, 0)):
        now = time.get_ticks()
        # Add up how far they swam since they were last drawn, so that changing speed doesn't make them jump
        passed = (now - self.drawn_at) * (FAST if self.food and self.is_feeding or self.is_attacked() else 1)
        self.drawn_at = now
        glide_x, glide_y = self.glide_offset()
        # How fast the school as a whole moves to the right, in tiles per millisecond
        drift = -self.glide_from[0] / self.glide_length if glide_x else 0
        images = []
        for place, size in enumerate(SPRITES_AT_LEVEL[self._level - 1]):
            x, y, width, speed = self.circles[place]
            angle = self.angles[place] = (self.angles[place] + speed * passed) % 1
            around = math.tau * angle
            # They look the way they swim. The sprites face left, so they are mirrored on the way to the right
            flipped = drift - math.sin(around) * math.tau * speed * width > 0
            images.append(self.sprite_image(graphics, offset, x + glide_x + width * math.cos(around),
                                            y + glide_y + width * CIRCLE_FLATNESS * math.sin(around),
                                            self.kind.column, size, flipped, self.kind.sprite_tiles))
        return images
