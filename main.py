import math
import random

from game import ImperialGame

if __name__ == '__main__':
    sim = ImperialGame(700, 700, 60, 60)

    sim.use_standard_settings()
    sim.show_start_menu()
    sim.generate_new_world()
    sim.run()