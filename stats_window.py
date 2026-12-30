"""A second window with the stats of everything that lives while the game runs.

One menu picks the stat: population, population by type or level, births and deaths, or tiles taken up. Another picks which
kinds of life to show it for. Only sea floor life is split into types, such as coral and kelp. They all share one graph. Their numbers are very different, so it has a logarithmic scale
unless that is turned off. Scrolling zooms in on a part of the time, or on a part of the values over the axis or with Shift.

The window runs in its own process, so drawing it never slows the game down. The game sends it a small summary every
few ticks through a queue, with the numbers behind all the stats.
"""
import bisect
import math
import multiprocessing
import queue
from collections import Counter
from dataclasses import dataclass

import numpy as np

import cfg
from entities.algae import Algae
from entities.dolphin import Dolphin, Stingray
from entities.fish import Fish
from entities.forest import MAX_LEVEL as FOREST_LEVELS, Forest
from entities.jellyfish import Jellyfish
from entities.sessile_ocean_life import MAX_LEVEL as FLOOR_LEVELS, SPECIES, SPECIES_INDEX, SessileOceanLife
from entities.shark import Alligator, Shark
from entities.whale import Whale

# The game sends a summary every this many ticks
SAMPLE_EVERY = 10
# When the history gets longer than this, every other sample is dropped, and later samples are kept half as often. That way,
# long runs keep their whole history, evenly spread
MAX_SAMPLES = 1000
# Births and deaths are charted per minute, averaged over the last RATE_TIME ticks, which are 5 minutes. A shorter time would
# make the lines jump up and down
TICKS_PER_MINUTE = 3600
RATE_TIME = 5 * TICKS_PER_MINUTE

WINDOW_SIZE = (600, 440)
# The window can be made smaller or bigger, but the graph needs at least this much room
MIN_SIZE = (520, 370)
FPS = 30

# Colors that aren't part of the loading bar's theme. Small text uses dark ink, because the theme's gold is too light
# to read at small sizes, and the plots have a near-white background so the colored lines stand out
INK = (50, 50, 60)
GRID = (184, 188, 199)
PLOT = (245, 246, 250)
TOOLTIP = (255, 255, 255)
TOOLTIP_BORDER = (150, 154, 165)


def hex_color(code):
    return tuple(int(code[i:i + 2], 16) for i in (1, 3, 5))


def shades(color, count):
    """A color from light to dark, for the levels of a kind of life."""
    mixed = []
    for i in range(count):
        # From halfway to white, to almost halfway to black
        amount = 0.5 - 0.95 * i / (count - 1)
        mixed.append(tuple(round(c + (255 - c) * amount if amount > 0 else c * (1 + amount)) for c in color))
    return mixed


# The types that the species on the sea floor are grouped into: the name, the color of the line, and the species. There are too many
# types for every pair to look different with color blindness, but neighbors in the legend always look different, and hovering
# names every line
FLOOR_TYPES = [
    ("Shellfish", hex_color("#0a9aa8"), ["white_clam", "brown_oyster", "black_mussel"]),
    ("Grasses", hex_color("#7f9f1a"), ["light_sea_grass", "green_sea_grass", "dark_sea_grass"]),
    ("Kelp", hex_color("#8a4f17"), ["gold_kelp", "green_kelp", "brown_kelp"]),
    ("Coral", hex_color("#e8559a"), ["red_coral", "brain_coral", "table_coral"]),
    ("Anemone", hex_color("#8560f0"), ["sea_anemone"]),
    ("Eel", hex_color("#1f4a9f"), ["garden_eel"]),
    ("Sponge", hex_color("#e07a10"), ["orange_sponge", "pink_sponge", "yellow_sponge"]),
]
assert sorted(name for *_, names in FLOOR_TYPES for name in names) == sorted(species.name for species in SPECIES), \
    "Every species on the sea floor needs to be in one type"
# The indexes in SPECIES of the species of each type
FLOOR_TYPE_SPECIES = [[SPECIES_INDEX[name] for name in names] for *_, names in FLOOR_TYPES]
# The lines of the types on the sea floor are dashed, to tell them apart from the totals of the other kinds of life. These are the
# lengths in pixels of a dash and the gap after it
FLOOR_DASHES = (9, 3)
# Births are solid lines and deaths are dashed, in the color of the kind of life
DEATH_DASHES = (5, 4)


@dataclass(frozen=True)
class Life:
    """A kind of life that the window has stats for."""
    key: str
    name: str
    # The class of its entities
    type: type
    # One color for each level. Levels are ordered, so they run from light to dark
    level_colors: list
    # The color of its total
    color: tuple


# The colors of the totals are picked so that every pair is easy to tell apart, including with color blindness
LIFE = [
    Life("forests", "Forests", Forest,
         [hex_color(code) for code in ["#87b843", "#5c9f36", "#3a852d", "#256a27", "#134a1b"]], hex_color("#00702a")),
    Life("fish", "Fish", Fish,
         [hex_color(code) for code in ["#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]], hex_color("#3987e5")),
    Life("algae", "Algae", Algae,
         [hex_color(code) for code in ["#b08fd8", "#8053b5", "#4c2680"]], hex_color("#8a2f9e")),
    Life("floor", "Sea floor life", SessileOceanLife,
         [hex_color(code) for code in ["#dd8a4e", "#b35a1c", "#74360a"]], hex_color("#e07a10")),
]
LIFE += [Life(kind.__name__.lower(), name, kind, shades(hex_color(code), kind.max_level), hex_color(code)) for kind, name, code in [
    (Shark, "Sharks", "#174465"), (Alligator, "Alligators", "#33cf7b"), (Dolphin, "Dolphins", "#3a29e9"),
    (Stingray, "Stingrays", "#ca9dca"), (Whale, "Whales", "#78001b"), (Jellyfish, "Jellyfish", "#ff0891")]]
for life in LIFE:
    levels = {Forest: FOREST_LEVELS, SessileOceanLife: FLOOR_LEVELS}.get(life.type) or life.type.max_level
    assert len(life.level_colors) == levels, f"Every level of {life.name} needs a color"
# The first option of the menu with the kinds of life, which checks or unchecks all of them
EVERYTHING = "Everything"


@dataclass(frozen=True)
class Series:
    """A line in the graph."""
    life: Life
    # Its name in the legend, under the name of the kind of life
    label: str
    # Its name where the kind of life isn't shown
    full_name: str
    color: tuple
    dashes: tuple | None
    # Its value at every sample
    values: list


def type_series(life, values):
    """The lines of a kind of life with one for each of its types. values[sample][type] is the value of a type at that sample."""
    lines = [list(line) for line in zip(*values)]
    if life.type is not SessileOceanLife: return [Series(life, life.name, life.name, life.color, None, lines[0])]
    return [Series(life, name, name, color, FLOOR_DASHES, line) for (name, color, _), line in zip(FLOOR_TYPES, lines)]


# The stats to choose from in the first menu
STATS = POPULATION, BY_TYPE, BY_LEVEL, CHANGES, TILES = [
    "Population", "Population by type", "Population by level", "Births and deaths", "Tiles taken up"]


def available_tiles(map):
    """How many tiles of the map each type of each kind of life could live on. For the types on the sea floor, those are the tiles
    that suit at least one of their species. Tiles with rocks don't count for forests and sea floor life. Everything that moves can
    be anywhere in the sea, and shares it, since only one of them fits on a tile."""
    growable = map.forest_growable
    sea = int((map.tile < cfg.beach).sum())
    habitable = SessileOceanLife.habitat(map).quality > 0
    return {**{life.key: [sea] for life in LIFE},
            "forests": [0 if growable is None else int(np.count_nonzero(growable))],
            "floor": [int(habitable[species].any(axis=0).sum()) for species in FLOOR_TYPE_SPECIES]}


def summarize(map):
    """The numbers behind the stats, as lists for each kind of life:
    types: how many there are of each type. Only sea floor life has more than one. Everything takes up one tile, so this is also
        how many tiles they take up.
    levels: how many there are of each level.
    changes: how many were born and died since the world was populated."""
    # Levels change inside the entities, so they are counted there
    counts = Counter((type(entity), entity.level) for group in map.entities.values() for entity in group)
    # The grid has the number of the species + 1 on each tile, and 0 where there is nothing
    floor = SessileOceanLife.habitat(map).grid
    species = np.bincount(floor[floor > 0] - 1, minlength=len(SPECIES))
    summary = {}
    for life in LIFE:
        levels = [counts[life.type, level] for level in range(1, len(life.level_colors) + 1)]
        types = [int(species[indexes].sum()) for indexes in FLOOR_TYPE_SPECIES] if life.key == "floor" else [sum(levels)]
        summary[life.key] = {"types": types, "levels": levels, "changes": [map.births[life.type], map.deaths[life.type]]}
    return summary


def rates_per_minute(ticks, totals):
    """How much totals went up per minute over the RATE_TIME before each sample.
    totals[sample][series] is the total of a series since the start of the world, at the tick of that sample."""
    rates = []
    for i, tick in enumerate(ticks):
        start = max(bisect.bisect_right(ticks, tick - RATE_TIME) - 1, 0)
        # In the first minute, one birth would count as many per minute, so it is averaged over at least a minute
        minutes = max(tick - ticks[start], TICKS_PER_MINUTE) / TICKS_PER_MINUTE
        rates.append([round((now - before) / minutes, 1) for now, before in zip(totals[i], totals[start])])
    return rates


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
        """Tell the window that a new world was generated, so that it starts over, and how many tiles each kind of life could
        live on. The terrain and its rocks don't change, so those are only counted here."""
        self.send(("world", available_tiles(map)))

    def update(self, tick, map, force=False):
        """Send a summary of the populations every SAMPLE_EVERY ticks, or right away if force is set."""
        if tick % SAMPLE_EVERY and not force: return
        # The game keeps running without the stats window, so don't work out summaries that no one will see
        if not self.process.is_alive(): return
        self.send(("sample", tick, summarize(map)))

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


def nice_step(span, smallest):
    """A round step between gridlines, to get about 4 of them in span. smallest: the smallest difference between two values."""
    rough = max(span / 4, smallest)
    magnitude = 10 ** math.floor(math.log10(rough))
    return next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= rough * 0.999)


def to_scale(value, log, unit):
    """Where a value is on the axis. The logarithmic scale is of the number of units + 1, because the logarithm of 0 doesn't
    exist. unit: the size of value that the logarithmic scale starts to spread out at."""
    return np.log10(np.asarray(value) / unit + 1.0) if log else np.asarray(value, dtype=float)


def from_scale(position, log, unit):
    return (10 ** position - 1) * unit if log else position


def gridlines(low, high, log, smallest, unit):
    """The values to draw gridlines at, for an axis from low to high on the scale of to_scale."""
    if log:
        powers = [10 ** i * unit for i in range(math.ceil(high) + 1)]
        for values in ([0] + powers, [0] + [m * power for power in powers for m in (1, 2, 5)]):
            values = [value for value in values if low <= to_scale(value, log, unit) <= high]
            if len(values) >= 4: return values
    # Zoomed in this far, a logarithmic scale is almost even
    start, end = from_scale(low, log, unit), from_scale(high, log, unit)
    step = nice_step(end - start, smallest)
    return [i * step for i in range(math.ceil(start / step - 1e-9), math.floor(end / step + 1e-9) + 1)]


def number(value, percent=False):
    """A number with at most one decimal, or a percentage with at most two."""
    if not percent: return f"{value:,.1f}".removesuffix(".0")
    if 0 < value < 0.005: return "<0.01%"
    return f"{value:.2f}".rstrip("0").rstrip(".") + "%"


def split_dashes(points, dashes):
    """Cut a line, as an array of points, into the lines of its dashes."""
    lengths = np.concatenate(([0], np.cumsum(np.hypot(*np.diff(points, axis=0).T))))
    pieces, start, part = [], 0, 0
    while start < lengths[-1]:
        end = min(start + dashes[part % len(dashes)], lengths[-1])
        if part % 2 == 0:
            ends = np.column_stack([np.interp((start, end), lengths, points[:, axis]) for axis in (0, 1)])
            inside = points[np.searchsorted(lengths, start, "right"):np.searchsorted(lengths, end, "left")]
            pieces.append(np.vstack((ends[:1], inside, ends[1:])))
        start, part = end, part + 1
    return pieces


def zoom_range(view, limits, center, factor, smallest):
    """Make the range view longer by factor, keeping center at the same place in it. It stays inside limits and at least
    smallest long. Returns None if it is all of limits, which means that it isn't zoomed in."""
    (low, high), (first, last) = view, limits
    span = max((high - low) * factor, smallest)
    if span >= last - first: return None
    return move_range((center - (center - low) / (high - low) * span, span), limits)


def move_range(start_and_span, limits):
    start, span = start_and_span
    start = min(max(start, limits[0]), limits[1] - span)
    return start, start + span


def run_window(messages, theme):
    """The stats window's own loop. Runs in a separate process until its window is closed."""
    import pygame
    from pygame import Rect, draw, display, font

    pygame.init()
    screen = display.set_mode(WINDOW_SIZE, pygame.RESIZABLE)
    display.set_caption("Life Census")
    clock = pygame.time.Clock()
    title_font = font.SysFont(theme["font"], 16, bold=True)
    hero_font = font.SysFont("Arial", 14, bold=True)
    label_font = font.SysFont("Arial", 12)
    small_font = font.SysFont("Arial", 11)
    bold_font = font.SysFont("Arial", 11, bold=True)

    # The menu for the stat, and the one for which kinds of life to show, where any number can be checked. open_menu is the
    # one whose list is open, or None. The lists open under the menus, over the panels
    stat_menu, life_menu = Rect(12, 12, 170, 26), Rect(190, 12, 200, 26)
    stat = POPULATION
    shown = [life.key for life in LIFE]
    open_menu = None

    # How many tiles each type of each kind of life could live on, from available_tiles
    available = {}
    # The tick of each sample, and the summary of each kind of life at that sample, from summarize
    ticks = []
    samples = []
    # The fewest ticks between the samples that are kept
    spacing = SAMPLE_EVERY

    log = True
    # The part of the time and of the axis that is zoomed in on, as (low, high), or None for everything. The one of the axis is on
    # the scale of to_scale. While time_view reaches the newest sample, it moves along with new ones
    time_view = value_view = None
    # All of the axis, when it isn't zoomed in on. The graph sets this, to fit the values
    value_limits = (0, 1)
    # Where the mouse was pressed on the graph to drag it, with the views from then, or None
    drag = None
    # When the graph was last clicked, to notice double clicks
    last_click = -1000
    # How far the legend is scrolled down, in pixels, and how far it can be
    scroll = scroll_limit = 0

    header = None
    # These follow the size of the window
    chart_rect = summary_rect = plot = axis_rect = legend_rect = log_button = reset_button = Rect(0, 0, 0, 0)
    # What the window looked like when it was last drawn, to leave out drawing the same again
    drawn = None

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

    def option_rects(menu, count):
        """Where the options of a menu's open list are."""
        return [Rect(menu.left, menu.bottom + i * 26, menu.width, 26) for i in range(count)]

    def time_limits():
        return ticks[0], ticks[-1]

    def draw_line(series, points, color, width):
        """Draw the line of a series through an array of points."""
        for piece in split_dashes(points, series.dashes) if series.dashes else [points]:
            draw.lines(screen, color, False, piece.tolist(), width)

    def draw_button(rect, label, mouse, checked=None):
        """A small button, with a check box if checked is True or False."""
        over = mouse is not None and rect.collidepoint(mouse)
        draw.rect(screen, TOOLTIP if over else PLOT, rect, border_radius=4)
        draw.rect(screen, TOOLTIP_BORDER, rect, 1, border_radius=4)
        left = rect.left + 7
        if checked is not None:
            box = Rect(left, rect.centery - 5, 10, 10)
            draw.rect(screen, INK, box, 1)
            if checked: draw.rect(screen, INK, box.inflate(-4, -4))
            left += 15
        text(label, small_font, INK, (left, rect.centery - 7))

    def draw_scrollbar(area, height):
        """Show how far an area is scrolled, if its contents, which are height pixels high, don't fit."""
        if height <= area.height: return
        size = max(area.height * area.height // height, 16)
        top = area.top + (area.height - size) * scroll // (height - area.height)
        draw.rect(screen, TOOLTIP_BORDER, (area.right - 4, top, 4, size), border_radius=2)

    def axis_units():
        """The smallest difference between values of the chosen stat that matters, and the unit of its logarithmic scale."""
        return {CHANGES: (0.1, 1), TILES: (0.01, 0.01)}.get(stat, (1, 1))

    def draw_axes(start, end, low, high):
        """Draw the plot's background, gridlines and axis labels."""
        draw.rect(screen, PLOT, plot)
        previous = math.inf
        smallest, unit = axis_units()
        for value in gridlines(low, high, log, smallest, unit):
            y = plot.bottom - float(to_scale(value, log, unit) - low) / (high - low) * plot.height
            if previous - y < 14: continue
            previous = y
            draw.line(screen, GRID, (plot.left, y), (plot.right - 1, y))
            text(number(value, stat == TILES), small_font, INK, (plot.left - 6, y - 7), "right")
        for i, align in enumerate(("left", "center", "center", "right")):
            text(f"{round(start + (end - start) * i / 3):,}", small_font, INK,
                 (plot.left + plot.width * i / 3, plot.bottom + 4), align)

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

    def make_series():
        """The lines of the chosen stat, for the kinds of life that are shown."""
        lines = []
        for life in LIFE:
            if life.key not in shown: continue
            of_life = [sample[life.key] for sample in samples]
            if stat == POPULATION:
                lines.append(Series(life, life.name, life.name, life.color, None, [sum(sample["types"]) for sample in of_life]))
                continue
            if stat == BY_TYPE:
                lines += type_series(life, [sample["types"] for sample in of_life])
                continue
            if stat == TILES:
                # As percentages, because each of them has a different number of tiles that it could live on
                rooms = available[life.key]
                lines += type_series(life, [[100 * taken / room if room else 0 for taken, room in zip(sample["types"], rooms)]
                                            for sample in of_life])
                continue
            if stat == BY_LEVEL:
                labels = [f"Level {level}" for level in range(1, len(life.level_colors) + 1)]
                colors, dashes = life.level_colors, [None] * len(labels)
                values = [sample["levels"] for sample in of_life]
            else:
                labels, colors, dashes = ["Births", "Deaths"], [life.color] * 2, [None, DEATH_DASHES]
                values = rates_per_minute(ticks, [sample["changes"] for sample in of_life])
            lines += [Series(life, label, f"{life.name}: {label}", color, dash, list(line))
                      for label, color, dash, line in zip(labels, colors, dashes, zip(*values))]
        return lines

    def draw_graph(hover):
        """One graph with a line for every series of the chosen stat, and a legend beside it."""
        nonlocal value_limits, scroll, scroll_limit
        lines = make_series()
        smallest, unit = axis_units()
        percent = stat == TILES
        start, end = time_view or time_limits()
        # The samples in view, and one more on both sides so that the lines run up to the edges
        first = max(bisect.bisect_right(ticks, start) - 1, 0)
        last = min(bisect.bisect_left(ticks, end) + 1, len(ticks))
        times = np.array(ticks[first:last])
        values = np.array([line.values[first:last] for line in lines], dtype=float)

        # The axis fits the values in view, unless it is zoomed in on too
        highest = max(values.max(), 4 * smallest)
        step = nice_step(highest, smallest)
        value_limits = 0, float(to_scale(highest * 1.1 if log else math.ceil(highest / step - 1e-9) * step, log, unit))
        low, high = value_view or value_limits

        draw.rect(screen, theme["panel"], chart_rect)
        note = {CHANGES: "Births and deaths per minute, over 5 minutes", TILES: "Share of the tiles that it could live on"}.get(
            stat, "Scroll: zoom time. On the axis: zoom values. Drag: move")
        text(note, small_font, INK, (chart_rect.left + 10, chart_rect.top + 8))
        draw_button(log_button, "Log scale", hover, log)
        if time_view or value_view: draw_button(reset_button, "Reset zoom", hover)
        draw_axes(start, end, low, high)

        x = plot.left + (times - start) / (end - start) * plot.width
        y = plot.bottom - (to_scale(values, log, unit) - low) / (high - low) * plot.height

        # The rows of the legend: every series, under the name of its kind of life if there is more than one of it
        rows = []
        for s, line in enumerate(lines):
            if line.label != line.life.name and (s == 0 or lines[s - 1].life is not line.life): rows.append(line.life.name)
            rows.append(s)
        scroll_limit = max(len(rows) * 15 - legend_rect.height, 0)
        scroll = min(scroll, scroll_limit)
        entries = [Rect(legend_rect.left, legend_rect.top + 15 * i - scroll, legend_rect.width - 8, 15) for i in range(len(rows))]

        # Pick the series to highlight: the legend entry under the mouse, or on the plot, the line closest to it
        highlight = i = None
        if hover and legend_rect.collidepoint(hover):
            highlight = next((row for row, entry in zip(rows, entries) if entry.collidepoint(hover) and row in range(len(lines))), None)
        elif hover and plot.collidepoint(hover):
            i = int(np.abs(x - hover[0]).argmin())
            # Zoomed in far, the closest sample can be just outside of the plot
            if plot.left - 1 <= x[i] <= plot.right + 1: highlight = int(np.abs(y[:, i] - hover[1]).argmin())
            else: i = None

        screen.set_clip(plot)
        for s, line in enumerate(lines):
            if s == highlight: continue
            faded = highlight is not None
            draw_line(line, np.column_stack((x, y[s])), fade(line.color, 0.7) if faded else line.color, 1 if faded else 2)
        if highlight is not None: draw_line(lines[highlight], np.column_stack((x, y[highlight])), lines[highlight].color, 3)
        if i is not None:
            draw.line(screen, INK, (x[i], plot.top), (x[i], plot.bottom))
            marker((x[i], y[highlight, i]), lines[highlight].color)

        # Each series with its latest value
        screen.set_clip(legend_rect)
        for row, entry in zip(rows, entries):
            if isinstance(row, str):
                text(row, bold_font, INK, (entry.left, entry.top + 1))
                continue
            line, ink = lines[row], INK if highlight in (None, row) else fade(INK, 0.6)
            color = line.color if highlight in (None, row) else fade(line.color, 0.7)
            draw_line(line, np.array([(entry.left, entry.centery), (entry.left + 18, entry.centery)]), color, 3)
            text(line.label, small_font, ink, (entry.left + 23, entry.top + 1))
            text(number(line.values[-1], percent), small_font, ink, (entry.right, entry.top + 1), "right")
        draw_scrollbar(legend_rect, len(rows) * 15)
        screen.set_clip(None)

        if i is None: return
        # The series at that tick, largest first, with the highlighted one marked. If there are too many, only the ones around it
        order = sorted(range(len(lines)), key=lambda s: -values[s, i])
        room = min(10, plot.height // 16 - 3)
        begin = max(min(order.index(highlight) - room // 2, len(order) - room), 0)
        listed = order[begin:begin + room]
        more = [f"{len(order) - len(listed)} more in the legend"] if len(listed) < len(order) else []
        tooltip([f"Tick {times[i]:,}"] + [(lines[s].color, f"{'> ' if s == highlight else ''}{lines[s].full_name}: {number(values[s, i], percent)}")
                                         for s in listed] + more, (x[i], plot.centery))

    def draw_menu(menu, label, options, marked, mouse, boxes=False):
        """A drop-down menu, and its list if it is open. This goes on top of everything else.
        marked: the options that are chosen. boxes: whether to show them with check boxes, for menus where several can be."""
        over = mouse is not None and menu.collidepoint(mouse)
        is_open = open_menu is menu
        draw.rect(screen, theme["panel"], menu)
        draw.rect(screen, theme["gold"] if over or is_open else INK, menu, 2)
        text(label, label_font, INK, (menu.left + 10, menu.centery - 7))
        # An arrow that points down, or up while the list is open
        x, y, tip = menu.right - 16, menu.centery, -3 if is_open else 3
        draw.polygon(screen, INK, ((x - 5, y - tip), (x + 5, y - tip), (x, y + tip)))
        if not is_open: return
        rects = option_rects(menu, len(options))
        for option, rect in zip(options, rects):
            draw.rect(screen, GRID if mouse is not None and rect.collidepoint(mouse) else TOOLTIP, rect)
            if boxes:
                box = Rect(rect.left + 10, rect.centery - 6, 12, 12)
                draw.rect(screen, INK, box, 1)
                if option in marked: draw.lines(screen, INK, False, ((box.left + 2, box.top + 6), (box.left + 5, box.top + 9), (box.left + 9, box.top + 2)), 2)
            elif option in marked: draw.rect(screen, theme["gold"], (rect.left, rect.top, 4, rect.height))
            text(option, label_font, INK, (rect.left + (30 if boxes else 10), rect.centery - 7))
        draw.rect(screen, INK, rects[0].unionall(rects[1:]), 1)

    def draw_summary():
        """How many there are of everything now, whatever the menus are set to."""
        draw.rect(screen, theme["panel"], summary_rect)
        latest = samples[-1] if samples else None
        columns = math.ceil(len(LIFE) / 2)
        width = (summary_rect.width - 110) // columns
        for i, life in enumerate(LIFE):
            x, y = summary_rect.left + 10 + i % columns * width, summary_rect.top + 3 + i // columns * 30
            text(f"{sum(latest[life.key]['types']):,}" if latest else "-", hero_font, INK, (x, y))
            text(life.name, small_font, INK, (x, y + 15))
        right = summary_rect.right - 10
        text(f"Tick {ticks[-1]:,}" if ticks else "No world yet", label_font, INK, (right, summary_rect.top + 5), "right")
        text("Space in the game", small_font, INK, (right, summary_rect.top + 33), "right")
        text("runs or pauses it", small_font, INK, (right, summary_rect.top + 46), "right")

    def graph_shown():
        return bool(shown) and len(ticks) >= 2

    while True:
        changed = False
        for event in pygame.event.get():
            changed = True
            if event.type == pygame.QUIT:
                pygame.quit()
                return
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == pygame.BUTTON_LEFT:
                picked = None
                if open_menu:
                    rects = option_rects(open_menu, len(STATS) if open_menu is stat_menu else len(LIFE) + 1)
                    picked = next((i for i, rect in enumerate(rects) if rect.collidepoint(event.pos)), None)
                if picked is not None and open_menu is life_menu:
                    # Check or uncheck it. The list stays open to pick more
                    if picked == 0:
                        shown = [] if len(shown) == len(LIFE) else [life.key for life in LIFE]
                        continue
                    key = LIFE[picked - 1].key
                    shown = [life.key for life in LIFE if (life.key in shown) != (life.key == key)]
                    continue
                if picked is not None:
                    stat = STATS[picked]
                    # The values of another stat are in another range, but the same time can still be interesting
                    value_view, scroll = None, 0
                # Any other click closes the list, and one on a menu opens that one
                clicked = next((menu for menu in (stat_menu, life_menu) if menu.collidepoint(event.pos)), None)
                was_open, open_menu = open_menu, clicked if picked is None and clicked is not open_menu else None
                if was_open or clicked or not graph_shown(): continue
                if log_button.collidepoint(event.pos): log, value_view = not log, None
                elif reset_button.collidepoint(event.pos): time_view = value_view = None
                elif plot.collidepoint(event.pos):
                    now = pygame.time.get_ticks()
                    if now - last_click < 350: time_view = value_view = None
                    else: drag = event.pos, time_view, value_view
                    last_click = now
            if event.type == pygame.MOUSEBUTTONUP and event.button == pygame.BUTTON_LEFT: drag = None
            if event.type == pygame.MOUSEMOTION and drag and graph_shown():
                (x, y), times, values = drag
                if times:
                    span = times[1] - times[0]
                    time_view = move_range((times[0] - (event.pos[0] - x) / plot.width * span, span), time_limits())
                if values:
                    span = values[1] - values[0]
                    limits = 0, max(value_limits[1], values[1])
                    value_view = move_range((values[0] + (event.pos[1] - y) / plot.height * span, span), limits)
            if event.type == pygame.MOUSEWHEEL and not open_menu and not drag:
                position = pygame.mouse.get_pos()
                # Some systems turn scrolling with Shift into scrolling sideways
                amount = event.y or event.x
                if graph_shown() and (plot.collidepoint(position) or axis_rect.collidepoint(position)):
                    factor = 0.8 ** amount
                    if axis_rect.collidepoint(position) or pygame.key.get_mods() & pygame.KMOD_SHIFT:
                        low, high = value_view or value_limits
                        center = high - (position[1] - plot.top) / plot.height * (high - low)
                        limits = 0, max(value_limits[1], high)
                        shortest = 0.15 if log else 4 * axis_units()[0]
                        value_view = zoom_range((low, high), limits, center, factor, shortest)
                    else:
                        start, end = time_view or time_limits()
                        center = start + (position[0] - plot.left) / plot.width * (end - start)
                        time_view = zoom_range((start, end), time_limits(), center, factor, 5 * spacing)
                elif legend_rect.collidepoint(position): scroll = min(max(scroll - 30 * amount, 0), scroll_limit)
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE: open_menu = None

        # Take in everything the game has sent since the last frame
        while True:
            try: message = messages.get_nowait()
            except queue.Empty: break
            changed = True
            if message[0] == "world":
                _, available = message
                ticks, samples = [], []
                time_view = value_view = drag = None
                spacing = SAMPLE_EVERY
            elif message[0] == "sample":
                _, tick, summary = message
                if ticks and tick <= ticks[-1]: continue
                # Rounding can leave the view a tiny bit short of the newest sample
                if time_view and not drag and time_view[1] >= ticks[-1] - 1:
                    time_view = time_view[0] + tick - ticks[-1], tick
                # The newest sample is always shown, but it is only kept if it is far enough from the one before it
                if len(ticks) > 1 and ticks[-1] - ticks[-2] < spacing:
                    ticks.pop()
                    samples.pop()
                ticks.append(tick)
                samples.append(summary)
                if len(ticks) > MAX_SAMPLES:
                    spacing *= 2
                    ticks, samples = ticks[::2], samples[::2]

        mouse = pygame.mouse.get_pos() if pygame.mouse.get_focused() else None
        screen = display.get_surface()
        size = max(screen.get_width(), MIN_SIZE[0]), max(screen.get_height(), MIN_SIZE[1])
        if changed or drawn != (mouse, size):
            drawn = mouse, size
            summary_rect = Rect(12, size[1] - 74, size[0] - 24, 64)
            chart_rect = Rect(12, 46, size[0] - 24, summary_rect.top - 54)
            legend_rect = Rect(chart_rect.right - 158, chart_rect.top + 32, 152, chart_rect.height - 40)
            plot = Rect(chart_rect.left + 46, chart_rect.top + 32, legend_rect.left - chart_rect.left - 56, chart_rect.height - 56)
            axis_rect = Rect(chart_rect.left, plot.top, plot.left - chart_rect.left, plot.height)
            log_button = Rect(chart_rect.right - 84, chart_rect.top + 6, 76, 19)
            reset_button = Rect(log_button.left - 82, log_button.top, 76, 19)
            if header is None or header.get_width() != size[0]: header = theme_strip(theme, size[0], 6)

            screen.fill(theme["background"])
            screen.blit(header, (0, 0))
            text("Life Census", title_font, theme["gold"], (size[0] - 12, 16), "right")
            # The charts don't react to the mouse while a list is in front of them
            hover = None if open_menu else mouse
            if not shown or len(ticks) < 2:
                draw.rect(screen, theme["panel"], chart_rect)
                message = "Waiting for the simulation to run" if shown else "Check something in the second menu to see its stats"
                text(message, title_font, INK, (chart_rect.centerx, chart_rect.centery - 10), "center")
            else: draw_graph(hover)
            draw_summary()
            names = [life.name for life in LIFE if life.key in shown]
            draw_menu(stat_menu, stat, STATS, [stat], mouse)
            if len(names) == len(LIFE): names = [EVERYTHING] + names
            label = EVERYTHING if EVERYTHING in names else f"{len(names)} kinds of life" if len(names) > 2 else ", ".join(names) or "Nothing"
            draw_menu(life_menu, label, [EVERYTHING] + [life.name for life in LIFE], names, mouse, boxes=True)
            display.update()
        clock.tick(FPS)
