import math
import random

import numpy as np

import cfg
from entities.forest import Forest
from terrain_generation import TerrainGenerator
from pygame import Vector2
from terrain_generation import Simplex2D
from cfg import *


# What map.add_entity returns instead of the entity when it can't be added
ADD_INVALID_LOCATION = 1  # The entity isn't allowed to be there, such as a forest in the sea
ADD_OCCUPIED = 2  # Another entity is already in the way, such as a forest on the same tile


class MapData:
    def __init__(self):
        self.dim = Vector2(140, 140)
        self.tile = np.zeros([140, 140], dtype=int)
        self.generator = TerrainGenerator(140, 140)
        self.is_generated = False
        # Entities are kept in square chunks of tiles, so the ones in an area can be found without checking them all.
        # chunk[x][y] is the list of entities in that chunk. For updating, entities holds all of them,
        # sorted into lists by their tick_chance
        self.chunk_size = 10
        self.chunk = []
        self.entities = {}
        self.create_chunks()

    # functions that wrap world coordinates in integers
    def ix(self, x):
        return int(x + self.dim.x) % int(self.dim.x)
    def iy(self, y):
        return int(y + self.dim.y) % int(self.dim.y)
    def r(self, pt):
        return self.tile[self.ix(pt[0])][self.iy(pt[1])]

    def get_height(self, x, y):
        return get_height(self.tile[self.ix(x)][self.iy(y)])

    def get_biome(self, x, y):
        return get_biome(self.tile[self.ix(x)][self.iy(y)])

    def set_map_size(self, width, height, seed=None):
        self.dim = Vector2(width, height)
        self.tile = np.zeros([width, height], dtype=int)
        self.generator = TerrainGenerator(width, height, seed)
        self.create_chunks()

    def create_chunks(self):
        """Create empty chunks covering the whole map. The last row and column are smaller if the map size isn't a
        multiple of the chunk size. Any entities already on the map are removed."""
        columns = math.ceil(self.dim.x / self.chunk_size)
        rows = math.ceil(self.dim.y / self.chunk_size)
        self.chunk = [[[] for _ in range(rows)] for _ in range(columns)]
        self.entities = {}
        # The biome number + 1 of the forest on each tile, or 0 where there is none. It makes counting forests fast
        self.forest_grid = np.zeros((int(self.dim.x), int(self.dim.y)), dtype=np.int8)

    def get_chunk(self, pos):
        """The list of entities in the chunk that holds a position, wrapping around the map."""
        return self.chunk[self.ix(pos[0]) // self.chunk_size][self.iy(pos[1]) // self.chunk_size]

    def add_entity(self, entity):
        """Put an entity, such as a forest, into the chunk its position is in.
        Its position is wrapped first, so that it is always inside the map.

        Returns the entity, or one of the ADD_ error numbers if it isn't allowed there or another entity is in the way."""
        entity.position.x = self.ix(entity.position.x) + entity.position.x % 1
        entity.position.y = self.iy(entity.position.y) + entity.position.y % 1
        if not entity.is_valid_location(self): return ADD_INVALID_LOCATION
        chunk = self.get_chunk(entity.position)
        if any(entity.overlaps(other) for other in chunk): return ADD_OCCUPIED
        chunk.append(entity)
        self.entities.setdefault(entity.tick_chance, []).append(entity)
        if isinstance(entity, Forest): self.forest_grid[int(entity.position.x), int(entity.position.y)] = entity.biome + 1
        return entity

    def remove_entity(self, entity):
        """Take an entity off the map."""
        self.get_chunk(entity.position).remove(entity)
        self.entities[entity.tick_chance].remove(entity)
        if isinstance(entity, Forest): self.forest_grid[int(entity.position.x), int(entity.position.y)] = 0

    def all_entities(self):
        """Every entity on the map."""
        return [entity for group in self.entities.values() for entity in group]

    def tick_entities(self):
        """Update the entities for one tick. Each entity is updated with a chance of its tick_chance.

        Instead of rolling for every entity, one draw decides how many entities of each tick_chance are updated, and
        that many are picked at random. Each entity has the same chance as if it had rolled for itself, but the ones
        that aren't updated are never looked at, which keeps big maps fast.
        Entities added during the update, such as newly spread forests, wait until the next tick."""
        for chance, group in list(self.entities.items()):
            if chance >= 1: chosen = group[:]
            else: chosen = random.sample(group, random.binomialvariate(len(group), chance))
            for entity in chosen:
                entity.tick(self)

    def entities_in_area(self, left, top, right, bottom):
        """Find the entities in the chunks that overlap an area of tiles, which may reach past the edges of the map.

        Yields (entity, offset) pairs, where offset is how far the entity has to be moved to be inside the area.
        Because the map wraps around, it is a multiple of the map's width and height, and the same entity can be
        found more than once if the area is bigger than the map."""
        def chunk_spans(low, high, size):
            """The (chunk index, offset) of every chunk along one axis that overlaps low to high."""
            spans = []
            for wrap in range(math.floor(low / size), math.floor(high / size) + 1):
                start = max(low - wrap * size, 0)
                end = min(high - wrap * size, size - 1)
                for index in range(int(start) // self.chunk_size, int(end) // self.chunk_size + 1):
                    spans.append((index, wrap * size))
            return spans

        rows = chunk_spans(top, bottom, int(self.dim.y))
        for column, offset_x in chunk_spans(left, right, int(self.dim.x)):
            for row, offset_y in rows:
                for entity in self.chunk[column][row]:
                    yield entity, Vector2(offset_x, offset_y)

    def populate_world(self, count):
        for i in range(count):
            x = random.randint(0, int(self.dim.x) - 1)
            y = random.randint(0, int(self.dim.y) - 1)
            if Forest.is_valid_biome(self.get_biome(x,y)) and Forest.is_valid_height(self.get_height(x,y)):
                self.add_entity(Forest(Vector2(x, y), self.get_biome(x, y)))

    def generate_world(self, graphics):
        self.generator.loading_bar = lambda completed: graphics.update_with_loading_bar(completed)

        # Create the plate map first
        plate_map = np.zeros([(int)(self.dim.x), (int)(self.dim.y)], dtype=int)
        self.generator.lines(plate_map, 8, granularity=10000, noise=Simplex2D(0.6, 2, 5, 0.18, 6))
        graphics.set_message("Forging World Plates . . .")
        plates = self.generator.plates(plate_map, min_size=500)
        land_plates = self.generator.random_land_plates(plates, 0.23)

        # Generate the main continents
        graphics.set_message("Raising the Foundations of the Earth . . .")
        self.generator.continental(self.tile, plate_map, land_plates, 95)

        # Create the tectonic map, and add tectonic effects to the continental map
        tectonic_map = np.zeros([(int)(self.dim.x), (int)(self.dim.y)], dtype=int)
        graphics.set_message("Analyzing Tectonic Activity . . .")
        self.generator.tectonics(tectonic_map, plate_map)
        graphics.set_message("Materializing Mountain Ranges . . .")
        self.generator.apply_tectonic_effects(self.tile, tectonic_map, 0, 95)
        # self.map.tile = tectonic_map

        # Add volcanoes along the plate boundaries
        graphics.set_message("Awakening Slumbering Volcanoes . . .")
        volcanoes = self.generator.generate_volcanoes(self.tile, tectonic_map, 0, 95)

        # Generate two waves of rivers
        graphics.set_message("Spawning River Systems . . .")
        self.generator.river_candidate(self.tile, min_flow=70, widen_flow=500)

        # Lava comes after the rivers, because rivers would treat the lava as water that they can flow into
        graphics.set_message("Unleashing Lava . . .")
        self.generator.generate_lava_flows(self.tile, volcanoes)

        # Generate the biome distribution
        graphics.set_message("Populating the Biosphere . . .")
        self.generator.generate_biomes(self.tile)

        self.is_generated = True
