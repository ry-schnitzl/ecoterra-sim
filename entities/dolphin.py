"""Dolphins and stingrays: hunters that live in groups with a leader, slow while they wait and quick while they hunt."""
import random

import numpy as np

import cfg
from entities.entity import Detail
from entities.fish import Fish
from entities.hunter import MOVE_TRIES, Hunter
from entities.moving_entity import LARGE, SMALL, offsets_within, way_to
from entities.sessile_ocean_life import SPECIES_INDEX, SessileOceanLife

SHELLFISH = frozenset(SPECIES_INDEX[name] for name in ("white_clam", "brown_oyster", "black_mussel"))

# How many of each level above 1 a group needs, by level. While there are fewer, the next one of the level below that eats grows
# into it. There is one leader, which is level 4
WANTED_AT_LEVEL = {2: 3, 3: 2, 4: 1}
LEADER_LEVEL = 4
# The most that a group can have. A full group doesn't have young, but it can split in two
GROUP_SIZE = 8
# How far from the leader the others stay, in tiles, how far behind they have to be to hurry, and how far to lose the group
FOLLOW_DISTANCE = 3
HURRY_DISTANCE = 6
LOST_DISTANCE = 40


class Group:
    """The members of one group, in the order that they joined."""

    def __init__(self):
        self.members = []

    def count(self, level):
        return sum(member.level == level for member in self.members)

    def leader(self):
        """The one that the others follow: the level 4, or the highest level while there is none."""
        return max(self.members, key=lambda member: member.level, default=None)


class GroupHunter(Hunter):
    """A hunter in a group. All levels but the first have young when they eat, while there is room in the group. They grow a level
    when they eat while the group has too few of the next level."""

    # This has to be at least as high as hunger_chance and bite_chance
    tick_chance = 0.05
    sprites_at_level = [(SMALL, SMALL), (LARGE, SMALL, SMALL), (LARGE, LARGE, SMALL), (LARGE, LARGE, LARGE, SMALL)]
    max_level = len(sprites_at_level)
    # Round circles. While they wait, they swim about as fast as sharks
    circle_size = (0.14, 0.26)
    circle_flatness = 1
    circle_time = (17000, 26000)
    # How many times as fast their sprites swim while they hunt, and while they feed
    hunting_speed = 3
    feeding_speed = 6

    # How long gliding a tile takes while they wait, the same as for sharks, and while they hunt
    waiting_glide = 9000
    hunting_glide = 3000
    move_time = (1500, 2700)

    sight = 9
    bite_damage = 15
    # It gets hungry after about 12 minutes, and loses a level every 4 minutes after that
    full = 2160
    hunger_chance = 1 / 20
    starving = -720

    # How far away leaders of other groups keep a group from splitting, in tiles
    territory = 45
    # How many groups a new world starts with for every 1000 tiles of sea
    groups_per_1000 = 0.09

    def __init__(self, position, group=None, **options):
        """group: the Group it joins once it is on the map, or None for a new one.
        options: the same as for Hunter."""
        super().__init__(position, **options)
        self.group = group or Group()

    def details(self, map):
        leader = self.group.leader()
        return super().details(map) + [Detail("Group", f"{len(self.group.members)}, " + (
            "led by this one" if leader is self else f"following {leader.id}"))]

    def on_add(self, map):
        self.group.members.append(self)
        super().on_add(map)

    def on_remove(self, map):
        self.group.members.remove(self)

    def join(self, group):
        """Leave its group for another one. There is only one leader in each, so another one becomes level 3."""
        self.group.members.remove(self)
        if self._level == LEADER_LEVEL and group.count(LEADER_LEVEL): self.level -= 1
        self.group = group
        group.members.append(self)

    # ---- simulation ----

    def is_hunting(self):
        """It hunts while it is hungry, and a leader also leads the hunt while any of the others are."""
        return self.is_hungry() or self.leads() and any(member.is_hungry() for member in self.group.members)

    def leads(self):
        return self.group.leader() is self

    @property
    def glide_time(self):
        return self.hunting_glide if self.is_hunting() or self.is_behind else self.waiting_glide

    # Whether it is so far behind the leader that it hurries
    is_behind = False

    def way_to_leader(self, map):
        return way_to(map, self.position, self.group.leader().position)

    def is_restless(self, map):
        if self.food: return False
        return self.is_hunting() or max(map_abs(self.way_to_leader(map))) > HURRY_DISTANCE

    def finish_meal(self, map):
        level, group = self._level, self.group
        is_needed = level < self.max_level and group.count(level + 1) < WANTED_AT_LEVEL[level + 1]
        if level > 1:
            if len(group.members) >= GROUP_SIZE: self.split_group(map)
            if len(self.group.members) < GROUP_SIZE:
                self.place_young(map, type(self)(self.position, self.group, hunger=self.hunger))
        # Splitting may have made it a leader already
        if is_needed and self._level == level and self.group is group: self.level += 1

    def split_group(self, map):
        """Become the leader of a new group with half of a full one, if no other group is close and it is old enough."""
        if self._level != LEADER_LEVEL - 1 or self.leads(): return
        if any(other.group is not self.group and other.leads() for _, _, other in self.others_within(map, self.territory)): return
        followers = [member for member in self.group.members if member is not self and member.level < LEADER_LEVEL]
        followers = sorted(followers, key=lambda member: member.level)[::2]
        self.join(Group())
        self.level = LEADER_LEVEL
        for member in followers: member.join(self.group)

    def move(self, map):
        self.keep_group(map)
        self.is_behind = max(map_abs(self.way_to_leader(map))) > HURRY_DISTANCE
        super().move(map)

    def keep_group(self, map):
        """Leave a group that is too far away, and join another one when it is alone."""
        if max(map_abs(self.way_to_leader(map))) > LOST_DISTANCE: self.join(Group())
        if len(self.group.members) > 1: return
        near = [(max(abs(dx), abs(dy)), other.id, other) for dx, dy, other in self.others_within(map, self.sight)
                if len(other.group.members) < GROUP_SIZE]
        if near: self.join(min(near)[2].group)

    def roam(self, map):
        """Leaders swim away from other groups, or to a random tile. The others stay around their leader."""
        if self.leads():
            others = [found for found in self.others_within(map, self.territory) if found[2].group is not self.group and found[2].leads()]
            if not others or not self.swim_away_from(map, others): super().roam(map)
            return
        dx, dy = (int(distance) for distance in self.way_to_leader(map))
        if max(abs(dx), abs(dy)) > FOLLOW_DISTANCE + self.move_distance:
            if not self.swim_towards(map, dx, dy): super().roam(map)
            return
        around = random.choices(offsets_within(FOLLOW_DISTANCE), k=MOVE_TRIES)
        self.swim_to_first(map, [(dx + x, dy + y) for x, y in around])

    @staticmethod
    def starting_tiles(map):
        """Which tiles of a new world a group can start on, as an array of True and False."""
        return map.tile < cfg.beach

    @classmethod
    def populate(cls, map):
        """Scatter whole groups over a new world's sea."""
        sea = np.argwhere(map.tile < cfg.beach).tolist()
        starts = np.argwhere(cls.starting_tiles(map)).tolist() or sea
        for _ in range(max(1, round(len(sea) * cls.groups_per_1000 / 1000))):
            for spot in random.sample(starts, min(30, len(starts))):
                leader = cls(spot, hunger=random.randint(0, cls.full), level=LEADER_LEVEL)
                if leader.others_within(map, cls.territory // 2) or isinstance(map.add_entity(leader), int): continue
                for level in (3, 3, 2, 2, 2, 1):
                    # Spots on land or with something else on them are skipped
                    x, y = random.choice(offsets_within(FOLLOW_DISTANCE))
                    map.add_entity(cls((spot[0] + x, spot[1] + y), leader.group, hunger=random.randint(0, cls.full), level=level))
                break

    # ---- drawing ----

    def swim_speed(self):
        speed = super().swim_speed()
        return self.hunting_speed if speed == 1 and self.is_hunting() else speed


class Dolphin(GroupHunter):
    column = 6
    sprite_tiles = 0.6
    prey = (Fish,)
    # It prefers fish, and only eats shellfish after it couldn't find any for a minute
    floor_prey = SHELLFISH
    floor_patience = 0.25


class Stingray(GroupHunter):
    column = 11
    sprite_tiles = 0.5
    floor_prey = SHELLFISH
    # Shellfish are all that it eats, and they only live in some places, so it notices them from farther away
    sight = 14
    shallow_appeal = 8
    # For the same reason, it loses a level every 8 minutes while it is hungry, which is half as often as dolphins
    starving = -1440

    @staticmethod
    def starting_tiles(map):
        # Above shellfish in the sea, because groups that started far away from any starved
        grid = SessileOceanLife.habitat(map).grid
        return (map.tile < cfg.beach) & np.isin(grid, [index + 1 for index in SHELLFISH])


def map_abs(way):
    return abs(way[0]), abs(way[1])
