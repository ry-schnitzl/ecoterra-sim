from pygame.time import Clock
from pygame import Vector2

class SimulationData:
    def __init__(self):
        self.types = 2

        self.clock = Clock()
        self.running = False

    def tick(self):
        """How the game will update each tick"""