import numpy as np
from terrain_generation import TerrainGenerator
from pygame import Vector2
from terrain_generation import Simplex2D


class MapData:
    def __init__(self):
        self.dim = Vector2(140, 140)
        self.tile = np.zeros([140, 140], dtype=int)
        self.generator = TerrainGenerator(140, 140)
        self.is_generated = False
        self.chunk_size = 10
        self.chunk = []

    # functions that wrap world coordinates in integers
    def ix(self, x):
        return int(x + self.dim.x) % int(self.dim.x)
    def iy(self, y):
        return int(y + self.dim.y) % int(self.dim.y)
    def r(self, pt):
        return self.tile[self.ix(pt[0])][self.iy(pt[1])]

    def set_map_size(self, width, height, seed=None):
        self.dim = Vector2(width, height)
        self.tile = np.zeros([width, height], dtype=int)
        self.generator = TerrainGenerator(width, height, seed)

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