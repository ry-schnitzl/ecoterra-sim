SKY_BLUE = (189, 239, 255)
WHITE = (255, 255, 255)
LIGHT_GRAY = (204, 208, 219)

basal = 0
shallows = 20
tides = 28
beach = 32
lowlands = 36
plains = 40
mountains = 60
snow_caps = 80
height_limit = 95
biome_slice = 64

river = 1 * biome_slice
desert = 2 * biome_slice
scrubland = 3 * biome_slice
montane = 4 * biome_slice
mediterranean = 5 * biome_slice
steppe = 6 * biome_slice
tundra = 7 * biome_slice
savannah = 8 * biome_slice
thornforest = 9 * biome_slice
tiaga = 10 * biome_slice
tropics = 11 * biome_slice
rainforest = 12 * biome_slice
deciduous = 13 * biome_slice
volcano = 14 * biome_slice


biome_name = ["Generic", "River",
              "Desert", "Scrubland", "Montane",
              "Mediterranean", "Steppe", "Tundra",
              "Savannah", "Thornforest", "Tiaga",
              "Tropics", "Rainforest", "Deciduous",
              "Volcano",
              "Ocean"]  # Ocean has to stay last, because its biome number is -1

def get_biome(tile):
    return (tile - beach) // biome_slice

def get_height(tile):
    if tile < beach + biome_slice: return tile
    else: return (tile - beach) % biome_slice + beach

def is_different_biome(tile_a, tile_b):
    a = get_biome(tile_a)
    b = get_biome(tile_b)
    if a == -1 or a == 1 or b == -1 or b == 1: return False
    return get_biome(tile_a) != get_biome(tile_b)

biome_color_stages = [
                    [basal,                         (15, 35, 120)],
                    [shallows,                      (18, 46, 184)],
                    [beach - 1,                     (12, 240, 217)],
                    [beach,                         (235, 232, 174)],
                    [lowlands,                      (62, 161, 55)],
                    [mountains,                     (56, 47, 38)],
                    [snow_caps,                     (220, 220, 220)],
                    [height_limit,                  (255,255,255)],
                    [river + beach,                 (67, 244, 202)],
                    [river + lowlands,              (92, 159, 167)],
                    [river + mountains,             (55, 70, 86)],
                    [river + snow_caps,             (119, 119, 180)],
                    [river + height_limit,          (186, 221, 219)],
                    [desert + beach,                (235, 204, 164)],
                    [desert + lowlands,             (235, 204, 109)],
                    [desert + mountains,            (75, 62, 25)],
                    [desert + snow_caps,            (150, 87, 53)],
                    [desert + height_limit,         (143, 123, 101)],
                    [scrubland + beach,             (237, 234, 158)],
                    [scrubland + lowlands,          (154, 168, 47)],
                    [scrubland + mountains,         (57, 38, 11)],
                    [scrubland + snow_caps,         (222, 149, 89)],
                    [scrubland + height_limit,      (130, 127, 109)],
                    [montane + beach,               (235, 235, 209)],
                    [montane + lowlands,            (102, 148, 13)],
                    [montane + mountains,           (13, 72, 16)],
                    [montane + snow_caps,           (209, 178, 155)],
                    [montane + height_limit,        (255, 255, 255)],
                    [mediterranean + beach,         (235, 200, 163)],
                    [mediterranean + lowlands,      (71, 201, 6)],
                    [mediterranean + mountains,     (48, 64, 23)],
                    [mediterranean + snow_caps,     (201, 219, 176)],
                    [mediterranean + height_limit,  (255, 255, 255)],
                    [steppe + beach,                (235, 177, 114)],
                    [steppe + lowlands,             (137, 196, 32)],
                    [steppe + mountains,            (55, 52, 8)],
                    [steppe + mountains + 12,       (178, 199, 147)],
                    [steppe + snow_caps,            (181, 100, 55)],
                    [steppe + height_limit,         (255, 255, 255)],
                    [tundra + beach,                (235, 202, 101)],
                    [tundra + lowlands,             (211, 245, 240)],
                    [tundra + lowlands + 4,         (194, 219, 175)],
                    [tundra + mountains,            (60, 87, 98)],
                    [tundra + mountains + 12,       (107, 51, 9)],
                    [tundra + snow_caps,            (194, 218, 230)],
                    [tundra + height_limit,         (255, 255, 255)],
                    [savannah + beach,              (157, 125, 110)],
                    [savannah + lowlands,           (217, 157, 37)],
                    [savannah + lowlands + 8,       (148, 186, 31)],
                    [savannah + mountains,          (63, 36, 17)],
                    [savannah + snow_caps,          (250, 215, 94)],
                    [savannah + height_limit,       (255, 255, 255)],
                    [thornforest + beach,           (191, 167, 136)],
                    [thornforest + lowlands,        (131, 224, 118)],
                    [thornforest + mountains,       (46, 63, 13)],
                    [thornforest + snow_caps,       (176, 133, 69)],
                    [thornforest + height_limit,    (199, 193, 176)],
                    [tiaga + beach,                 (169, 184, 102)],
                    [tiaga + lowlands,              (67, 194, 41)],
                    [tiaga + lowlands + 16,         (16, 79, 23)],
                    [tiaga + mountains,             (8, 36, 40)],
                    [tiaga + snow_caps,             (195, 229, 237)],
                    [tiaga + height_limit,          (255, 255, 255)],
                    [tropics + beach,               (103, 114, 67)],
                    [tropics + lowlands,            (4, 179, 41)],
                    [tropics + mountains,           (3, 40, 5)],
                    [tropics + snow_caps,           (54, 196, 26)],
                    [tropics + height_limit,        (128, 153, 119)],
                    [rainforest + beach,            (156, 145, 62)],
                    [rainforest + lowlands,         (7, 168, 58)],
                    [rainforest + mountains,        (11, 51, 26)],
                    [rainforest + snow_caps,        (105, 121, 101)],
                    [rainforest + height_limit,     (73, 71, 79)],
                    [deciduous + beach,             (186, 130, 90)],
                    [deciduous + lowlands,          (94, 196, 32)],
                    [deciduous + mountains,         (51, 70, 53)],
                    [deciduous + snow_caps,         (148, 156, 166)],
                    [deciduous + height_limit,      (255, 255, 255)],
                    [volcano + beach,               (18, 16, 16)],
                    [volcano + lowlands - 1,        (24, 18, 17)],
                    [volcano + lowlands,            (92, 24, 14)],
                    [volcano + mountains,           (196, 32, 10)],
                    [volcano + snow_caps,           (232, 60, 14)],
                    [volcano + height_limit,        (255, 110, 30)],
                    ]