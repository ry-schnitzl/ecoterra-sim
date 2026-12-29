import math
import random
from collections import Counter, defaultdict

import numpy as np

import cfg
from entities.algae import Algae
from entities.dolphin import Dolphin, Stingray
from entities.fish import Fish
from entities.forest import Forest
from entities.jellyfish import Jellyfish
from entities.rock import Rock
from entities.sessile_ocean_life import SessileOceanLife
from entities.shark import Alligator, Shark
from entities.whale import Whale
from terrain_generation import TerrainGenerator
from pygame import Vector2
from terrain_generation import Simplex2D
from cfg import *


# What map.add_entity returns instead of the entity when it can't be added
ADD_INVALID_LOCATION = 1  # The entity isn't allowed to be there, such as a forest in the sea
ADD_OCCUPIED = 2  # Another entity is already in the way, since only one that moves and one that doesn't fit on a tile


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
        # Records that forests keep up to date as they are added and removed, so they can be counted quickly.
        # forest_grid holds the biome number + 1 of the forest on each tile, or 0 where there is none, and
        # forests_nearby holds how many forests are in the square around each tile that forests check for crowding
        self.forest_grid = np.zeros((int(self.dim.x), int(self.dim.y)), dtype=np.int8)
        self.forests_nearby = np.zeros((int(self.dim.x), int(self.dim.y)), dtype=np.int32)
        # Which tiles have an entity on them that doesn't move
        self.occupied = np.zeros((int(self.dim.x), int(self.dim.y)), dtype=bool)
        # The moving entity on each (x, y) that has one, and the color and level of the algae on each tile as one number, or 0
        # where there are none, so that they can be found quickly
        self.moving = {}
        # The moving entities of each class, such as Fish. These are the keys of a dictionary, which keeps them in order and can
        # remove any of them quickly
        self.moving_by_type = defaultdict(dict)
        # How many ticks the map has been updated for, and which moving entities want to move on which later tick
        self.ticks = 0
        self.moves = {}
        # How many entities of each class, such as Forest or Fish, were added and removed since the world was populated
        self.births = Counter()
        self.deaths = Counter()
        self.algae_grid = np.zeros((int(self.dim.x), int(self.dim.y)), dtype=np.int8)
        # How many algae, and how many level 3 algae, are in the square around each tile that algae check for crowding
        self.algae_nearby = np.zeros((int(self.dim.x), int(self.dim.y)), dtype=np.int16)
        self.algae_leaders_nearby = np.zeros((int(self.dim.x), int(self.dim.y)), dtype=np.int16)
        # Which tiles have rocks, so that nothing else is put there
        self.rock_grid = np.zeros((int(self.dim.x), int(self.dim.y)), dtype=bool)
        # Which tiles forests can grow on, how many of those are in the circle around each tile, and how far each tile
        # is from the nearest river and ocean tile. The terrain is generated after the chunks are made, so forests work these out
        # the first time they need them
        self.forest_growable = None
        self.forest_room = None
        self.river_distance = None
        self.ocean_distance = None
        # The density at which forests stop being planted on each tile, from the biome of its land and the water around it
        self.crowded_density = None
        # The same kinds of records for ocean life, which also makes them the first time it needs them
        self.ocean_habitat = None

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
        tile = int(entity.position.x), int(entity.position.y)
        if entity.is_moving:
            self.moving[tile] = entity
            self.moving_by_type[type(entity)][entity] = None
        else: self.occupied[tile] = True
        entity.on_map = True
        group = self.entities.setdefault(entity.tick_chance, [])
        # Remember where the entity is in its group, so it can be removed without searching for it
        entity.group_index = len(group)
        group.append(entity)
        entity.on_add(self)
        self.births[type(entity)] += 1
        return entity

    def remove_entity(self, entity):
        """Take an entity off the map."""
        self.get_chunk(entity.position).remove(entity)
        tile = int(entity.position.x), int(entity.position.y)
        if entity.is_moving:
            del self.moving[tile]
            del self.moving_by_type[type(entity)][entity]
        else: self.occupied[tile] = False
        entity.on_map = False
        # Move the last entity of the group into the removed one's place, which is much faster than shifting the
        # whole list. The order of a group doesn't matter, because entities are picked from it at random
        group = self.entities[entity.tick_chance]
        last = group.pop()
        if last is not entity:
            group[entity.group_index] = last
            last.group_index = entity.group_index
        entity.on_remove(self)
        self.deaths[type(entity)] += 1

    def move_entity(self, entity, x, y):
        """Move an entity that can move to another tile, which may be past the edges of the map. Returns False and leaves it
        where it is if it isn't allowed there or another moving entity is in the way."""
        old, new = (int(entity.position.x), int(entity.position.y)), (self.ix(x), self.iy(y))
        if new in self.moving: return False
        old_chunk = self.get_chunk(old)
        entity.position = Vector2(new)
        if not entity.is_valid_location(self):
            entity.position = Vector2(old)
            return False
        new_chunk = self.get_chunk(new)
        if new_chunk is not old_chunk:
            old_chunk.remove(entity)
            new_chunk.append(entity)
        del self.moving[old]
        self.moving[new] = entity
        entity.on_move(self, old)
        return True

    def moving_on_tile(self, x, y):
        """The moving entity on a tile, which may be past the edges of the map, or None."""
        return self.moving.get((self.ix(x), self.iy(y)))

    def all_entities(self):
        """Every entity on the map."""
        return [entity for group in self.entities.values() for entity in group]

    def tick_entities(self):
        """Update the entities for one tick. Each entity is updated with a chance of its tick_chance.

        Instead of rolling for every entity, one draw decides how many entities of each tick_chance are updated, and
        that many are picked at random. Each entity has the same chance as if it had rolled for itself, but the ones
        that aren't updated are never looked at, which keeps big maps fast.
        Entities added during the update, such as newly spread forests, wait until the next tick."""
        self.ticks += 1
        for entity in self.moves.pop(self.ticks, ()):
            # Leave out the ones that were removed or that changed their mind about when to move
            if entity.on_map and entity.next_move == self.ticks: entity.start_move(self)
        for chance, group in list(self.entities.items()):
            if chance >= 1: chosen = group[:]
            else: chosen = random.sample(group, random.binomialvariate(len(group), chance))
            for entity in chosen:
                # Another entity may have removed it earlier in this tick, such as a fish that ate it
                if entity.on_map: entity.tick(self)

    def entities_on_tile(self, x, y):
        """Every entity on a tile, which may be past the edges of the map."""
        x, y = self.ix(x), self.iy(y)
        return [entity for entity in self.get_chunk((x, y)) if int(entity.position.x) == x and int(entity.position.y) == y]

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

    def populate_world(self, graphics, generations=2):
        """Fill a new world with rocks, forests, ocean life, algae and fish. The forests are already close to how they end up after a
        long simulation: clumped together, denser along rivers, sparser along the ocean, and a mix of ages.

        After the rocks, forests are planted on the tiles they can grow on, in a random order, each with the planting chance of
        its tile. Then random forests spread or die until they have been replaced a number of times, as often as they
        would in the simulation, but without waiting for them to age. Last, each gets a random moment of life.

        generations: how many times the forests are replaced. More brings them closer to a long simulation, but takes
            longer."""
        # Rocks come first, because forests and ocean life can't live on the tiles that rocks take up
        graphics.set_message("Scattering Rocks . . .")
        Rock.populate(self)
        graphics.update_with_loading_bar(1)

        graphics.set_message("Growing Ancient Forests . . .")
        Forest.prepare_map(self)
        tiles = np.argwhere(self.forest_growable).tolist()
        random.shuffle(tiles)
        for x, y in tiles:
            if random.random() < Forest.planting_chance(self, x, y):
                self.add_entity(Forest((x, y), self.get_biome(x, y)))

        # Every forest here is in this one list, which add_entity and remove_entity keep up to date
        forests = self.entities.get(Forest.tick_chance, [])
        lives = {biome: Forest.sample_lives(biome) for biome in {forest.biome for forest in forests}}
        # A forest tries to spread some number of times in its life and dies once, so this share of the events are deaths
        death_chance = {biome: 1 / (1 + spreads) for biome, (moments, spreads) in lives.items()}
        # Enough events for as many deaths as there are forests, for each generation
        events = int(generations * sum(1 / death_chance[forest.biome] for forest in forests))
        for event in range(events):
            if event % 5000 == 0: graphics.update_with_loading_bar(event / events)
            if not forests: break
            forest = random.choice(forests)
            if random.random() < death_chance[forest.biome]: self.remove_entity(forest)
            else: forest.spread(self)

        for forest in forests:
            forest.level, forest.age, forest.lifetime, forest.spread_age = random.choice(lives[forest.biome][0])
        graphics.update_with_loading_bar(1)

        graphics.set_message("Seeding the Sea Floor . . .")
        SessileOceanLife.populate(self, graphics)

        graphics.set_message("Releasing the Fish . . .")
        # The big ones come first, because algae and fish take up many of the tiles
        for kind in (Whale, Dolphin, Stingray, Shark, Alligator, Jellyfish, Algae, Fish): kind.populate(self)
        # Life that the world starts with wasn't born
        self.births.clear()
        self.deaths.clear()
        graphics.update_with_loading_bar(1)

    def settle_world(self, graphics, ticks):
        """Run the simulation for a number of ticks behind the loading bar, before the world is shown.

        populate_world already starts the forests close to a settled population, so this is only needed when something
        it leaves out matters, such as rivers or the ocean changing how fast forests age."""
        if ticks <= 0: return
        graphics.set_message("Growing Ancient Forests . . .")
        for tick in range(ticks):
            # Updating the loading bar also keeps the window responding, but it's too slow to do every tick
            if tick % 250 == 0: graphics.update_with_loading_bar(tick / ticks)
            self.tick_entities()
        graphics.update_with_loading_bar(1)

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
