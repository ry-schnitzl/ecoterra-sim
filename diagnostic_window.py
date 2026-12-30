"""A second window that shows everything about one tile while the game runs: the tile itself, what lives or lies on it, and
what moves over it, each in its own column.

It runs in its own process like the stats window, so drawing it never slows the game down. The game sends it the details of
the selected tile, or of the tile under the mouse while none is selected. What each entity shows is up to its details."""
import math
import multiprocessing
import queue

import cfg
from entities.algae import CROWDED_COUNT, NEARBY_DISTANCE, algae_nearby
from entities.entity import Detail
from entities.forest import Forest
from stats_window import GRID, INK, PLOT, theme_strip

# The shortest time between two updates, in milliseconds
UPDATE_EVERY = 100
WINDOW_SIZE = (640, 440)
FPS = 30
# The headings of the columns, and what the ones for entities say when there are none
COLUMNS = ["Tile", "Non-moving", "Moving"]
NOTHING = [None, "Nothing grows or lies here", "Nothing is moving here"]
BAR = (47, 122, 42)

# The lowest height of each kind of land and sea
TERRAIN = [(cfg.basal, "Deep sea"), (cfg.shallows, "Shallows"), (cfg.tides, "Tides"), (cfg.beach, "Beach"),
           (cfg.lowlands, "Lowlands"), (cfg.plains, "Plains"), (cfg.mountains, "Mountains"), (cfg.snow_caps, "Snow caps")]


def tile_details(map, x, y):
    """The name of a tile's biome and a list of Details about the tile."""
    value = int(map.r((x, y)))
    height = int(cfg.get_height(value))
    details = [Detail("Position", f"{x}, {y}"),
               Detail("Terrain", next(name for lowest, name in reversed(TERRAIN) if height >= lowest)),
               Detail("Height", str(height))]
    if value < cfg.beach:
        nearby = len(algae_nearby(map, x, y, NEARBY_DISTANCE))
        details += [Detail("Depth", str(cfg.beach - height)),
                    Detail(f"Algae within {NEARBY_DISTANCE}", f"{nearby} (crowded at {CROWDED_COUNT})")]
    elif map.forest_room is not None:
        # The map only works out how far the water is where it is close enough to matter to forests
        for name, distances in (("River", map.river_distance), ("Ocean", map.ocean_distance)):
            distance = float(distances[x, y])
            details.append(Detail(f"{name} distance", f"{distance:.1f} tiles" if math.isfinite(distance) else "Far"))
        if map.forest_growable[x, y]:
            share = map.forests_nearby[x, y] / max(map.forest_room[x, y], 1)
            details += [Detail("Forest density", f"{share:.0%} of {map.crowded_density[x, y]:.0%}"),
                        Detail("Forest can root", f"{Forest.planting_chance(map, x, y):.0%} chance")]
        else: details.append(Detail("Forests", "Can't grow here"))
    return cfg.biome_name[cfg.get_biome(value)], details


class DiagnosticWindow:
    """The game's side of the diagnostic window: starts it and sends it the details of a tile."""

    def __init__(self, theme):
        """theme: the colors and font of the loading bar, from GraphicData.theme()."""
        self.queue = multiprocessing.Queue(maxsize=8)
        # The same as in StatsWindow: don't wait for unsent details when the game closes
        self.queue.cancel_join_thread()
        self.process = multiprocessing.Process(target=run_window, args=(self.queue, theme), daemon=True)
        self.process.start()
        self.sent = None
        self.sent_at = -UPDATE_EVERY

    def is_open(self):
        return self.process.is_alive()

    def update(self, now, map, tile, selected):
        """Send the details of a tile if they changed. now is the time in milliseconds, and selected is whether the player
        selected the tile, instead of only pointing at it."""
        if now - self.sent_at < UPDATE_EVERY or not self.is_open(): return
        x, y = map.ix(tile[0]), map.iy(tile[1])
        columns = [[tile_details(map, x, y)], [], []]
        for entity in map.entities_on_tile(x, y):
            columns[2 if entity.is_moving else 1].append((entity.description(), entity.details(map)))
        message = selected, columns
        self.sent_at = now
        if message == self.sent: return
        try: self.queue.put_nowait(message)
        # It is behind, so try again with the next update
        except queue.Full: return
        self.sent = message


def run_window(messages, theme):
    """The diagnostic window's own loop. Runs in a separate process until its window is closed."""
    import pygame
    from pygame import Rect, display, draw, font

    pygame.init()
    screen = display.set_mode(WINDOW_SIZE)
    display.set_caption("Tile Diagnostics")
    clock = pygame.time.Clock()
    title_font = font.SysFont(theme["font"], 18, bold=True)
    name_font = font.SysFont("Arial", 15, bold=True)
    label_font = font.SysFont("Arial", 13)

    gap = 10
    width = (WINDOW_SIZE[0] - gap * (len(COLUMNS) + 1)) // len(COLUMNS)
    panels = [Rect(gap + i * (width + gap), 48, width, WINDOW_SIZE[1] - 60) for i in range(len(COLUMNS))]
    header = theme_strip(theme, WINDOW_SIZE[0], 6)
    panel_strip = theme_strip(theme, width, 4)
    selected, columns = False, None

    def text(string, font_, color, position, align="left"):
        image = font_.render(string, True, color)
        x, y = position
        if align == "right": x -= image.get_width()
        screen.blit(image, (x, y))

    def draw_entry(panel, y, name, details):
        """Write a name with its details under it, starting at y. Returns where the next one can start."""
        left, right = panel.left + 10, panel.right - 10
        text(name, name_font, INK, (left, y))
        y += 26
        for label, value, share in details:
            text(label, label_font, INK, (left, y))
            text(value, label_font, INK, (right, y), "right")
            y += 18
            if share is not None:
                bar = Rect(left, y, right - left, 5)
                draw.rect(screen, PLOT, bar)
                draw.rect(screen, BAR, (left, y, round(bar.width * max(0, min(share, 1))), bar.height))
                y += 9
            draw.line(screen, GRID, (left, y + 1), (right, y + 1))
            y += 6
        return y + 12

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                return
        # Only the latest details matter
        while True:
            try: selected, columns = messages.get_nowait()
            except queue.Empty: break

        screen.fill(theme["background"])
        screen.blit(header, (0, 0))
        text("Tile Diagnostics", title_font, theme["gold"], (gap, 17))
        if columns is None: hint = "Point at a tile in the game, or click one to select it"
        elif selected: hint = "Selected tile. Click it again to let go of it"
        else: hint = "Tile under the mouse. Click a tile to select it"
        text(hint, label_font, INK, (WINDOW_SIZE[0] - gap, 19), "right")
        for i, panel in enumerate(panels):
            draw.rect(screen, theme["panel"], panel)
            screen.blit(panel_strip, panel.topleft)
            text(COLUMNS[i], title_font, INK, (panel.left + 10, panel.top + 14))
            if columns is None: continue
            y = panel.top + 46
            for name, details in columns[i]: y = draw_entry(panel, y, name, details)
            if not columns[i]: text(NOTHING[i], label_font, INK, (panel.left + 10, y))

        display.update()
        clock.tick(FPS)
