import sys

import pygame
import cfg
from cfg import get_height
from cfg import get_biome

from diagnostic_window import DiagnosticWindow
from map import MapData
from graphics import GraphicData
from menu import StartMenu
from simulation import SimulationData
from stats_window import StatsWindow


# How many ticks a new world is simulated for before it is shown. The forests are already generated close to a stable
# population, so 0 is normally enough. More makes the game load slower
SETTLE_TICKS = 0
# A click that moves the mouse at most this many pixels selects a tile. Farther than that, it only drags the map
CLICK_DISTANCE = 4


class ModeData:
    def __init__(self, ups):
        self.ups = ups # simulation updates per second
        self.is_dragging = False
        # How far the mouse has moved since the button went down, in pixels
        self.drag_distance = 0
        self.is_playing = False
        self.drag_value = 0
        self.view = "biome"

class ImperialGame:


    def __init__(self, width, height, fps, ups):
        pygame.init()

        self.mode = ModeData(ups)
        self.map = MapData()
        self.sim = SimulationData()
        self.graphics = GraphicData(width, height, self.get_window_focus, ups / fps)
        # The window that charts the forests. It opens once the world is generated, if it was chosen in the start menu.
        # While it is None, no data is gathered for it
        self.open_stats = False
        self.stats = None
        # The window with the details of one tile, which works the same way. It shows the selected tile, or the one that was
        # last under the mouse while none is selected
        self.open_diagnostics = False
        self.diagnostics = None
        self.selected_tile = None
        self.pointed_tile = None

    def use_standard_settings(self):
        self.graphics.use_color_scheme_biomes()
        self.map.set_map_size(400, 400)

    def show_start_menu(self):
        """Let the player choose the options for the game. Closing the window here closes the game."""
        menu = StartMenu(self.graphics)
        if not menu.run():
            pygame.quit()
            sys.exit()
        self.open_stats = menu.open_stats
        self.open_diagnostics = menu.open_diagnostics

    def generate_new_world(self):
        self.map.generate_world(self.graphics)
        self.map.populate_world(self.graphics)
        self.map.settle_world(self.graphics, SETTLE_TICKS)

        if self.open_stats:
            self.stats = StatsWindow(self.graphics.theme())
            self.stats.send_world(self.map)
            self.stats.update(self.sim.ticks, self.map, force=True)
        if self.open_diagnostics: self.diagnostics = DiagnosticWindow(self.graphics.theme())

    def update_diagnostics(self):
        """Send the diagnostic window the details of the tile it shows."""
        if not self.diagnostics: return
        if not self.diagnostics.is_open():
            # The player closed it, so there is nothing left to select tiles for
            self.diagnostics = self.selected_tile = None
            return
        if pygame.mouse.get_focused(): self.pointed_tile = self.graphics.hovered_tile()
        tile = self.selected_tile or self.pointed_tile
        if tile: self.diagnostics.update(pygame.time.get_ticks(), self.map, tile, self.selected_tile is not None)

    def select_tile(self):
        """Select the tile under the mouse for the diagnostic window, or let go of it if it already was selected."""
        if not self.diagnostics: return
        x, y = self.graphics.hovered_tile()
        tile = self.map.ix(x), self.map.iy(y)
        self.selected_tile = None if tile == self.selected_tile else tile

    def draw(self):
        self.graphics.draw_regions(self, self.map)
        if not self.map.is_generated: self.graphics.screen.fill(cfg.SKY_BLUE)
        else:
            self.graphics.draw_highlight()
            if self.selected_tile: self.graphics.draw_selection(self.map, self.selected_tile)
            self.graphics.draw_entities(self.map)

        self.graphics.draw_mouse_info(self.map)

    def run(self):
        self.sim.running = True
        while self.sim.running:
            self.event_handler()
            self.sim.clock.tick(self.mode.ups)
            self.graphics.elapsed_frames += 1
            while self.graphics.elapsed_frames > self.graphics.frames_per_tick:
                self.graphics.elapsed_frames -= self.graphics.frames_per_tick
                if self.mode.is_playing:
                    self.sim.tick(self.map)
                    if self.stats: self.stats.update(self.sim.ticks, self.map)
            self.update_diagnostics()
            self.draw()

            pygame.display.update()
        pygame.quit()

    # Only get the window focus, no other events
    def get_window_focus(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.sim.running = False
                pygame.quit()
                sys.exit()

    # Go through all the events picked up by pygame
    def event_handler(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.sim.running = False
                pygame.quit()
                sys.exit()

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_SPACE:
                    self.mode.is_playing = not self.mode.is_playing

                if event.key == pygame.K_v:
                    if self.mode.view == "biome":
                        self.mode.view = "topography"
                        self.graphics.region_prepared = False
                    elif self.mode.view == "topography":
                        self.mode.view = "biome"
                        self.graphics.region_prepared = False



            if event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == pygame.BUTTON_LEFT:
                    self.mode.is_dragging = True
                    self.mode.drag_distance = 0
            #     if event.button == pygame.BUTTON_MIDDLE:
            #
            #     if event.button == pygame.BUTTON_RIGHT:
            #
            if event.type == pygame.MOUSEBUTTONUP:
                if event.button == pygame.BUTTON_LEFT and self.mode.drag_distance <= CLICK_DISTANCE: self.select_tile()
                self.mode.is_dragging = False
            #
            if event.type == pygame.MOUSEMOTION:
                if self.mode.is_dragging:
                    self.mode.drag_distance += abs(event.rel[0]) + abs(event.rel[1])
                    self.graphics.view_translate(event.rel)
            #     if self.mode.is_dragging and pygame.mouse.get_pressed()[0]:
            #         if not self.mode.is_playing:
            #             cell = self.get_cell_from_pixel(event.pos)
            #             self.map.cell[cell.x, cell.y] = self.mode.drag_value
            # if event.type == pygame.MOUSEWHEEL:
            if event.type == pygame.MOUSEWHEEL:
                scroll = max(-9, event.y)
                if (scroll > 0 or self.graphics.scale >= self.graphics.allowed_scale_range[0]) and (scroll < 0 or self.graphics.scale <= self.graphics.allowed_scale_range[1]):
                    self.graphics.view_rescale(pygame.mouse.get_pos(), event.y)