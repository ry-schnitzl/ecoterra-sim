from pygame.time import Clock
from pygame import Vector2

class SimulationData:
    def __init__(self):
        self.types = 2

        self.clock = Clock()
        self.running = False
        # How many ticks the simulation has run
        self.ticks = 0

    def tick(self, map):
        """How the game will update each tick"""
        map.tick_entities()
        self.ticks += 1