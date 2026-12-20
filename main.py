import math
import random

from game import ImperialGame

if __name__ == '__main__':
    sim = ImperialGame(700, 700, 60, 60)

    sim.use_color_scheme_biomes()
    sim.set_map_size(1000, 1000)
    sim.generate_world()
    sim.run()