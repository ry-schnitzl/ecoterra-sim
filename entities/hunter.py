"""What everything that hunts for its food shares: getting hungry, looking for prey, attacking it, starving, and swimming in circles
on the screen. What each kind eats and does after a meal is in its own file."""
import functools
import math
import random

import numpy as np

from pygame import Vector2, time

import cfg
from entities.entity import Detail
from entities.moving_entity import NEIGHBORS, SMALL, MovingEntity, is_sea, offsets_within, way_to
from entities.sessile_ocean_life import SPECIES, SPECIES_INDEX, SessileOceanLife
from entities.whale_carcass import WhaleCarcass

# How many random tiles a hunter tries before it stays where it is
MOVE_TRIES = 20
# How many ticks a hungry hunter waits to try again when it had nowhere to go
RETRY_TIME = 60
# How many of the closest prey a hunter tries to find a way to
PREY_TRIES = 6
# How close prey has to be to its tile on the screen before it can be attacked, in tiles, so that nothing is bitten from afar
BITE_REACH = 1.5
# How much health a hunter has to take from a dead whale to be full, and how many tiles away it notices one
CARCASS_MEAL = 100
CARCASS_SIGHT = 12
# How far it can starve, as a share of the way to losing a level, before it takes other food over a dead whale in sight
CARCASS_PATIENCE = 0.6


@functools.lru_cache
def offset_indexes(distance):
    """Where the offsets of offsets_within are in a square of tiles made with tiles_around."""
    offsets = np.array(offsets_within(distance)) + distance
    return offsets[:, 0], offsets[:, 1]


def tiles_around(values, x, y, distance):
    """The square of an array of the map within a distance of a tile, wrapping around the map."""
    reach = np.arange(-distance, distance + 1)
    return values.take(x + reach, axis=0, mode="wrap").take(y + reach, axis=1, mode="wrap")


def floor_appeal(appeal_of):
    """The floor_appeal of a Hunter, from a dictionary with the names of species and how much more it likes tiles with them."""
    appeal = np.zeros(len(SPECIES) + 1)
    for name, amount in appeal_of.items(): appeal[SPECIES_INDEX[name] + 1] = amount
    return appeal


class Hunter(MovingEntity):
    """Something that hunts. Its hunger is full after eating and for new young, and counts down with a hunger_chance each tick. It
    looks for food once it is 0, and it keeps falling until it eats. At starving it loses a level and starts again from 0, and at
    level 1 it dies, unless can_starve is False.

    Kinds of it set the numbers below, and override finish_meal for how they grow and reproduce, and roam for where they go while
    there is nothing to hunt."""

    # None of these die of old age, unless they change this
    age_chance = 0
    lifetime_chance = 0

    # How far it swims in one move, and how far away it notices prey, in tiles in any direction
    move_distance = 5
    sight = 5
    # The classes it eats, the indexes of the species on the sea floor that it eats, and whether it prefers dead whales over them
    prey = ()
    floor_prey = frozenset()
    # For kinds that would rather eat something else than what is on the sea floor: how far they starve before they take it, as a share
    # of the way to losing a level. With 0 it is as good as the rest
    floor_patience = 0
    likes_carcasses = False
    # Which tiles it prefers while it roams. A tile is picked 1 + its appeal times as often as one without any. There
    # is one for each species on the sea floor, made with floor_appeal(), one for shallow water, and one for tiles with nothing on them
    floor_appeal = None
    shallow_appeal = 0
    empty_appeal = 0
    # How much health each bite takes, and the chance each tick of a bite
    bite_damage = 5
    bite_chance = 1 / 30
    full = 750
    hunger_chance = 1 / 20
    starving = -150
    can_starve = True

    # The sprites drawn at each level, their column in the sheet, and how many tiles wide they are
    sprites_at_level = [(SMALL,)]
    column = 0
    sprite_tiles = 0.5
    # The range of how wide the circles are that its sprites swim in, from their middle, in tiles, how flat they are, where 1 is
    # round, and the range of how long one takes, in milliseconds
    circle_size = (0.1, 0.26)
    circle_flatness = 0.6
    circle_time = (9000, 16000)
    # How many times as fast they swim while they feed or are attacked
    feeding_speed = 8

    def __init__(self, position, hunger=0, **options):
        """hunger: from full when it just ate, to 0 when it looks for food, down to starving.
        options: the same as for MovingEntity."""
        super().__init__(position, **options)
        self.hunger = hunger
        # What it is eating or about to, or None, and whether it is close enough to bite
        self.food = None
        self.is_feeding = False
        # How much of a dead whale it has eaten in this meal
        self.eaten = 0
        # The circle each sprite swims in: its middle, its size, and its speed in circles per millisecond, which is below 0 for
        # the ones that go the other way around. angles is how far around it each of them is
        self.circles = [(random.uniform(0.3, 0.7), random.uniform(0.3, 0.7), random.uniform(*self.circle_size),
                         random.choice((-1, 1)) / random.uniform(*self.circle_time)) for _ in self.sprites_at_level[-1]]
        self.angles = [random.random() for _ in self.circles]
        self.drawn_at = time.get_ticks()

    def description(self):
        return f"{self.name()}, level {self._level}" + (", feeding" if self.food and self.is_feeding else "")

    def name(self):
        return type(self).__name__

    def state(self, map):
        """What it is doing, for the diagnostic window."""
        if self.food: return f"{'Eating' if self.is_feeding else 'Going to'} {self.food.description()}"
        return "Looking for food" if self.is_hungry() else "Not hungry"

    def details(self, map):
        return super().details(map) + [Detail.count("Hunger", self.hunger, self.starving if self.is_hungry() else self.full),
                                       Detail("Doing", self.state(map))]

    # ---- simulation ----

    def is_hungry(self):
        return self.hunger <= 0

    def tick(self, map):
        super().tick(map)
        if not self.on_map: return
        # It doesn't get hungrier while it eats
        if not (self.food and self.is_feeding) and self.roll(self.hunger_chance):
            self.hunger -= 1
            # It just got hungry, so it doesn't wait for the move it had planned
            if self.hunger == 0: self.plan_move(map)
        if not self.is_hungry(): return
        if self.hunger <= self.starving:
            self.starve(map)
            if not self.on_map: return
        self.feed(map)

    def starve(self, map):
        """Lose a level, or die at level 1 if it can."""
        self.hunger = 0
        if self._level > 1: self.level -= 1
        elif self.can_starve: map.remove_entity(self)

    def feed(self, map):
        """Attack the prey next to it, if there is any."""
        if self.food and not self.can_reach(map, self.food):
            # It moved away, or something else finished it. Look for more as soon as it can move again
            self.food = None
            self.plan_move(map, soon=True)
        if self.food is None: self.food = self.find_food(map)
        self.is_feeding = self.food is not None and self.has_arrived(map) and (
            not self.food.is_moving or self.food.tiles_left(map) <= BITE_REACH)
        if self.is_feeding and self.roll(self.bite_chance): self.bite(map)

    def bite(self, map):
        damage = self.damage()
        has_died = self.food.take_damage(map, damage)
        if isinstance(self.food, WhaleCarcass):
            self.eaten += damage
            if self.eaten < CARCASS_MEAL and not has_died: return
        elif not has_died: return
        self.food = None
        self.is_feeding = False
        self.eaten = 0
        self.hunger = self.full
        self.finish_meal(map)

    def damage(self):
        return self.bite_damage

    def finish_meal(self, map):
        """Called when it is full again, to grow or to have young."""

    def can_reach(self, map, food):
        """Whether something is still there and on its tile or a neighboring one. Dead whales can't be eaten once they are on land."""
        if isinstance(food, WhaleCarcass) and food.is_beached: return False
        return food.on_map and max(map_distance(map, self.position, food.position)) <= 1

    def find_food(self, map):
        """Something to eat on a neighboring tile, or None."""
        x, y = int(self.position.x), int(self.position.y)
        around = [map.moving_on_tile(x + dx, y + dy) for dx, dy in NEIGHBORS]
        if self.likes_carcasses:
            for found in around:
                if isinstance(found, WhaleCarcass) and not found.is_beached: return found
            # It leaves other food alone to go to a dead whale
            if self.carcasses_in_sight(map): return None
        found = [entity for entity in around if isinstance(entity, self.prey)]
        if self.takes_floor_prey() and not (found and self.floor_patience):
            # It can be right above things on the sea floor
            tiles = [(x + dx, y + dy) for dx, dy in NEIGHBORS + [(0, 0)] if self.is_floor_prey(map, x + dx, y + dy)]
            found += [entity for tile in tiles for entity in map.entities_on_tile(*tile) if isinstance(entity, SessileOceanLife)]
        return random.choice(found) if found else None

    def takes_floor_prey(self):
        """Whether it is hungry enough to eat things on the sea floor."""
        return bool(self.floor_prey) and self.hunger <= self.starving * self.floor_patience

    def is_floor_prey(self, map, x, y):
        """Whether something it eats is on the sea floor of a tile. The grid has the index of the species + 1."""
        return int(SessileOceanLife.habitat(map).grid[map.ix(x), map.iy(y)]) - 1 in self.floor_prey

    def carcasses_in_sight(self, map):
        """The (dx, dy) of the dead whales it notices, from the closest to the farthest. After a while without food, it gives up on
        them, because it may not be able to get there."""
        if not map.moving_by_type[WhaleCarcass] or self.hunger < self.starving * CARCASS_PATIENCE: return []
        ways = [way_to(map, self.position, carcass.position) for carcass in map.moving_by_type[WhaleCarcass] if not carcass.is_beached]
        return sorted(((int(dx), int(dy)) for dx, dy in ways if max(abs(dx), abs(dy)) <= CARCASS_SIGHT), key=lambda way: math.hypot(*way))

    def food_in_sight(self, map):
        """The (dx, dy) of everything it notices that it could eat, from the closest to the farthest. Dead whales come first, and
        the sea floor comes last if it would rather eat something else."""
        if self.likes_carcasses: yield from self.carcasses_in_sight(map)
        x, y = int(self.position.x), int(self.position.y)
        takes_floor = self.takes_floor_prey()
        is_mixed = takes_floor and not self.floor_patience
        for dx, dy in offsets_within(self.sight):
            if (isinstance(map.moving_on_tile(x + dx, y + dy), self.prey)
                    or is_mixed and self.is_floor_prey(map, x + dx, y + dy)): yield dx, dy
        if takes_floor and not is_mixed:
            for dx, dy in offsets_within(self.sight):
                if self.is_floor_prey(map, x + dx, y + dy): yield dx, dy

    def plan_move(self, map, soon=False):
        """While it is restless, it moves again as soon as it arrives, so that it never stops looking."""
        super().plan_move(map, soon)
        if not self.is_restless(map): return
        arrival = self.arrives_at if self.arrives_at > map.ticks else map.ticks + RETRY_TIME
        if arrival < self.next_move:
            # The map skips the move that was planned above, because next_move is no longer the same
            self.next_move = arrival
            map.moves.setdefault(arrival, []).append(self)

    def is_restless(self, map):
        """Whether it moves on without a break."""
        return self.is_hungry() and not self.food

    def is_staying(self, map):
        # The same as in move: it stays with its food, and next to prey that it is about to eat
        return self.food is not None or (self.is_hungry() and self.find_food(map) is not None)

    def move(self, map):
        """Swim next to the closest prey if it is hungry and there is some in sight, or else roam."""
        if self.food: return
        if self.is_hungry():
            closest = None
            for tries, (dx, dy) in enumerate(self.food_in_sight(map)):
                # Already next to it
                if max(abs(dx), abs(dy)) <= 1: return
                if closest is None: closest = dx, dy
                if tries == PREY_TRIES: break
                spots = [(dx + side_x, dy + side_y) for side_x, side_y in NEIGHBORS]
                if self.swim_to_first(map, sorted(spots, key=lambda spot: math.hypot(*spot))): return
            if closest and self.swim_towards(map, *closest): return
        self.roam(map)

    def roam(self, map):
        """Swim to a random tile of the sea."""
        self.swim_to_first(map, self.random_spots(map, MOVE_TRIES))

    def random_spots(self, map, count):
        """The (dx, dy) of random tiles that are close enough for one move, more often ones that it prefers."""
        distance = self.move_distance
        x, y = int(self.position.x), int(self.position.y)
        weights = np.ones((2 * distance + 1, 2 * distance + 1))
        if self.shallow_appeal: weights += self.shallow_appeal * (tiles_around(map.tile, x, y, distance) >= cfg.shallows)
        if self.empty_appeal: weights += self.empty_appeal * ~tiles_around(map.occupied, x, y, distance)
        if self.floor_appeal is not None:
            weights += self.floor_appeal[tiles_around(SessileOceanLife.habitat(map).grid, x, y, distance)]
        return random.choices(offsets_within(distance), weights[offset_indexes(distance)].tolist(), k=count)

    def swim_to_first(self, map, spots):
        """Go to the first (dx, dy) of spots that it can swim to. Returns whether there was one."""
        for dx, dy in spots:
            if self.can_swim(map, dx, dy): return self.move_to(map, self.position.x + dx, self.position.y + dy)
        return False

    def swim_towards(self, map, dx, dy):
        """Get as close to the tile (dx, dy) away as one move can. Returns whether it could get any closer."""
        distance = math.hypot(dx, dy)
        spots = sorted((math.hypot(dx - x, dy - y), x, y) for x, y in offsets_within(self.move_distance))
        return self.swim_to_first(map, [(x, y) for left, x, y in spots[:30] if left < distance])

    def swim_away_from(self, map, others):
        """Go to the random tile that is the farthest from the closest of others, which are (dx, dy, entity)."""
        spots = self.random_spots(map, MOVE_TRIES)
        spots.sort(key=lambda spot: -min(math.hypot(dx - spot[0], dy - spot[1]) for dx, dy, _ in others))
        return self.swim_to_first(map, spots)

    def can_swim(self, map, dx, dy):
        """Whether the tile (dx, dy) away is open and in reach, with only sea on the straight line to it."""
        x, y = int(self.position.x), int(self.position.y)
        steps = max(abs(dx), abs(dy))
        return (0 < steps <= self.move_distance and self.is_open(map, x + dx, y + dy)
                and all(is_sea(map, x + round(dx * step / steps), y + round(dy * step / steps)) for step in range(1, steps)))

    # ---- drawing ----

    def swim_speed(self):
        """How many times as fast as usual its sprites swim now."""
        return self.feeding_speed if self.food and self.is_feeding or self.is_attacked() else 1

    def images(self, graphics, offset=Vector2(0, 0)):
        now = time.get_ticks()
        # Add up how far they swam since they were last drawn, so that changing speed doesn't make them jump
        passed = (now - self.drawn_at) * self.swim_speed()
        self.drawn_at = now
        glide_x, glide_y = self.glide_offset()
        # How fast all of them move to the right together, in tiles per millisecond
        drift = -self.glide_from[0] / self.glide_length if glide_x else 0
        images = []
        for place, size in enumerate(self.sprites_at_level[self._level - 1]):
            x, y, width, speed = self.circles[place]
            angle = self.angles[place] = (self.angles[place] + speed * passed) % 1
            around = math.tau * angle
            # They look the way they swim. The sprites face left, so they are mirrored on the way to the right
            flipped = drift - math.sin(around) * math.tau * speed * width > 0
            images.append(self.sprite_image(graphics, offset, x + glide_x + width * math.cos(around),
                                            y + glide_y + width * self.circle_flatness * math.sin(around),
                                            self.column, size, flipped, self.sprite_tiles))
        return images


def map_distance(map, start, end):
    """How many tiles two positions are apart along each axis, the shortest way around the map."""
    return [abs(distance) for distance in way_to(map, start, end)]
