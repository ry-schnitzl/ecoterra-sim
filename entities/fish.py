"""Schools of fish that swim around the sea looking for algae, jellyfish and sponges to eat, or for a dead whale."""
import random
from dataclasses import dataclass, field

import numpy as np

import cfg
from entities.algae import Algae
from entities.entity import Detail
from entities.hunter import Hunter, floor_appeal
from entities.jellyfish import Jellyfish
from entities.moving_entity import LARGE, SMALL, offsets_within
from entities.sessile_ocean_life import SPECIES_INDEX


@dataclass(frozen=True)
class FishKind:
    name: str
    # Its column in the sprite sheet, and how many tiles wide its sprites are drawn
    column: int
    sprite_tiles: float
    # The tiles it prefers while it isn't hungry: how much more it likes each species on the sea floor, shallow water, and tiles with
    # nothing on them. See Hunter
    floor_appeal: dict = field(default_factory=dict)
    shallow_appeal: float = 0
    empty_appeal: float = 0


# Kinds that also like shallow water need more for the sea floor, or it would hardly make a difference
CORALS = {name: 30 for name in ("red_coral", "brain_coral", "table_coral")}
GRASSES = {name: 30 for name in ("light_sea_grass", "green_sea_grass", "dark_sea_grass")}

# Apart from the tiles they prefer, all the kinds behave the same
KINDS = [
    FishKind("Tuna", 0, 0.55, empty_appeal=20),
    FishKind("Clownfish", 1, 0.36, {**CORALS, "sea_anemone": 400}),
    FishKind("Angelfish", 2, 0.42, {name: 80 for name in CORALS}, shallow_appeal=8),
    FishKind("Grouper", 3, 0.55, {name: 150 for name in GRASSES}, shallow_appeal=8),
    FishKind("Blue tang", 4, 0.42, {**CORALS, **GRASSES}),
]
KIND_FLOOR_APPEAL = [floor_appeal(kind.floor_appeal) for kind in KINDS]
KIND_INDEX = {kind.name: index for index, kind in enumerate(KINDS)}

SPONGES = frozenset(SPECIES_INDEX[name] for name in ("orange_sponge", "pink_sponge", "yellow_sponge"))
# The chance for each hunt that a fish would also eat sponges. The rest of the time, it swims past them
SPONGE_CHANCE = 0.2

# Fish above this level have young when they eat with a full age
YOUNG_ABOVE_LEVEL = 2
# How many schools of young they have at a time
YOUNG_COUNT = 2
# Fish of any kind don't have young while at least CROWDED_COUNT other schools are within CROWDED_DISTANCE tiles in any direction.
# Without this, there were more and more of them until they would have run out of algae
CROWDED_COUNT = 7
CROWDED_DISTANCE = 7
# How much health each bite takes from an algae at each level, from level 1 to level 5. Algae have 100 health, so eating one
# takes about 17 seconds at level 1, and 7.5 seconds at level 5
BITE_DAMAGE_AT_LEVEL = [3, 4, 5, 6, 7]

# How many schools a new world starts with for every 1000 tiles of sea. This is about how many they settle at after a few hours
SCHOOLS_PER_1000 = 45


class Fish(Hunter):
    """A school of one kind of fish on one tile. It has 5 levels, with more and bigger fish.

    It only grows when it finishes eating with a full age. Above level 2, that also gives it two schools of young. It doesn't die of
    old age, but it loses levels while it can't find food, and other animals hunt it."""

    # This has to be at least as high as age_chance, hunger_chance and bite_chance
    tick_chance = 0.05
    sprites_at_level = [
        (SMALL, SMALL),
        (SMALL, SMALL, SMALL),
        (LARGE, SMALL, SMALL),
        (LARGE, LARGE, SMALL, SMALL),
        (LARGE, LARGE, LARGE, SMALL, SMALL),
    ]
    max_level = len(sprites_at_level)
    assert len(BITE_DAMAGE_AT_LEVEL) == max_level, "Every level needs a bite damage"
    # Its age is full after about 2,200 ticks, which are 37 seconds
    age_chance = 0.045
    full_age = 100
    # It swims to another tile every 20 to 35 seconds, and glides 7.5 seconds for each tile. While it looks for food, it doesn't
    # wait between moves
    move_time = (1200, 2100)
    glide_time = 7500

    prey = (Algae, Jellyfish)
    likes_carcasses = True
    # It gets hungry after about 15,000 ticks, which are 4 minutes, and loses a level every 50 seconds after that
    full = 750
    hunger_chance = 1 / 20
    starving = -150

    def __init__(self, position, kind, **options):
        """kind: which kind of fish it is, as a name such as "Tuna" or an index in KINDS.
        options: the same as for Hunter."""
        super().__init__(position, **options)
        self.index = KIND_INDEX[kind] if isinstance(kind, str) else kind
        self.kind = KINDS[self.index]
        self.choose_food()
        self.column, self.sprite_tiles = self.kind.column, self.kind.sprite_tiles

    def name(self):
        return self.kind.name

    def damage(self):
        return BITE_DAMAGE_AT_LEVEL[self._level - 1]

    def random_spots(self, map, count):
        # While it is hungry, it looks everywhere for food
        likes = not self.is_hungry()
        self.floor_appeal = KIND_FLOOR_APPEAL[self.index] if likes else None
        self.shallow_appeal = self.kind.shallow_appeal if likes else 0
        self.empty_appeal = self.kind.empty_appeal if likes else 0
        return super().random_spots(map, count)

    def choose_food(self):
        """Decide whether it would eat sponges in its next hunt."""
        self.floor_prey = SPONGES if random.random() < SPONGE_CHANCE else frozenset()

    def starve(self, map):
        super().starve(map)
        self.choose_food()

    def finish_meal(self, map):
        """Use up a full age to grow a level, and to have young if it was already big enough."""
        self.choose_food()
        if self.age < self.full_age: return
        self.age = 0
        if self._level > YOUNG_ABOVE_LEVEL and self.schools_nearby(map) < CROWDED_COUNT:
            for _ in range(YOUNG_COUNT): self.place_young(map, Fish(self.position, self.index, hunger=self.hunger))
        self.level += 1

    def schools_nearby(self, map):
        x, y = int(self.position.x), int(self.position.y)
        return sum(isinstance(map.moving_on_tile(x + dx, y + dy), Fish) for dx, dy in offsets_within(CROWDED_DISTANCE))

    def details(self, map):
        return super().details(map) + [Detail("Schools nearby", f"{self.schools_nearby(map)} (crowded at {CROWDED_COUNT})")]

    @staticmethod
    def populate(map):
        """Scatter schools of fish of random kinds and ages over a new world's sea."""
        sea = np.argwhere(map.tile < cfg.beach).tolist()
        for spot in random.sample(sea, round(len(sea) * SCHOOLS_PER_1000 / 1000)):
            # Tiles with something else that moves are refused
            map.add_entity(Fish(spot, random.randrange(len(KINDS)), hunger=random.randint(0, Fish.full),
                                level=random.randint(1, Fish.max_level), age=random.randrange(Fish.full_age)))
