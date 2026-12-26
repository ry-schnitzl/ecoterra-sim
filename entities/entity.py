from pygame import Vector2


class Entity:
    """Anything that lives on the map. Entities are stored in the map's chunks, so call map.add_entity to place one."""
    next_id = 0
    # The chance that the entity is updated on each simulation tick. Entities that only change now and then use a
    # lower chance instead of rolling for it in tick, so that the map can skip them without looking at each one
    tick_chance = 1.0

    def __init__(self, position, health=100):
        self.position = Vector2(position)
        self.health = health
        # The counter is on the class, so that every entity gets a different id
        self.id = Entity.next_id
        Entity.next_id += 1

    def description(self):
        """What the entity is, for showing to the player. Entities with more to tell override this."""
        return type(self).__name__

    def is_valid_location(self, map):
        """Whether the entity is allowed to be where it is on the map. map.add_entity refuses entities where this is
        False. Entities that can only live in some places override this."""
        return True

    def overlaps(self, other):
        """Whether the entity can't share the map with another entity. Only one entity of any type fits on a tile.
        map.add_entity refuses entities that overlap one already there. Only entities in the same chunk are checked."""
        mine, others = self.position, other.position
        return int(mine.x) == int(others.x) and int(mine.y) == int(others.y)

    def on_add(self, map):
        """Called by map.add_entity once the entity is on the map, for entities that keep extra records there."""
        pass

    def on_remove(self, map):
        """Called by map.remove_entity once the entity is off the map."""
        pass

    def tick(self, map):
        """How the entity updates. It is called on a tick_chance share of the simulation ticks, picked at random.
        Entities that change over time override this."""
        pass

    def images(self, graphics, offset=Vector2(0, 0)):
        """The images to draw for the entity, as a list of (base, image, position). base is how far down the screen the
        image belongs: images with a lower base are drawn in front.
        position is the pixel of the image's top left corner. Entities that can be seen override this.

        offset: added to the entity's position before drawing. The map wraps around, so the same entity can be
            drawn one map width or height away from its stored position."""
        return []

    def screen_position(self, graphics, offset=Vector2(0, 0)):
        """The pixel on the screen where the entity's position is, with the offset added."""
        return (self.position + offset - graphics.origin) * graphics.scale
