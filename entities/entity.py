import math
from typing import NamedTuple

from pygame import Vector2, time

# How long something still counts as being attacked after it was last hurt, in milliseconds
ATTACKED_TIME = 2500


class Detail(NamedTuple):
    """One line about an entity or a tile in the diagnostic window."""
    label: str
    value: str
    # How full the bar under it is, from 0 to 1, or None for no bar
    share: float | None = None

    @staticmethod
    def count(label, amount, full):
        """A counter that something happens at the end of. full is inf if it never does."""
        if not math.isfinite(full): return Detail(label, "Never")
        return Detail(label, f"{amount} of {math.ceil(full)}", amount / full)


class Entity:
    """Anything that lives on the map. Entities are stored in the map's chunks, so call map.add_entity to place one."""
    next_id = 0
    # The chance that the entity is updated on each simulation tick. Entities that only change now and then use a
    # lower chance instead of rolling for it in tick, so that the map can skip them without looking at each one
    tick_chance = 1.0
    # Whether it moves between tiles. Moving entities are in their own layer, see MovingEntity
    is_moving = False
    # Whether it is on the map now. The map keeps this up to date
    on_map = False
    # How many tiles away from its position its images can reach
    draw_margin = 2
    # How much health it has when it isn't hurt. With less than this, a health bar is drawn above it
    max_health = 100

    # When it was last hurt, or None if it never was
    attacked_at = None

    def __init__(self, position, health=None):
        """health: how much it has left, or None for all of its max_health."""
        self.position = Vector2(position)
        self.health = self.max_health if health is None else health
        # The counter is on the class, so that every entity gets a different id
        self.id = Entity.next_id
        Entity.next_id += 1

    def description(self):
        """What the entity is, for showing to the player. Entities with more to tell override this."""
        return type(self).__name__

    def details(self, map):
        """What the diagnostic window shows about the entity, as a list of Details. Entities with more to tell add theirs."""
        return [Detail("ID", str(self.id)), Detail.count("Health", self.health, self.max_health)]

    def is_valid_location(self, map):
        """Whether the entity is allowed to be where it is on the map. map.add_entity refuses entities where this is
        False. Entities that can only live in some places override this."""
        return True

    def overlaps(self, other):
        """Whether the entity can't share the map with another entity. Only one entity that moves and one that
        doesn't fit on a tile.
        map.add_entity refuses entities that overlap one already there. Only entities in the same chunk are checked."""
        mine, others = self.position, other.position
        return (self.is_moving == other.is_moving
                and int(mine.x) == int(others.x) and int(mine.y) == int(others.y))

    def on_add(self, map):
        """Called by map.add_entity once the entity is on the map, for entities that keep extra records there."""
        pass

    def on_remove(self, map):
        """Called by map.remove_entity once the entity is off the map."""
        pass

    def on_move(self, map, old):
        """Called by map.move_entity once the entity is on its new tile. old is the (x, y) of the tile it left."""
        pass

    def tick(self, map):
        """How the entity updates. It is called on a tick_chance share of the simulation ticks, picked at random.
        Entities that change over time override this."""
        pass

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

    def images(self, graphics, offset=Vector2(0, 0)):
        """The images to draw for the entity, as a list of (base, image, position). base is how far down the screen the
        image belongs: images with a lower base are drawn in front.
        position is the pixel of the image's top left corner. Entities that can be seen override this.

        offset: added to the entity's position before drawing. The map wraps around, so the same entity can be
            drawn one map width or height away from its stored position."""
        return []

    def health_bar_spot(self, graphics, offset, images):
        """The pixel that its health bar is drawn above: the middle of its tile, at the top of the tile or of its images,
        whichever is higher. offset and images are what it was drawn with."""
        x, y = self.screen_position(graphics, offset)
        return x + graphics.scale / 2, min(y, min(position[1] for _, _, position in images))

    def screen_position(self, graphics, offset=Vector2(0, 0)):
        """The pixel on the screen where the entity's position is, with the offset added."""
        return (self.position + offset - graphics.origin) * graphics.scale
