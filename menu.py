"""The menu shown in the game's window before the world is generated."""
import pygame
from pygame import Rect, draw
from pygame.font import SysFont

import cfg

INK = (50, 50, 60)
FPS = 60


class StartMenu:
    """Lets the player choose which extra windows to open, then start generating the world."""

    def __init__(self, graphics):
        self.graphics = graphics
        self.open_stats = False
        self.open_diagnostics = False

        width, height = graphics.screen.get_size()
        self.panel = Rect(0, 0, 440, 290)
        self.panel.center = (width // 2, height // 2)
        # The whole rows can be clicked, not only the boxes
        self.stats_row = Rect(self.panel.left + 40, self.panel.top + 95, self.panel.width - 80, 40)
        self.diagnostics_row = self.stats_row.move(0, 40)
        self.start_button = Rect(self.panel.left + 40, self.panel.bottom - 80, self.panel.width - 80, 50)

        self.title_font = SysFont("Felix Titling", 34, bold=True)
        self.button_font = SysFont("Felix Titling", 20, bold=True)
        self.label_font = SysFont("Arial", 18)
        self.hint_font = SysFont("Arial", 12)

    def run(self):
        """Show the menu until the player starts the game. Returns False if they close the window instead."""
        clock = pygame.time.Clock()
        while True:
            for event in pygame.event.get():
                if event.type == pygame.QUIT: return False
                if event.type == pygame.KEYDOWN:
                    if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER): return self.start()
                    if event.key == pygame.K_s: self.open_stats = not self.open_stats
                    if event.key == pygame.K_d: self.open_diagnostics = not self.open_diagnostics
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == pygame.BUTTON_LEFT:
                    if self.stats_row.collidepoint(event.pos): self.open_stats = not self.open_stats
                    if self.diagnostics_row.collidepoint(event.pos): self.open_diagnostics = not self.open_diagnostics
                    if self.start_button.collidepoint(event.pos): return self.start()
            self.draw(pygame.mouse.get_pos())
            pygame.display.update()
            clock.tick(FPS)

    def start(self):
        """Clear the menu off the screen, so that only the loading bar is on it during generation."""
        self.graphics.screen.fill(cfg.SKY_BLUE)
        pygame.display.update()
        return True

    def draw(self, mouse_pos):
        screen = self.graphics.screen
        screen.fill(cfg.SKY_BLUE)
        draw.rect(screen, cfg.LIGHT_GRAY, self.panel)

        title = self.title_font.render("Ecoterra", True, cfg.GOLD)
        screen.blit(title, title.get_rect(center=(self.panel.centerx, self.panel.top + 50)))

        self.draw_checkbox(self.stats_row, "Open the stats window", self.open_stats, mouse_pos)
        self.draw_checkbox(self.diagnostics_row, "Open the diagnostic window", self.open_diagnostics, mouse_pos)

        # The button is the full loading bar, with a border while the mouse is over it
        screen.blit(pygame.transform.scale(self.graphics.loading_bar, self.start_button.size), self.start_button)
        if self.start_button.collidepoint(mouse_pos): draw.rect(screen, cfg.GOLD, self.start_button, 3)
        start = self.button_font.render("Generate World", True, cfg.WHITE)
        shadow = self.button_font.render("Generate World", True, INK)
        place = start.get_rect(center=self.start_button.center)
        screen.blit(shadow, place.move(1, 1))
        screen.blit(start, place)

        hint = self.hint_font.render("S: stats window     D: diagnostic window     Enter: generate", True, INK)
        screen.blit(hint, hint.get_rect(center=(self.panel.centerx, self.panel.bottom - 15)))

    def draw_checkbox(self, row, text, checked, mouse_pos):
        """Draw a row with a box, which is outlined in gold while the mouse is over the row, and a label."""
        screen = self.graphics.screen
        box = Rect(row.left, 0, 22, 22)
        box.centery = row.centery
        draw.rect(screen, cfg.WHITE, box)
        draw.rect(screen, cfg.GOLD if row.collidepoint(mouse_pos) else INK, box, 2)
        if checked:
            draw.lines(screen, INK, False, ((box.left + 5, box.centery), (box.left + 9, box.bottom - 6),
                                            (box.right - 5, box.top + 6)), 3)
        label = self.label_font.render(text, True, INK)
        screen.blit(label, label.get_rect(midleft=(box.right + 12, box.centery)))
