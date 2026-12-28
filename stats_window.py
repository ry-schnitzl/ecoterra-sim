"""A second window that charts the populations of forests, fish, algae and sea floor life while the game runs.

The window runs in its own process, so drawing it never slows the game down. The game sends it a small summary every
few ticks through a queue: how many forests each biome and level has, and how many there are of each kind of fish,
color of algae and species on the sea floor.
"""
import bisect
import math
import multiprocessing
import queue
from collections import Counter

import numpy as np

import cfg
from entities.algae import COLORS as ALGAE_COLORS, Algae
from entities.fish import KINDS as FISH_KINDS, Fish
from entities.forest import FOREST_BIOMES, MAX_LEVEL, Forest
from entities.sessile_ocean_life import SPECIES, SessileOceanLife

# The game sends a summary every this many ticks
SAMPLE_EVERY = 10
# When the history gets longer than this, every other sample is dropped, so long runs keep their whole history
MAX_SAMPLES = 1000

WINDOW_SIZE = (544, 580)
FPS = 30

# Colors that aren't part of the loading bar's theme. Small text uses dark ink, because the theme's gold is too light
# to read at small sizes, and the plots have a near-white background so the colored lines stand out
LINE = (47, 122, 42)
INK = (50, 50, 60)
GRID = (184, 188, 199)
PLOT = (245, 246, 250)
TOOLTIP = (255, 255, 255)
TOOLTIP_BORDER = (150, 154, 165)


def hex_color(code):
    return tuple(int(code[i:i + 2], 16) for i in (1, 3, 5))


# One color for each forest level, from level 1 to 5. Levels are ordered, so they run from light to dark green
LEVEL_COLORS = [hex_color(code) for code in ["#87b843", "#5c9f36", "#3a852d", "#256a27", "#134a1b"]]

# One color for each biome that can grow forests, in biome order, used by the chart.
# They are picked so that biomes next to each other in the legend are easy to tell apart, including with color
# blindness, but 13 colors are too many for every pair to be: some lines, such as Rainforest and Thornforest, can
# look alike. Hovering highlights a single biome and lists every biome by name, so no line has to be told by color alone
BIOME_COLORS = [hex_color(code) for code in [
    "#6a4ce2",  # Generic: violet
    "#d99400",  # Desert: gold
    "#8a4f17",  # Scrubland: brown
    "#00897a",  # Montane: teal
    "#ee7fac",  # Mediterranean: pink
    "#6f7d00",  # Steppe: olive
    "#257de0",  # Tundra: blue
    "#f47230",  # Savannah: orange
    "#c0282e",  # Thornforest: red
    "#1757ac",  # Taiga: navy
    "#00b894",  # Tropics: aqua
    "#008a17",  # Rainforest: green
    "#a1307e",  # Deciduous: plum
]]
assert len(BIOME_COLORS) == FOREST_BIOMES, "Every biome that can grow forests needs a color"

# One color for each kind of fish, color of algae and species on the sea floor, in the order of their lists. The totals of fish
# and algae are drawn with INK. There are too many species for every pair to look different, so related ones have similar colors and hovering
# tells them apart
FISH_COLORS = [hex_color(code) for code in ["#257de0", "#f47230", "#00897a", "#8a4f17", "#a1307e"]]
ALGAE_LINE_COLORS = [hex_color(code) for code in ["#d9363c", "#1f7a2a", "#8b5fbf"]]
FLOOR_COLORS = [hex_color(code) for code in [
    "#9a9da8", "#7d6a5c", "#3b3f4c",  # Shellfish: grays
    "#87b843", "#3a852d", "#134a1b",  # Sea grass: greens
    "#257de0",  # Garden eel: blue
    "#c0282e", "#ee7fac", "#a1307e",  # Coral: reds
    "#6a4ce2",  # Sea anemone: violet
    "#f47230", "#e59a9a", "#d99400",  # Sponges: warm colors
    "#a8a020", "#00897a", "#8a4f17",  # Kelp: gold, green and brown
]]
assert len(FISH_COLORS) == len(FISH_KINDS), "Every kind of fish needs a color"
assert len(ALGAE_LINE_COLORS) == len(ALGAE_COLORS), "Every color of algae needs a color"
assert len(FLOOR_COLORS) == len(SPECIES), "Every species on the sea floor needs a color"


class StatsWindow:
    """The game's side of the stats window: starts it and sends it summaries of the map."""

    def __init__(self, theme):
        """theme: the colors and font of the loading bar, from GraphicData.theme()."""
        self.queue = multiprocessing.Queue(maxsize=64)
        # Python normally waits when the game exits until everything in the queue has been received. Once the stats
        # window is closed no one receives it, so the game would never finish closing. Unsent summaries can be lost
        self.queue.cancel_join_thread()
        self.process = multiprocessing.Process(target=run_window, args=(self.queue, theme), daemon=True)
        self.process.start()

    def send_world(self, map):
        """Tell the window that a new world was generated, so that it starts over, and the names of the biomes."""
        self.send(("world", cfg.biome_name[:FOREST_BIOMES]))

    def update(self, tick, map, force=False):
        """Send a summary of the populations every SAMPLE_EVERY ticks, or right away if force is set."""
        if tick % SAMPLE_EVERY and not force: return
        # The game keeps running without the stats window, so don't work out summaries that no one will see
        if not self.process.is_alive(): return
        grid = map.forest_grid
        # How many forests are at each level. Levels change inside the forests, so they are counted here
        found = Counter([entity.level for entity in map.entities.get(Forest.tick_chance, []) if isinstance(entity, Forest)])
        levels = [found[level] for level in range(1, MAX_LEVEL + 1)]
        # The grid has the number of the forest's biome + 1 on each tile, and 0 where there is none
        biomes = np.bincount(grid[grid > 0] - 1, minlength=FOREST_BIOMES)
        fish = [0] * len(FISH_KINDS)
        for entity in map.entities.get(Fish.tick_chance, []):
            if isinstance(entity, Fish): fish[entity.index] += 1
        # algae_grid has the color and level of each algae as one number, and 0 where there are none
        algae = np.bincount((map.algae_grid[map.algae_grid > 0] - 1) // Algae.max_level, minlength=len(ALGAE_COLORS))
        # The grid of sea floor life has the number of the species + 1 on each tile
        floor_grid = SessileOceanLife.habitat(map).grid
        floor = np.bincount(floor_grid[floor_grid > 0] - 1, minlength=len(SPECIES))
        populations = {"biomes": biomes.tolist(), "levels": levels, "fish": fish, "algae": algae.tolist(),
                       "floor": floor.tolist()}
        self.send(("sample", tick, populations))

    def send(self, message):
        # If the window was closed there is no one to send to, and if it is behind, it can skip a summary
        if not self.process.is_alive(): return
        try: self.queue.put_nowait(message)
        except queue.Full: pass


def theme_strip(theme, width, height):
    """The loading bar's diagonal color bands, drawn the same way as GraphicData.create_loading_bar_cache."""
    from pygame import Surface, draw
    colors = theme["bar_colors"]
    strip = Surface((width, height))
    strip.fill(colors[0])
    for i in range(1, len(colors)):
        start_x = (i - 0.5) / (len(colors) + 1) * width
        draw.polygon(strip, colors[i], ((start_x, height), (start_x + height, 0), (width, 0), (width, height)))
    return strip


def run_window(messages, theme):
    """The stats window's own loop. Runs in a separate process until its window is closed."""
    import pygame
    from pygame import Rect, draw, display, font

    pygame.init()
    screen = display.set_mode(WINDOW_SIZE)
    display.set_caption("Life Census")
    clock = pygame.time.Clock()
    title_font = font.SysFont(theme["font"], 18, bold=True)
    hero_font = font.SysFont("Arial", 28, bold=True)
    label_font = font.SysFont("Arial", 12)
    small_font = font.SysFont("Arial", 11)

    # The charts to choose from in the drop-down menu. Its list opens under the menu, over the chart
    charts = ["Total forests", "Forests per biome", "Forests per level", "Fish", "Algae", "Sea floor life"]
    menu_rect = Rect(12, 12, 200, 26)
    option_rects = [Rect(menu_rect.left, menu_rect.bottom + i * 26, menu_rect.width, 26) for i in range(len(charts))]
    chart = 0
    menu_open = False
    chart_rect = Rect(12, 44, 520, 440)
    summary_rect = Rect(12, 492, 520, 76)

    names = []
    # The tick of each sample, and for each group in it, how many there were of each of its series at that sample
    ticks = []
    history = {group: [] for group in ("biomes", "levels", "fish", "algae", "floor")}
    fish_names = ["All fish"] + [kind.name for kind in FISH_KINDS]
    algae_names = ["All algae"] + [f"{color} algae" for color in ALGAE_COLORS]
    floor_names = [species.name.replace("_", " ").capitalize() for species in SPECIES]

    header = theme_strip(theme, WINDOW_SIZE[0], 6)

    def text(string, font_, color, position, align="left"):
        image = font_.render(string, True, color)
        x, y = position
        if align == "right": x -= image.get_width()
        elif align == "center": x -= image.get_width() / 2
        screen.blit(image, (x, y))
        return image.get_width()

    def fade(color, amount):
        """Mix a color towards the plot background, so lines that aren't highlighted step back."""
        return tuple(round(c * (1 - amount) + p * amount) for c, p in zip(color, PLOT))

    def nice_scale(highest):
        """A round top for an axis and the step between its gridlines, such as 0 to 1500 in steps of 500."""
        rough = max(highest, 1) / 4
        magnitude = 10 ** math.floor(math.log10(rough))
        step = next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= rough)
        step = max(1, int(step))
        return max(step, math.ceil(highest / step) * step), step

    def plot_axes(plot, top):
        """Draw the plot's background, gridlines and axis labels."""
        draw.rect(screen, PLOT, plot.inflate(8, 8))
        _, step = nice_scale(top)
        for value in range(0, top + 1, step):
            y = plot.bottom - value / top * plot.height
            draw.line(screen, GRID, (plot.left, y), (plot.right, y))
            text(f"{value:,}", label_font, INK, (plot.left - 10, y - 7), "right")
        for i in range(5):
            tick = ticks[0] + (ticks[-1] - ticks[0]) * i / 4
            x = plot.left + plot.width * i / 4
            text(f"{round(tick):,}", label_font, INK, (x, plot.bottom + 8), ["left", "center", "center", "center", "right"][i])

    def line_points(plot, values, top):
        span = max(ticks[-1] - ticks[0], 1)
        return [(plot.left + (tick - ticks[0]) / span * plot.width, plot.bottom - value / top * plot.height)
                for tick, value in zip(ticks, values)]

    def hovered_sample(plot, hover):
        """The index of the sample closest to the mouse along the time axis, or None if the mouse isn't on the plot."""
        if hover is None or not plot.inflate(0, 8).collidepoint(hover): return None
        span = max(ticks[-1] - ticks[0], 1)
        tick = ticks[0] + (hover[0] - plot.left) / plot.width * span
        i = bisect.bisect_left(ticks, tick)
        if i > 0 and (i == len(ticks) or tick - ticks[i - 1] < ticks[i] - tick): i -= 1
        return i

    def marker(point, color):
        draw.circle(screen, PLOT, point, 6)
        draw.circle(screen, color, point, 4)

    def tooltip(lines, anchor):
        """A box of text lines beside a point. A line can be (color, text) to show a color swatch before it."""
        lines = [line if isinstance(line, tuple) else (None, line) for line in lines]
        width = max(label_font.size(line)[0] + (14 if color else 0) for color, line in lines) + 12
        height = 16 * len(lines) + 8
        box = Rect(anchor[0] + 12, anchor[1] - height // 2, width, height)
        if box.right > chart_rect.right: box.right = anchor[0] - 12
        box.clamp_ip(chart_rect)
        draw.rect(screen, TOOLTIP, box, border_radius=4)
        draw.rect(screen, TOOLTIP_BORDER, box, 1, border_radius=4)
        for i, (color, line) in enumerate(lines):
            x, y = box.left + 6, box.top + 4 + 16 * i
            if color:
                draw.rect(screen, color, (x, y + 3, 10, 10))
                x += 14
            text(line, label_font, INK, (x, y))

    def draw_total(hover):
        text("Total forests", title_font, INK, (chart_rect.left + 14, chart_rect.top + 12))
        plot = Rect(chart_rect.left + 64, chart_rect.top + 50, chart_rect.width - 84, chart_rect.height - 86)
        totals = [sum(counts) for counts in history["biomes"]]
        top, _ = nice_scale(max(totals))
        plot_axes(plot, top)
        points = line_points(plot, totals, top)
        draw.lines(screen, LINE, False, points, 2)
        i = hovered_sample(plot, hover)
        if i is not None:
            draw.line(screen, INK, (points[i][0], plot.top), (points[i][0], plot.bottom))
            marker(points[i], LINE)
            tooltip([f"Tick {ticks[i]:,}", f"{totals[i]:,} forests"], points[i])

    def draw_series(title, labels, colors, samples, columns, hover):
        """A line chart with one line per series, such as one per biome or per level, and a legend under it.
        samples[sample][series] is the value of a series at that sample."""
        text(title, title_font, INK, (chart_rect.left + 14, chart_rect.top + 12))
        rows = math.ceil(len(labels) / columns)
        plot = Rect(chart_rect.left + 64, chart_rect.top + 50, chart_rect.width - 84, chart_rect.height - 94 - 18 * rows)
        top, _ = nice_scale(max(max(values) for values in samples))
        plot_axes(plot, top)
        lines = [line_points(plot, [values[s] for values in samples], top) for s in range(len(labels))]

        # The legend under the plot, with each series' latest value
        width = (chart_rect.width - 28) // columns
        legend = [Rect(chart_rect.left + 14 + (s % columns) * width, plot.bottom + 32 + (s // columns) * 18, width - 16, 16)
                  for s in range(len(labels))]

        # Pick the series to highlight: the legend entry under the mouse, or on the plot, the line closest to it
        i = hovered_sample(plot, hover)
        highlight = next((s for s, entry in enumerate(legend) if hover and entry.collidepoint(hover)), None)
        if highlight is None and i is not None:
            highlight = min(range(len(labels)), key=lambda s: abs(lines[s][i][1] - hover[1]))

        for s, points in enumerate(lines):
            if s == highlight: continue
            color = fade(colors[s], 0.7) if highlight is not None else colors[s]
            draw.lines(screen, color, False, points, 1 if highlight is not None else 2)
        if highlight is not None:
            draw.lines(screen, colors[highlight], False, lines[highlight], 3)

        for s, (label, entry) in enumerate(zip(labels, legend)):
            color = colors[s] if highlight in (None, s) else fade(colors[s], 0.7)
            draw.line(screen, color, (entry.left, entry.centery), (entry.left + 14, entry.centery), 3)
            ink = INK if highlight in (None, s) else fade(INK, 0.6)
            text(label, label_font, ink, (entry.left + 20, entry.top + 1))
            text(f"{samples[-1][s]:,}", label_font, ink, (entry.right - 4, entry.top + 1), "right")

        if i is not None:
            x = lines[0][i][0]
            draw.line(screen, INK, (x, plot.top), (x, plot.bottom))
            if highlight is not None: marker(lines[highlight][i], colors[highlight])
            # Every series at that tick, largest first, with the highlighted one marked
            order = sorted(range(len(labels)), key=lambda s: -samples[i][s])
            rows = [f"Tick {ticks[i]:,}"] + [(colors[s], f"{'> ' if s == highlight else ''}{labels[s]}: "
                                              f"{samples[i][s]:,}") for s in order]
            tooltip(rows, (x, plot.centery))

    def draw_menu(mouse):
        """The drop-down menu, and its list if it is open. This goes on top of everything else."""
        over = mouse is not None and menu_rect.collidepoint(mouse)
        draw.rect(screen, theme["panel"], menu_rect)
        draw.rect(screen, theme["gold"] if over or menu_open else INK, menu_rect, 2)
        text(charts[chart], label_font, INK, (menu_rect.left + 10, menu_rect.centery - 7))
        # An arrow that points down, or up while the list is open
        x, y, tip = menu_rect.right - 16, menu_rect.centery, -3 if menu_open else 3
        draw.polygon(screen, INK, ((x - 5, y - tip), (x + 5, y - tip), (x, y + tip)))
        if not menu_open: return
        for i, (name, rect) in enumerate(zip(charts, option_rects)):
            draw.rect(screen, GRID if mouse is not None and rect.collidepoint(mouse) else TOOLTIP, rect)
            # The chart that is shown now has a mark in front of it
            if i == chart: draw.rect(screen, theme["gold"], (rect.left, rect.top, 4, rect.height))
            text(name, label_font, INK, (rect.left + 10, rect.centery - 7))
        draw.rect(screen, INK, option_rects[0].unionall(option_rects[1:]), 1)

    def draw_summary():
        draw.rect(screen, theme["panel"], summary_rect)
        latest = {group: sum(samples[-1]) if samples else None for group, samples in history.items()}
        text("-" if latest["biomes"] is None else f"{latest['biomes']:,}", hero_font, INK, (summary_rect.left + 12, summary_rect.top + 8))
        text("forests", label_font, INK, (summary_rect.left + 12, summary_rect.top + 42))
        right = summary_rect.right - 12
        text(f"Tick {ticks[-1]:,}" if ticks else "Waiting for the world", label_font, INK, (right, summary_rect.top + 12), "right")
        if history["biomes"]:
            most = max(range(len(names)), key=lambda b: history["biomes"][-1][b])
            text(f"Most: {names[most]}", label_font, INK, (right, summary_rect.top + 30), "right")
        for i, (group, label) in enumerate((("fish", "fish"), ("algae", "algae"), ("floor", "sea floor"))):
            x = summary_rect.left + 112 + i * 84
            text("-" if latest[group] is None else f"{latest[group]:,}", title_font, INK, (x, summary_rect.top + 17))
            text(label, label_font, INK, (x, summary_rect.top + 42))
        text("Space in the game runs or pauses it", small_font, INK, (right, summary_rect.bottom - 18), "right")

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                return
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == pygame.BUTTON_LEFT:
                # A click anywhere closes the list, and one on an option also picks it
                if menu_open: chart = next((i for i, rect in enumerate(option_rects) if rect.collidepoint(event.pos)), chart)
                menu_open = not menu_open and menu_rect.collidepoint(event.pos)
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE: menu_open = False

        # Take in everything the game has sent since the last frame
        while True:
            try: message = messages.get_nowait()
            except queue.Empty: break
            if message[0] == "world":
                _, names = message
                ticks = []
                history = {group: [] for group in history}
            elif message[0] == "sample":
                _, tick, populations = message
                if ticks and tick <= ticks[-1]: continue
                ticks.append(tick)
                for group in history: history[group].append(populations[group])
                if len(ticks) > MAX_SAMPLES:
                    ticks = ticks[::2]
                    history = {group: samples[::2] for group, samples in history.items()}

        screen.fill(theme["background"])
        screen.blit(header, (0, 0))
        text("Life Census", title_font, theme["gold"], (WINDOW_SIZE[0] - 12, 16), "right")
        draw.rect(screen, theme["panel"], chart_rect)

        mouse = pygame.mouse.get_pos() if pygame.mouse.get_focused() else None
        # The chart doesn't react to the mouse while the list is in front of it
        hover = None if menu_open else mouse
        if len(ticks) < 2:
            text("Waiting for the simulation to run", title_font, INK, (chart_rect.centerx, chart_rect.centery - 10), "center")
        elif chart == 0: draw_total(hover)
        elif chart == 1: draw_series("Forests per biome", names, BIOME_COLORS, history["biomes"], 3, hover)
        elif chart == 2: draw_series("Forests per level", [f"Level {level}" for level in range(1, MAX_LEVEL + 1)],
                                   LEVEL_COLORS, history["levels"], 3, hover)
        elif chart == 3: draw_series("Schools of fish", fish_names, [INK] + FISH_COLORS,
                                   [[sum(counts)] + counts for counts in history["fish"]], 3, hover)
        elif chart == 4: draw_series("Algae", algae_names, [INK] + ALGAE_LINE_COLORS,
                                   [[sum(counts)] + counts for counts in history["algae"]], 2, hover)
        else: draw_series("Sea floor life", floor_names, FLOOR_COLORS, history["floor"], 3, hover)
        draw_summary()
        draw_menu(mouse)

        display.update()
        clock.tick(FPS)
