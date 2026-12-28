from pygame.time import Clock

import cfg
from pygame import *
from pygame.font import SysFont
from terrain_generation import clamp
from cfg import get_biome, get_height
from entities.moving_entity import TICKS_PER_SECOND, MovingEntity
from health_bar import health_bar
import numpy as np
import math

class GraphicData:
    def __init__(self, width, height, focus_function, fpt):
        self.color = [cfg.WHITE]
        self.frames_per_tick = fpt
        self.elapsed_frames = 0
        # set the view to (0, 0) in sim space as the ul and (1 pixel per sim dist) for x and y
        self.origin = Vector2(0, 0)

        self.range = (0, 63)
        self.screen = display.set_mode((width, height))
        self.screen.fill(cfg.SKY_BLUE)
        self.region_size = 10
        self.region = []
        self.region_prepared = False
        self.scale = 5

        self.allowed_scale_range = (1, 150)
        # Entities such as forests are only drawn when each tile is at least this many pixels wide
        self.entity_min_scale = 8
        # The tile under the mouse is tinted with the first color, and outlined with the second when tiles are at least
        # highlight_outline_scale pixels wide. The last number of each is how solid it is, from 0 to 255
        self.highlight_fill = (255, 255, 255, 70)
        self.highlight_outline = (255, 255, 255, 170)
        self.highlight_outline_scale = 8
        # The outline of the tile that is selected for the diagnostic window
        self.selection_outline = (255, 214, 64)

        self.loading_bar_rect = (100, 600, 500, 50)
        self.loading_bar_fill = 0
        self.loading_bar = Surface((500, 50))
        self.loading_bar_message = "Loading . . ."
        self.create_loading_bar_cache()
        self.get_window_focus = focus_function

        display.update()

        # stage is an array. Each stage is an index with a color
    def set_color_stages(self, stage, loading_bar_range=None):
        self.color = []
        prior_stage = stage[0]
        for next_stage in stage[1:]:
            start = prior_stage[0]
            rnge = next_stage[0] - prior_stage[0]
            for s in range(prior_stage[0], next_stage[0]):
                t = (s - start) / rnge
                color = (int(prior_stage[1][0] * (1 - t) + next_stage[1][0] * t),
                         int(prior_stage[1][1] * (1 - t) + next_stage[1][1] * t),
                         int(prior_stage[1][2] * (1 - t) + next_stage[1][2] * t))
                self.color.append(color)
            prior_stage = next_stage
        self.color.append(stage[-1][1])
        self.range = (stage[0][0], stage[-1][0])
        if not loading_bar_range: loading_bar_range = (0, len(self.color) - 1)
        self.create_loading_bar_cache(loading_bar_range)

    def use_color_scheme_terrain(self):
        self.set_color_stages([[0, (15, 35, 120)],    # Basal Ocean
                            [22, (18, 46, 184)],            # Shallow Ocean
                            [29,(12, 240, 217)],
                            [30,(235, 232, 174)],           # Beach
                            [40,(62, 161, 55)],             # Vegetation
                            [55,(56, 47, 38)],              # Low Mountains
                            [65, (220, 220, 220)],          # Rockies
                            [80, (255,255,255)],            # Snowy
                            [99,(148, 161, 235)],           # Undefined; Currently blue snowy
                            [100, (18, 46, 184)],           # River Variants
                            [130, (67, 244, 202)],
                            [140, (92, 159, 167)],
                            [155, (55, 70, 86)],
                            [165, (119, 119, 180)],
                            [180, (186, 221, 219)],
                            [201, (0, 0, 0)],               # Testing Regions
                            [501, (255, 255, 255)],
                            [502, (242, 56, 10)],
                            [600, (97, 145, 105)],
                            [700, (88, 22, 219)],
                            [800, (148, 115, 37)],
                            [900, (77, 240, 188)],
                            [1000, (138, 12, 136)],],
                         (25,40))

    def use_color_scheme_biomes(self):
        self.set_color_stages(cfg.biome_color_stages, (25,40))

    def use_color_scheme_diagnostic(self):
        self.set_color_stages([[0, (0, 0, 0)],
                              [5, (255, 0, 0)],
                              [10, (242, 219, 12)],
                              [15, (8, 196, 17)],
                              [20,(61, 227, 242)],
                              [25, (29, 18, 181)],
                              [30, (169, 16, 224)]],
                             (10, 25))

    def set_message(self, message):
        self.loading_bar_message = message

    def theme(self):
        """The colors and font of the loading bar, for other windows to match."""
        return {"background": cfg.SKY_BLUE, "panel": cfg.LIGHT_GRAY, "gold": cfg.GOLD, "font": "Felix Titling",
                "bar_colors": self.loading_bar_colors, "water": self.loading_bar_colors[0]}

    def create_loading_bar_cache(self, color_range=(0,0)):
        # The colors of the bar's bands, in order, so other windows can use the same theme
        self.loading_bar_colors = self.color[color_range[0]:max(color_range[1], color_range[0] + 1)]
        cache = Surface((self.loading_bar_rect[2], self.loading_bar_rect[3]))
        cache.fill(self.color[color_range[0]])
        total_c = color_range[1] - color_range[0] + 1
        for c in range(color_range[0] + 1, color_range[1]):
            stage = (c - color_range[0] - 0.5) / total_c
            start_x = stage * cache.get_width()
            draw.polygon(cache, self.color[c], (
                (start_x, cache.get_height()),
                (start_x + cache.get_height(), 0),
                (cache.get_width(), 0),
                (cache.get_width(), cache.get_height())))
        self.loading_bar = cache

    def update_with_loading_bar(self, set_completion):
        self.get_window_focus()
        self.loading_bar_fill = clamp(set_completion, 0, 1)

        draw.rect(self.screen, cfg.LIGHT_GRAY, self.loading_bar_rect)
        area = (0, 0, self.loading_bar.get_width() * self.loading_bar_fill, self.loading_bar.get_height())
        self.screen.blit(self.loading_bar, self.loading_bar_rect[0:2], area=area)

        font_size = self.loading_bar_rect[3] // 3
        font = SysFont('Felix Titling', font_size, bold=True)
        message = font.render(self.loading_bar_message, 1, cfg.GOLD)
        width = len(self.loading_bar_message) * (font_size // 2)
        message_x = self.loading_bar_rect[0] + 0.5 * self.loading_bar_rect[2] - 0.5 * width
        message_y = self.loading_bar_rect[1] + 0.5 * self.loading_bar_rect[3] - 0.5 * font_size
        self.screen.blit(message, (message_x, message_y))

        display.update(self.loading_bar_rect)

    def create_region_cache_biome(self, map, blend_distance=5, sea_blend_distance=0):
        """Create the cached region images for the biome view, blending colors where different biomes meet.

        Each tile takes the average color of the square of tiles within blend_distance of it, where tiles of its own
        biome all count as the tile's own color. This keeps the terrain's detail sharp while its neighbors fade in.
        Sea tiles are blended separately, each taking the average color of the sea tiles around it, so land and sea
        never mix. Beach, river and volcano tiles keep their colors and don't affect other tiles.

        blend_distance: how many tiles away the blending between land biomes reaches. 0 = no blending.
        sea_blend_distance: how many tiles away the blending between sea tiles reaches. 0 = no blending."""
        tiles = np.asarray(map.tile)
        w, h = tiles.shape
        colors = np.array(self.color, dtype=np.int32)[tiles]

        def window_sum(values, distance):
            """Sum the square of tiles within distance of every tile, wrapping around the map.
            Uses running totals, so a longer distance takes about the same time."""
            for axis in (0, 1):
                size = values.shape[axis]
                # Reaching more than halfway around the map would count tiles twice
                reach = min(distance, (size - 1) // 2)
                wrapped = np.take(values, np.arange(-reach - 1, size + reach) % size, axis=axis)
                totals = np.cumsum(wrapped, axis=axis, dtype=np.int32)
                window = 2 * reach + 1
                if axis == 0: values = totals[window:] - totals[:-window]
                else: values = totals[:, window:] - totals[:, :-window]
            return values

        biomes = get_biome(tiles)
        heights = (tiles - cfg.beach) % cfg.biome_slice + cfg.beach
        # Only the standard biomes, from desert up to just below rivers, are blended. Generic terrain, rivers and lava
        # keep their colors; lava because the flows are so thin that their color would be lost.
        # Anything below the lowlands is beach or ocean
        standard = (biomes >= cfg.desert // cfg.biome_slice) & (biomes < cfg.river // cfg.biome_slice)
        blendable = standard & (heights >= cfg.lowlands)
        sea = tiles < cfg.beach

        # The fourth channel counts the tiles, so that one sum gives both the total color and the tile count
        layers = np.concatenate((colors, np.ones((w, h, 1), dtype=np.int32)), axis=2)

        if blend_distance > 0:
            everything = window_sum(layers * blendable[:, :, None], blend_distance)
            for biome in np.unique(biomes[blendable]):
                here = blendable & (biomes == biome)
                same = window_sum(layers * here[:, :, None], blend_distance)[here]
                total = everything[here]
                colors[here] = (colors[here] * same[:, 3:] + total[:, :3] - same[:, :3]) // total[:, 3:]

        if sea_blend_distance > 0:
            # The sea is all one biome, so it blends between its own depths instead
            total = window_sum(layers * sea[:, :, None], sea_blend_distance)[sea]
            colors[sea] = total[:, :3] // total[:, 3:]

        # Cut the finished map into regions. Regions that hang over the edge of the map are filled in with black
        size = self.region_size
        columns, rows = math.ceil(w / size), math.ceil(h / size)
        image = np.zeros((columns * size, rows * size, 3), dtype=np.uint8)
        image[:w, :h] = colors
        for region_x in range(columns):
            region_row = []
            for region_y in range(rows):
                region_map = Surface((size, size))
                surfarray.blit_array(region_map, image[region_x * size:(region_x + 1) * size,
                                                              region_y * size:(region_y + 1) * size])
                region_row.append(region_map)
            self.region.append(region_row)

    def create_region_cache_topography(self, map):
        for region_x in range(math.ceil(map.dim.x / self.region_size)):
            region_row = []
            for region_y in range(math.ceil(map.dim.y / self.region_size)):
                region_map = Surface((self.region_size, self.region_size))
                for col in range(min(self.region_size, map.dim.x - self.region_size*region_x)):
                    for row in range(min(self.region_size, map.dim.y - self.region_size*region_y)):
                        x = self.region_size*region_x + col
                        y = self.region_size*region_y + row

                        color = self.color[get_height(map.tile[x][y])]

                        draw.rect(region_map, color,(col, row, 1, 1))
                region_row.append(region_map)
            self.region.append(region_row)

    def draw_regions(self, game, map):
        if self.region_prepared:
            size = (self.region_size * self.scale, self.region_size * self.scale)
            pixel_x = 0
            while pixel_x <= self.screen.get_width() + size[0]:
                tile_x = pixel_x / self.scale + self.origin.x
                x = ((tile_x // self.region_size) * self.region_size - self.origin.x) * self.scale
                region_x = int(((tile_x + map.dim.x) % map.dim.x ) // self.region_size)
                pixel_y = 0
                while pixel_y <= self.screen.get_height() + size[1]:
                    tile_y = pixel_y / self.scale + self.origin.y
                    y = ((tile_y // self.region_size) * self.region_size - self.origin.y) * self.scale
                    region_y = int(((tile_y + map.dim.y) % map.dim.y) // self.region_size)

                    transformed_region = transform.scale(self.region[region_x][region_y], (size[0] + 1, size[1] + 1))
                    self.screen.blit(transformed_region, (x, y))
                    pixel_y += size[1]
                pixel_x += size[0]
        else:
            self.region = []
            if game.mode.view == "biome":
                self.create_region_cache_biome(map)
            elif game.mode.view == "topography":
                self.create_region_cache_topography(map)
            self.region_prepared = True

    def tile_edge(self, tile, origin):
        """The pixel where a column or row of tiles starts on the screen. origin is self.origin.x or self.origin.y.
        This follows the rounding in draw_regions, so that it lines up with the terrain at any zoom."""
        region, inside = divmod(tile, self.region_size)
        region_pixels = int(self.region_size * self.scale + 1)
        # The first pixel that shows this tile when its region is stretched, rounded up
        return int((region * self.region_size - origin) * self.scale) - (-inside * region_pixels // self.region_size)

    def mouse_position(self):
        """Where the mouse is on the map, in tiles. It isn't wrapped around the map."""
        x, y = mouse.get_pos()
        return x / self.scale + self.origin.x, y / self.scale + self.origin.y

    def hovered_tile(self):
        """The column and row of the tile under the mouse. They aren't wrapped around the map."""
        x, y = self.mouse_position()
        return math.floor(x), math.floor(y)

    def draw_highlight(self):
        """Highlight the tile under the mouse. Entities are drawn after this, so that they are in front of it."""
        if not self.region_prepared or not mouse.get_focused(): return
        tile = self.tile_rect(*self.hovered_tile())
        highlight = Surface(tile.size, SRCALPHA)
        highlight.fill(self.highlight_fill)
        if self.scale >= self.highlight_outline_scale:
            draw.rect(highlight, self.highlight_outline, highlight.get_rect(), max(1, round(self.scale / 30)))
        self.screen.blit(highlight, tile)

    def tile_rect(self, column, row):
        """The pixels that a tile covers on the screen."""
        left, top = self.tile_edge(column, self.origin.x), self.tile_edge(row, self.origin.y)
        return Rect(left, top, max(1, self.tile_edge(column + 1, self.origin.x) - left),
                    max(1, self.tile_edge(row + 1, self.origin.y) - top))

    def draw_selection(self, map, tile):
        """Outline a tile everywhere it can be seen. The map wraps around, so that can be more than once."""
        if not self.region_prepared: return
        width, height = int(map.dim.x), int(map.dim.y)
        right = self.origin.x + self.screen.get_width() / self.scale
        bottom = self.origin.y + self.screen.get_height() / self.scale
        first_x = tile[0] + math.floor((self.origin.x - tile[0]) / width) * width
        first_y = tile[1] + math.floor((self.origin.y - tile[1]) / height) * height
        for column in range(first_x, math.ceil(right), width):
            for row in range(first_y, math.ceil(bottom), height):
                # At least a few pixels wide, so that it can be found when zoomed out
                outline = self.tile_rect(column, row).inflate(4, 4)
                draw.rect(self.screen, self.selection_outline, outline, max(2, round(self.scale / 20)))

    def draw_entities(self, map):
        """Draw every entity that can be seen, if the view is zoomed in far enough."""
        if self.scale < self.entity_min_scale or not self.region_prepared: return
        left, top = math.floor(self.origin.x), math.floor(self.origin.y)
        right = math.floor(self.origin.x + self.screen.get_width() / self.scale)
        bottom = math.floor(self.origin.y + self.screen.get_height() / self.scale)
        images = []
        bars = []
        # Extra tiles on each side catch what hangs over from just outside the screen, such as the trees that forests have
        # on their neighboring tiles, and the moving entities that are still gliding to a tile outside of it
        reach = MovingEntity.draw_margin
        for entity, offset in map.entities_in_area(left - reach, top - reach, right + reach, bottom + reach):
            x, y, margin = entity.position.x + offset.x, entity.position.y + offset.y, entity.draw_margin
            if left - margin <= x <= right + margin and top - margin <= y <= bottom + margin:
                entity_images = entity.images(self, offset)
                images.extend(entity_images)
                # Things too small to see at this zoom have no images, and don't get a bar either
                if entity.health < entity.max_health and entity_images:
                    bars.append(health_bar(entity, entity.health_bar_spot(self, offset, entity_images), self.scale))
        # Draw from the top of the screen down, so that lower images are in front of the ones behind them
        # and from left to right, so that the order of neighbors never changes
        images.sort(key=lambda image: (image[0], image[2][0]))
        self.screen.blits([(image, position) for _, image, position in images], doreturn=False)
        # The bars go in front of everything
        self.screen.blits(bars, doreturn=False)

    def draw_mouse_info(self, map):
        """Write the mouse's position, how long the simulation has run and what is on the tile under
        the mouse in the corner of the screen."""
        x, y = self.mouse_position()
        tile = self.hovered_tile()
        # Rounded down, so that the position is never past the edge of the tile
        position = (math.floor(x * 10) / 10, math.floor(y * 10) / 10)
        value = map.r(tile)
        lines = [f"{position} {cfg.biome_name[get_biome(value)]}<{get_height(value)}>"]
        # The map's own count of ticks, so that it matches when entities say they will move
        lines.append(f"{map.ticks:,} ticks ({map.ticks / TICKS_PER_SECOND:,.1f} s)")
        # Any entities go on their own lines above
        lines += [entity.description() for entity in map.entities_on_tile(*tile)]

        font = SysFont('Arial', 10)
        texts = [font.render(line, 1, cfg.WHITE) for line in lines]
        # Long lines move the text to the left, so that they fit on the screen
        left = self.screen.get_width() - max(150, max(text.get_width() for text in texts) + 10)
        for index, text in enumerate(texts):
            self.screen.blit(text, (left, self.screen.get_height() - 20 - index * font.get_linesize()))

    def view_translate(self, delta):
        self.origin.x -= delta[0] / self.scale
        self.origin.y -= delta[1] / self.scale

    def view_rescale(self, mouse_pos, delta):
        ul_sim_old = (self.origin.x, self.origin.y)
        delta_sim_old = (mouse_pos[0] / self.scale, mouse_pos[1] / self.scale)
        center_sim = (ul_sim_old[0] + delta_sim_old[0], ul_sim_old[1] + delta_sim_old[1])

        delta_sim_new = (delta_sim_old[0] / (1 + 0.1 * delta), delta_sim_old[1] / (1 + 0.1 * delta))
        ul_sim_new = (center_sim[0] - delta_sim_new[0], center_sim[1] - delta_sim_new[1])
        self.origin.x = ul_sim_new[0]
        self.origin.y = ul_sim_new[1]

        self.scale *= 1 + 0.1 * delta