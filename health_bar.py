"""The bars above entities that are hurt, which show how much health they have left."""
import functools
import math
import os

from pygame import image, transform

# The sheet has a bar for every amount of health it can show, from empty at the top to full at the bottom. Each has its
# fill already drawn, from red when it is nearly empty to green when it is full. The rest
# of the bar is black, with no edge around it
TEXTURE_PATH = os.path.join(os.path.dirname(__file__), "assets", "health_bar.png")
TEXTURE_SIZE = (48, 4)
# How many tiles wide a bar is drawn, and the fewest pixels wide and tall it can be when zoomed out
BAR_TILES = 0.55
MIN_SIZE = (7, 2)
# How far above its entity a bar is, in tiles
BAR_GAP = 0.05


@functools.lru_cache
def load_textures():
    """Every bar in the sheet, from empty to full. Loaded on first use, because convert needs the window to be open."""
    sheet = image.load(TEXTURE_PATH).convert()
    width, height = TEXTURE_SIZE
    return [sheet.subsurface((0, top, width, height)) for top in range(0, sheet.get_height(), height)]


@functools.lru_cache(maxsize=256)
def scaled_bar(step, size):
    """A bar at the size it is drawn. Shrinking blends the pixels, so that small changes in the fill still show."""
    texture = load_textures()[step]
    return (transform.smoothscale if size[0] < TEXTURE_SIZE[0] else transform.scale)(texture, size)


def health_bar(entity, spot, scale):
    """The (image, position) to draw an entity's bar with its bottom middle just above a pixel on the screen, at a zoom of
    scale pixels per tile."""
    full = len(load_textures()) - 1
    # Rounded up, so that only something with no health left has an empty bar
    step = max(0, min(full, math.ceil(full * entity.health / entity.max_health)))
    width = max(MIN_SIZE[0], round(BAR_TILES * scale))
    height = max(MIN_SIZE[1], round(BAR_TILES * scale * TEXTURE_SIZE[1] / TEXTURE_SIZE[0]))
    return scaled_bar(step, (width, height)), (round(spot[0] - width / 2), round(spot[1] - BAR_GAP * scale - height))
