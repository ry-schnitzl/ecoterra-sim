"""A second window that charts the forests while the game runs.

The window runs in its own process, so drawing it never slows the game down. The game sends it a small summary every
few ticks through a queue: how many forests each biome has, and for each cell of a coarse grid over the map, how many
forests it has and which biome has the most of them. That grid becomes the density map.
"""
import bisect
import math
import multiprocessing
import queue

import numpy as np

import cfg
from entities.forest import FOREST_BIOMES, MAX_LEVEL, Forest

# The game sends a summary every this many ticks
SAMPLE_EVERY = 10
# The density map has at most this many cells across, each covering a square of tiles
DENSITY_CELLS = 100
# When the history gets longer than this, every other sample is dropped, so long runs keep their whole history
MAX_SAMPLES = 1000

WINDOW_SIZE = (820, 540)
FPS = 30

# Colors that aren't part of the loading bar's theme. Small text uses dark ink, because the theme's gold is too light
# to read at small sizes, and the plots have a near-white background so the colored lines stand out
LINE = (47, 122, 42)
INK = (50, 50, 60)
GRID = (184, 188, 199)
PLOT = (245, 246, 250)
TOOLTIP = (255, 255, 255)
TOOLTIP_BORDER = (150, 154, 165)
# The color of land with no forests on the density map. Cells fade from it to their biome's color as they fill up
EMPTY_LAND = (235, 232, 174)


def hex_color(code):
    return tuple(int(code[i:i + 2], 16) for i in (1, 3, 5))


# One color for each forest level, from level 1 to 5. Levels are ordered, so they run from light to dark green
LEVEL_COLORS = [hex_color(code) for code in ["#87b843", "#5c9f36", "#3a852d", "#256a27", "#134a1b"]]

# One color for each biome that can grow forests, in biome order, used by both the chart and the density map.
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
        self.cell = 1

    def send_world(self, map):
        """Send the parts of a newly generated map that don't change: where forests can grow."""
        tiles = np.asarray(map.tile)
        biomes = cfg.get_biome(tiles)
        valid = (biomes >= 0) & (biomes < FOREST_BIOMES)
        self.cell = max(1, math.ceil(max(tiles.shape) / DENSITY_CELLS))
        self.send(("world", self.cells(valid), cfg.biome_name[:FOREST_BIOMES]))

    def update(self, tick, map, force=False):
        """Send a summary of the forests every SAMPLE_EVERY ticks, or right away if force is set."""
        if tick % SAMPLE_EVERY and not force: return
        # The game keeps running without the stats window, so don't work out summaries that no one will see
        if not self.process.is_alive(): return
        grid = map.forest_grid
        counts = np.bincount(grid.ravel(), minlength=FOREST_BIOMES + 1)[1:FOREST_BIOMES + 1]
        # How many forests are at each level. Levels change inside the forests, so they are counted here
        levels = [0] * MAX_LEVEL
        for entity in map.entities.get(Forest.tick_chance, []):
            if isinstance(entity, Forest): levels[entity.level - 1] += 1
        # Count each biome's forests in every cell, then keep only the total and the biome with the most
        per_biome = np.stack([self.cells(grid == biome + 1) for biome in range(FOREST_BIOMES)], axis=2)
        totals = per_biome.sum(axis=2)
        dominant = per_biome.argmax(axis=2).astype(np.int8)
        self.send(("sample", tick, counts.tolist(), levels, totals, dominant))

    def cells(self, mask):
        """Count the True tiles of a mask in each cell of the density map."""
        w, h = mask.shape
        columns, rows = math.ceil(w / self.cell), math.ceil(h / self.cell)
        padded = np.zeros((columns * self.cell, rows * self.cell), dtype=np.int32)
        padded[:w, :h] = mask
        return padded.reshape(columns, self.cell, rows, self.cell).sum(axis=(1, 3))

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
    from pygame import Rect, draw, display, font, surfarray, transform

    pygame.init()
    screen = display.set_mode(WINDOW_SIZE)
    display.set_caption("Forest Population")
    clock = pygame.time.Clock()
    title_font = font.SysFont(theme["font"], 18, bold=True)
    hero_font = font.SysFont("Arial", 28, bold=True)
    label_font = font.SysFont("Arial", 12)
    small_font = font.SysFont("Arial", 11)

    tabs = ["Total Population", "By Biome", "By Level"]
    tab_rects = [Rect(12 + i * 172, 14, 168, 30) for i in range(len(tabs))]
    tab = 0
    chart_rect = Rect(12, 44, 520, 484)
    density_rect = Rect(544, 44, 264, 400)
    summary_rect = Rect(544, 452, 264, 76)

    names = []
    valid = None
    density = None
    dominant = None
    ticks, totals, biome_counts, level_counts = [], [], [], []

    header = theme_strip(theme, WINDOW_SIZE[0], 6)
    tab_strip = theme_strip(theme, 168, 4)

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
        top, _ = nice_scale(max(totals))
        plot_axes(plot, top)
        points = line_points(plot, totals, top)
        draw.lines(screen, LINE, False, points, 2)
        i = hovered_sample(plot, hover)
        if i is not None:
            draw.line(screen, INK, (points[i][0], plot.top), (points[i][0], plot.bottom))
            marker(points[i], LINE)
            tooltip([f"Tick {ticks[i]:,}", f"{totals[i]:,} forests"], points[i])

    def draw_series(title, labels, colors, history, columns, hover):
        """A line chart with one line per series, such as one per biome or per level, and a legend under it.
        history[sample][series] is the value of a series at that sample."""
        text(title, title_font, INK, (chart_rect.left + 14, chart_rect.top + 12))
        rows = math.ceil(len(labels) / columns)
        plot = Rect(chart_rect.left + 64, chart_rect.top + 50, chart_rect.width - 84, chart_rect.height - 94 - 18 * rows)
        top, _ = nice_scale(max(max(values) for values in history))
        plot_axes(plot, top)
        lines = [line_points(plot, [values[s] for values in history], top) for s in range(len(labels))]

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
            text(f"{history[-1][s]:,}", label_font, ink, (entry.right - 4, entry.top + 1), "right")

        if i is not None:
            x = lines[0][i][0]
            draw.line(screen, INK, (x, plot.top), (x, plot.bottom))
            if highlight is not None: marker(lines[highlight][i], colors[highlight])
            # Every series at that tick, largest first, with the highlighted one marked
            order = sorted(range(len(labels)), key=lambda s: -history[i][s])
            rows = [f"Tick {ticks[i]:,}"] + [(colors[s], f"{'> ' if s == highlight else ''}{labels[s]}: "
                                              f"{history[i][s]:,}") for s in order]
            tooltip(rows, (x, plot.centery))

    def draw_density():
        draw.rect(screen, theme["panel"], density_rect)
        text("Forest density", title_font, INK, (density_rect.left + 12, density_rect.top + 10))
        area = Rect(density_rect.left + 12, density_rect.top + 38, 240, 240)
        if valid is None or density is None: return
        # Each cell takes the color of its most common forest biome, faded towards bare land where there are fewer
        # forests. Any forest at all shows at least a quarter of the color, so lone forests can still be seen
        share = np.where(valid > 0, density / np.maximum(valid, 1), 0.0)
        strength = np.where(density > 0, 0.25 + 0.75 * np.clip(share, 0, 1), 0.0)[:, :, None]
        biome_colors = np.array(BIOME_COLORS, dtype=float)[dominant]
        colors = np.array(EMPTY_LAND, dtype=float) * (1 - strength) + biome_colors * strength
        colors[valid == 0] = theme["water"]
        image = surfarray.make_surface(colors.astype(np.uint8))
        # Keep the map's shape, scaled to fit the area
        scale = min(area.width / image.get_width(), area.height / image.get_height())
        size = (round(image.get_width() * scale), round(image.get_height() * scale))
        screen.blit(transform.scale(image, size), (area.centerx - size[0] / 2, area.centery - size[1] / 2))

        # The legend: what the fading means, then every biome's color
        y = area.bottom + 6
        text("Color: most common biome. Paler: fewer forests", small_font, INK, (area.left, y))
        swatch = Rect(area.left, y + 18, 9, 9)
        # The middle column holds Mediterranean, the longest name, so it is the widest
        column_x = [0, 72, 164]
        for b, name in enumerate(list(names) + ["No trees"]):
            column, row = b % 3, b // 3
            x = area.left + column_x[column]
            color = BIOME_COLORS[b] if b < len(names) else theme["water"]
            draw.rect(screen, color, (x, swatch.top + row * 15, 9, 9))
            text(name, small_font, INK, (x + 13, swatch.top + row * 15 - 2))

    def draw_summary():
        draw.rect(screen, theme["panel"], summary_rect)
        text(f"{totals[-1]:,}" if totals else "-", hero_font, INK, (summary_rect.left + 12, summary_rect.top + 8))
        text("forests", label_font, INK, (summary_rect.left + 12, summary_rect.top + 42))
        right = summary_rect.right - 12
        text(f"Tick {ticks[-1]:,}" if ticks else "Waiting for the world", label_font, INK, (right, summary_rect.top + 12), "right")
        if biome_counts:
            most = max(range(len(names)), key=lambda b: biome_counts[-1][b])
            text(f"Most: {names[most]}", label_font, INK, (right, summary_rect.top + 30), "right")
        text("Space in the game runs or pauses it", small_font, INK, (right, summary_rect.bottom - 18), "right")

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                return
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == pygame.BUTTON_LEFT:
                for i, rect in enumerate(tab_rects):
                    if rect.collidepoint(event.pos): tab = i

        # Take in everything the game has sent since the last frame
        while True:
            try: message = messages.get_nowait()
            except queue.Empty: break
            if message[0] == "world":
                _, valid, names = message
                ticks, totals, biome_counts, level_counts = [], [], [], []
            elif message[0] == "sample":
                _, tick, counts, levels, density, dominant = message
                if ticks and tick <= ticks[-1]: continue
                ticks.append(tick)
                totals.append(sum(counts))
                biome_counts.append(counts)
                level_counts.append(levels)
                if len(ticks) > MAX_SAMPLES:
                    ticks, totals, biome_counts, level_counts = ticks[::2], totals[::2], biome_counts[::2], level_counts[::2]

        screen.fill(theme["background"])
        screen.blit(header, (0, 0))
        for i, (name, rect) in enumerate(zip(tabs, tab_rects)):
            draw.rect(screen, theme["panel"] if i == tab else GRID, rect)
            if i == tab: screen.blit(tab_strip, rect.topleft)
            text(name, label_font, INK, (rect.centerx, rect.centery - 6), "center")
        text("Forest Census", title_font, theme["gold"], (WINDOW_SIZE[0] - 12, 18), "right")
        draw.rect(screen, theme["panel"], chart_rect)

        hover = pygame.mouse.get_pos() if pygame.mouse.get_focused() else None
        if len(ticks) < 2:
            text("Waiting for the simulation to run", title_font, INK, (chart_rect.centerx, chart_rect.centery - 10), "center")
        elif tab == 0: draw_total(hover)
        elif tab == 1: draw_series("Forests per biome", names, BIOME_COLORS, biome_counts, 3, hover)
        else: draw_series("Forests per level", [f"Level {level}" for level in range(1, MAX_LEVEL + 1)],
                          LEVEL_COLORS, level_counts, 3, hover)
        draw_density()
        draw_summary()

        display.update()
        clock.tick(FPS)
