"""Sharks and alligators: slow hunters that live alone. Sharks eat dolphins and stingrays, and alligators eat fish and stingrays."""
import random

import numpy as np

import cfg
from entities.dolphin import Dolphin, Stingray
from entities.fish import Fish
from entities.hunter import Hunter
from entities.moving_entity import LARGE, SMALL


class SolitaryHunter(Hunter):
    """A hunter that keeps away from its own kind. Below its highest level it grows a level each time it eats. At the highest one
    it has young instead, as long as no other of its kind is in its territory."""

    # This has to be at least as high as hunger_chance and bite_chance
    tick_chance = 0.05
    sprites_at_level = [(SMALL, SMALL), (LARGE, SMALL, SMALL), (LARGE, LARGE, SMALL)]
    max_level = len(sprites_at_level)
    sprite_tiles = 0.7
    # Tight circles, that they swim a little slower than fish do
    circle_size = (0.07, 0.13)
    circle_time = (8500, 13000)
    feeding_speed = 3
    # The same time between moves as fish, but it takes longer to glide a tile
    move_time = (1200, 2100)
    glide_time = 9000

    likes_carcasses = True
    sight = 8
    bite_damage = 25
    # It gets hungry after about 6 minutes, and loses a level every 4 minutes after that
    full = 1080
    hunger_chance = 1 / 20
    starving = -720

    # How far away others of its kind keep it from having young, in tiles, and how many a new world starts with for every 1000
    # tiles of sea
    territory = 20
    per_1000 = 0.35

    def finish_meal(self, map):
        if self._level < self.max_level: self.level += 1
        elif not self.others_within(map, self.territory): self.place_young(map, type(self)(self.position, hunger=self.hunger))

    def roam(self, map):
        """Swim away from the closest one of its kind, or to a random tile if it is alone."""
        others = self.others_within(map, self.territory)
        if not others or not self.swim_away_from(map, others): super().roam(map)

    @classmethod
    def populate(cls, map):
        """Scatter them over a new world's sea, away from each other."""
        sea = np.argwhere(map.tile < cfg.beach).tolist()
        for _ in range(round(len(sea) * cls.per_1000 / 1000)):
            for spot in random.sample(sea, min(20, len(sea))):
                hunter = cls(spot, hunger=random.randint(0, cls.full), level=random.randint(1, cls.max_level))
                if hunter.others_within(map, cls.territory // 2): continue
                if not isinstance(map.add_entity(hunter), int): break


class Shark(SolitaryHunter):
    column = 5
    prey = (Dolphin, Stingray)
    # Its prey is hard to find, so it notices it from farther away. It gets hungry after about 12 minutes, and loses a level every 12
    # minutes after that. Without this, sharks died out in some worlds
    sight = 16
    full = 2160
    starving = -2160


class Alligator(SolitaryHunter):
    column = 8
    prey = (Fish, Stingray)
    # It gets hungry after about 18 minutes
    full = 3240
