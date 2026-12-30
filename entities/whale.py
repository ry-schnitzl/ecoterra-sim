"""Whales, which never stop swimming and swallow algae. When they die, their body drifts on, see WhaleCarcass."""
import math
import random

import numpy as np

from pygame import Vector2

import cfg
from entities.algae import Algae
from entities.hunter import Hunter
from entities.moving_entity import LARGE, NEIGHBORS, SMALL
from entities.whale_carcass import BOB_HEIGHT, BOB_TIME, WHALE_COLUMN, WHALE_TILES, WhaleCarcass

# The level a whale goes back to after it has had young
LEVEL_AFTER_YOUNG = 3
# How many radians it can turn between two tiles
TURN = 0.35


class Whale(Hunter):
    """A whale on one tile. It grows a level each time it eats, and at level 5 it has young instead and goes back to level 3.

    It loses levels while it can't find food, but it only dies of old age."""

    # This has to be at least as high as hunger_chance and lifetime_chance
    tick_chance = 0.05
    sprites_at_level = [(SMALL,), (SMALL,), (LARGE,), (LARGE,), (LARGE, SMALL)]
    max_level = len(sprites_at_level)
    max_health = 1000
    column = WHALE_COLUMN
    sprite_tiles = WHALE_TILES
    # Its images reach farther out of its tile than those of others
    draw_margin = 9
    # It glides a tile in 12 seconds, or 17 seconds diagonally. It only looks for the next one once it is there, after a short pause,
    # in ticks
    glide_time = 12000
    pause = (30, 90)

    prey = (Algae,)
    sight = 10
    # It gets hungry after about 10 minutes, and loses a level every 10 minutes after that
    full = 1800
    hunger_chance = 1 / 20
    starving = -1800
    can_starve = False
    # It lives for about 2.5 hours
    lifetime_chance = 100 / 540000
    full_lifetime = 100

    # It only has young while there are fewer than crowded_count others within crowded_distance tiles
    crowded_distance = 45
    crowded_count = 2
    per_1000 = 0.2

    def __init__(self, position, **options):
        super().__init__(position, **options)
        # The direction that it swims in, in radians
        self.heading = random.uniform(0, math.tau)
        # Where its sprites are. The young one of level 5 swims beside it
        self.floats = [(0.5, 0.5, False, random.uniform(*BOB_TIME), random.random()),
                       (0.1, 0.85, False, random.uniform(*BOB_TIME), random.random())]
        self.faces_right = random.random() < 0.5

    # ---- simulation ----

    def die_of_age(self, map):
        """Leave its body behind, with the health that it had."""
        map.remove_entity(self)
        map.add_entity(WhaleCarcass(self.position, health=self.health))

    def feed(self, map):
        # It eats when it moves, see move
        pass

    def plan_move(self, map, soon=False):
        # If it moved on before it arrived, its sprites would fall farther and farther behind
        self.next_move = max(self.arrives_at, map.ticks) + random.randint(*self.pause)
        map.moves.setdefault(self.next_move, []).append(self)

    def is_staying(self, map):
        return False

    def move(self, map):
        """Swim to a neighboring tile. While it is hungry, that is towards the closest algae. It kills the algae next to it and moves
        into its tile."""
        x, y = int(self.position.x), int(self.position.y)
        if self.is_hungry():
            found = next(self.food_in_sight(map), None)
            if found:
                self.heading = math.atan2(found[1], found[0])
                if max(abs(found[0]), abs(found[1])) == 1:
                    algae = map.moving_on_tile(x + found[0], y + found[1])
                    algae.take_damage(map, algae.health)
                    self.swim(map, *found)
                    self.hunger = self.full
                    self.finish_meal(map)
                    return
        else: self.heading += random.uniform(-TURN, TURN)
        spots = [(dx, dy) for dx, dy in NEIGHBORS if self.is_open(map, x + dx, y + dy)]
        if not spots: return
        ahead = math.cos(self.heading), math.sin(self.heading)
        # The open tile that is the closest to straight ahead
        dx, dy = max(spots, key=lambda spot: (spot[0] * ahead[0] + spot[1] * ahead[1]) / math.hypot(*spot))
        # It turns when land is in the way
        if dx * ahead[0] + dy * ahead[1] < 0.5: self.heading = math.atan2(dy, dx) + random.uniform(-TURN, TURN)
        self.swim(map, dx, dy)

    def swim(self, map, dx, dy):
        if dx: self.faces_right = dx > 0
        self.move_to(map, self.position.x + dx, self.position.y + dy)

    def finish_meal(self, map):
        if self._level < self.max_level: self.level += 1
        elif len(self.others_within(map, self.crowded_distance)) < self.crowded_count:
            if self.place_young(map, Whale(self.position, hunger=self.hunger)): self.level = LEVEL_AFTER_YOUNG

    @staticmethod
    def populate(map):
        """Scatter whales of random ages over a new world's sea."""
        sea = np.argwhere(map.tile < cfg.beach).tolist()
        for spot in random.sample(sea, max(2, round(len(sea) * Whale.per_1000 / 1000))):
            map.add_entity(Whale(spot, hunger=random.randint(0, Whale.full), level=random.randint(1, Whale.max_level),
                                 lifetime=random.randrange(Whale.full_lifetime)))

    # ---- drawing ----

    def images(self, graphics, offset=Vector2(0, 0)):
        # They all face the way it swims
        floats = [(x if not self.faces_right else 1 - x, y, self.faces_right, bob_time, start)
                  for x, y, _, bob_time, start in self.floats]
        return self.bobbing_images(graphics, offset, floats, self.sprites_at_level[self._level - 1], self.column,
                                   self.sprite_tiles, BOB_HEIGHT)
