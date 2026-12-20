import bisect
import heapq
import math
import random
import statistics
from collections import deque
from itertools import repeat

import numpy as np
import cfg
from cfg import *
from noise import snoise2, snoise3



def clamp(value, low=-1, high=1):
    """Keeps the output restricted between `low` and `high`"""
    return max(low, min(high, value))

def point_segment_distance(px, py, x1, y1, x2, y2):
    """Find the distance between a point (px, py) and a line segment (x1, y1) to (x2, y2)"""
    # Vector from segment start to end
    dx = x2 - x1
    dy = y2 - y1

    if dx == 0 and dy == 0:
        # Segment is actually a point
        return math.hypot(px - x1, py - y1)

    # Project point onto the line, parametrized as t (0 = start, 1 = end)
    t = ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)

    # Clamp t to [0, 1] so we stay within the segment
    t = max(0, min(1, t))

    # Closest point on the segment
    closest_x = x1 + t * dx
    closest_y = y1 + t * dy

    return math.hypot(px - closest_x, py - closest_y)

def point_segment_distance_many(px, py, x1, y1, x2, y2):
    """Same as point_segment_distance, but for whole arrays of points at once."""
    dx = x2 - x1
    dy = y2 - y1
    length_squared = dx * dx + dy * dy
    if length_squared == 0: return np.hypot(px - x1, py - y1)
    t = np.clip(((px - x1) * dx + (py - y1) * dy) / length_squared, 0, 1)
    return np.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

def orientation(p, q, r):
    """
    Returns:
     0 -> p, q, r are collinear
     1 -> clockwise
     2 -> counterclockwise
    """
    val = (q[1] - p[1]) * (r[0] - q[0]) - (q[0] - p[0]) * (r[1] - q[1])
    if val == 0:
        return 0
    return 1 if val > 0 else 2

def on_segment(p, q, r):
    """Check if point q lies on segment pr, given they're collinear."""
    return (min(p[0], r[0]) <= q[0] <= max(p[0], r[0]) and
            min(p[1], r[1]) <= q[1] <= max(p[1], r[1]))

def segments_intersect(p1, q1, p2, q2):
    """Check if segment p1q1 intersects segment p2q2."""
    o1 = orientation(p1, q1, p2)
    o2 = orientation(p1, q1, q2)
    o3 = orientation(p2, q2, p1)
    o4 = orientation(p2, q2, q1)

    # General case
    if o1 != o2 and o3 != o4:
        return True

    # Special cases: collinear points lying on the segment
    if o1 == 0 and on_segment(p1, p2, q1): return True
    if o2 == 0 and on_segment(p1, q2, q1): return True
    if o3 == 0 and on_segment(p2, p1, q2): return True
    if o4 == 0 and on_segment(p2, q1, q2): return True

    return False


class Simplex2D:
    def __init__(self, scale=1.0, amplitude=1.0, octaves=1, persistence=0.5, lacunarity=2.0):
        self.scale = scale
        self.amplitude = amplitude
        self.octaves = octaves
        self.persistence = persistence
        self.lacunarity = lacunarity
        self.width=1
        self.height=1
        
    def dim(self, width, height):
        self.width = width
        self.height = height

    def __call__(self, x, y, seed):
        return self.amplitude * snoise2(x / self.width / self.scale, y / self.height / self.scale, self.octaves,
                                  self.persistence, self.lacunarity, 1 / self.scale, 1 / self.scale,
                                  base=seed % 256)
    
    def clamped(self, x, y, seed, low=-1, high=1):
        return clamp(self(x, y, seed), low, high)
    
    def many(self, xs, ys, seed):
        """Same as calling the noise, but for whole arrays of coordinates at once. Much faster than one by one."""
        values = map(snoise2, (xs / self.width / self.scale).tolist(), (ys / self.height / self.scale).tolist(),
                     repeat(self.octaves), repeat(self.persistence), repeat(self.lacunarity),
                     repeat(1 / self.scale), repeat(1 / self.scale), repeat(seed % 256))
        return self.amplitude * np.fromiter(values, dtype=float, count=len(xs))

    def clamped_many(self, xs, ys, seed):
        """Same as clamped, but for whole arrays of coordinates at once."""
        return np.clip(self.many(xs, ys, seed), -1, 1)

    def normed(self, x, y, seed):
        return 0.5 * (1 + self.clamped(x, y, seed))
    
    def con(self, x, y, seed):
        """Stands for Clamped, Offset, Normalized. Process this exact formula because it comes up a lot."""
        return 0.5 * ( 1 + clamp(self.amplitude * snoise2(x/ self.width / self.scale, y / self.height / self.scale, self.octaves, self.persistence, self.lacunarity, 1 / self.scale, 1/ self.scale, base=seed % 256)))

class TerrainGenerator:
    """All-purpose class for generating terrain maps.
    Saves the width and height of the map, as well as the random seed that will generate this map."""

    def __init__(self, width, height, seed=None, loading_bar_provider=lambda x: None):
        # Generator universal information
        self.width = width
        self.height = height
        self.seed = seed
        if seed is None:
            self.seed = random.randint(1,256**3)

        # - - - Loading Bar Information - - -
        # A function that accepts a number to set the loading bar screen
        self.loading_bar = loading_bar_provider
        # How many cells should be calculated before the loading bar is updated
        self.update_every = 10000
        # How much this current batch has progressed; gets reset after 'update_every'
        self.batch = 0
        # How many cells have been completed in total
        self.completed = 0
        # Saving the total number of cells to save compute
        self.total = self.width * self.height

    # Functions that wrap coordinates into the world coordinate system.
    def ix(self, x):
        """Wrap this x-value into an integer value into the world coordinate system."""
        return int(x + self.width) % self.width
    def iy(self, y):
        """Wrap this y-value into an integer value into the world coordinate system."""
        return int(y + self.height) % self.height

    # Functions that automatically increment coordinates and wrap them into the world coordinate system
    def nx(self, x, incr):
        """Increment this x-value and wrap it back into the world coordinate system."""
        return (x + incr + self.width) % self.width
    def ny(self, y, incr):
        """Increment this y-value and wrap it back into the world coordinate system."""
        return (y + incr + self.height) % self.height


    # Functions that return the value that would be located at this wrapped coordinate
    def r(self, a_map, x, y):
        """Return the value on a_map that would be found at pt.
        Automatically formats the point to the world coordinate system."""
        return a_map[self.ix(x)][self.iy(y)]
    def rn(self, a_map, x, y, incr_x, incr_y):
        """Return the value on a_map that would be found at pt, incremented by another point, incr.
        Automatically formats the point to the world coordinate system."""
        return a_map[int(self.nx(x, incr_x))][int(self.ny(y, incr_y))]
    def rx(self, a_map, x, y, incr):
        """Return the value on a_map that would be found at pt, with its x-value incremented by incr.
        Automatically formats the point to the world coordinate system."""
        return a_map[self.nx(x, incr)][y]
    def ry(self, a_map, x, y, incr):
        """Return the value on a_map that would be found at pt, with its x-value incremented by incr.
        Automatically formats the point to the world coordinate system."""
        return a_map[x][self.ny(y, incr)]

    # Functions that set the value at this wrapped coordinate
    def set(self, a_map, x, y, val):
        """Set the value at pt wrapped into the world coordinate system."""
        a_map[self.ix(x)][self.iy(y)] = val
    def setn(self, a_map, x, y, incr_x, incr_y, val):
        """Set the value at pt, incremented by a pt, wrapped into the world coordinate system."""
        a_map[int(self.nx(x, incr_x))][int(self.ny(y, incr_x))] = val
    def setx(self, a_map, x, y, incr, val):
        """Set the value at pt, with its x-value incremented, wrapped into the world coordinate system."""
        a_map[self.nx(x, incr)][y] = val
    def sety(self, a_map, x, y, incr, val):
        """Set the value at pt, with its y-value incremented, wrapped into the world coordinate system."""
        a_map[x][self.ny(y, incr)] = val

    def get_closest_alternate(self, target_x, target_y, input_x, input_y):
        """When world coordinates can wrap around, multiple wrappings are possible that can bring the coordinate
            closer or farther away from a point.
        This function returns the wrapping of the input that is closest to the target coordinate.
        Useful for finding the proper distance between the two points."""
        w = self.width
        h = self.height
        alt_x = input_x - w * (input_x - target_x > w / 2) + w * (target_x - input_x > w / 2)
        alt_y = input_y - h * (input_y - target_y > h / 2) + h * (target_y - input_y > h / 2)
        return alt_x, alt_y
    def get_distance(self, x1, y1, x2, y2):
        """Calculate the distance between two points when the world coordinates wrap around."""
        ax, ay = self.get_closest_alternate(x1, y1, x2, y2)
        return math.sqrt((ax - x1) ** 2 + (ay - y1) ** 2)

    # Loading bar functions
    def loading_bar_reset(self):
        """Reset the generator's progress on the loading bar to 0."""
        self.batch = 0
        self.completed = 0
    def loading_bar_update(self):
        """Send an update to the loading bar by incrementing by an entire column."""
        # Update both the completed and the batch counts
        self.completed += self.height
        self.batch += self.height
        # If the batch has reached the update requirement, reset the batch and activate the loading bar
        if self.batch > self.update_every:
            self.batch %= self.update_every
            self.loading_bar(self.completed / self.total)

    def lines(self, plate_map, count=1, line_value=-1, granularity=3000, noise=Simplex2D(0.6, 2, 5, 0.18, 6)):
        """Create random, closed loop lines on a plate map.

        Args:
            plate_map (int np.array): The map that will recieve the lines.
            count (int): The number of lines to create.
            line_value (int): The value to use for each line.
            granularity (int): The level of detail to use.
                Larger values translate to finer detail.
            noise (Simplex2D): The noise to add to each line:

                - scale (float): The size of the largest waveform in the noise.
                    Smaller values translate to more rapid oscillations.
                - amplitude (float): How big the waveform in the noise is.
                    Larger values translate to bigger changes in each oscillation.
                - octaves (int): The number of octaves to use in the noise.
                - persistence (float): How much each new octave persists in the noise.
                - lacunarity (int): How much the frequency of each new octave is increased."""
        random.seed(self.seed)
        noise.dim(granularity, granularity)

        # Make a number of lines
        for c in range(count):

            # For each line, start at a random point
            p = (random.randint(0,self.width-1),random.randint(0,self.height-1))

            # Use two 1d slices of simplex noise to create a randomized line in the map space.
            # The seed is based on the point with/without an added value to guarantee that the two noises are different
            noise_xseed = p[0] * self.height + p[1]
            noise_yseed = p[0] * self.height + p[1] + random.randint(1, 255)
            prev_x = p[0] + self.width * noise(0, 0, noise_xseed)
            prev_y = p[1] + self.height * noise(0, 0, noise_yseed)

            # Sample the noise at a number of points
            for l in range(1, granularity + 1):
                x = p[0] + self.width * noise(l, 0, noise_xseed)
                y = p[1] + self.height * noise(l, 0, noise_yseed)

                # Use lerping to guarantee that each sampled point is connected.
                # The taxicab distance between each point calibrates the number of lerped points
                dx = abs(x - prev_x)
                dy = abs(y - prev_y)
                dl = math.ceil(dx+dy+2)
                for i in range(dl):
                    ix = i/dl*prev_x + (1-i/dl)*x
                    iy = i/dl*prev_y + (1-i/dl)*y
                    plate_map[int(self.nx(ix, 0)), int(self.ny(iy, 0))] = line_value

                # Keep track of the previous point to perform the lerp
                prev_x = x
                prev_y = y



    def plates(self, plate_map, empty_tile=0, edge_value=-1, temp_chosen_value=-2, min_size=0):
        """Transform a map with lines into a map with plates of same-numbered cells.

        Args:
            plate_map (int np.array): The map that has lines to be transformed into plates.
            empty_tile (int): The value to replace on the map as an empty tile.
            edge_value (int): The value that will be detected as the edge tile.
            temp_chosen_value (int): The value that will be used as a temporary chosen tile.
            min_size (int): The minimum number of tiles in the plates.

        Returns:
            An array with summarized plate information:
            [plate_id, num_of_tiles, (origin_coordinate)]"""

        # Fill function designed to fill all instances of the replace_number in a region, and replace the edges of each plate
        # Returns the number of tiles affected
        def fill(f_x, f_y, fill_number, replace_number=empty_tile):
            affected = 0
            q = [(f_x, f_y)]
            # Create a queue starting with the fill origin (f_x, f_y)
            while q:
                p_x, p_y = q.pop()
                affected += 1
                plate_map[p_x][p_y] = fill_number

                # For each point in the queue, check the N,S,E,W tiles
                # just set the tile if its an edge tile - add them to the queue if they match the fill_number
                # using a temporary tile number (temp_chosen_tile) to prevent duplicate tiles entering the queue
                tile = self.rx(plate_map, p_x, p_y, 1)
                if tile == edge_value:
                    affected += 1
                    self.setx(plate_map, p_x, p_y, 1, fill_number)
                if tile == replace_number:
                    q.append((self.nx(p_x, 1), p_y))
                    self.setx(plate_map, p_x, p_y, 1, temp_chosen_value)

                tile = self.rx(plate_map, p_x, p_y, -1)
                if tile == edge_value:
                    affected += 1
                    self.setx(plate_map, p_x, p_y, -1, fill_number)
                if tile == replace_number:
                    q.append((self.nx(p_x, -1), p_y))
                    self.setx(plate_map, p_x, p_y, -1, temp_chosen_value)

                tile = self.ry(plate_map, p_x, p_y, 1)
                if tile == edge_value:
                    affected += 1
                    self.sety(plate_map, p_x, p_y, 1, fill_number)
                if tile == replace_number:
                    q.append((p_x, self.ny(p_y, 1)))
                    self.sety(plate_map, p_x, p_y, 1, temp_chosen_value)

                tile = self.ry(plate_map, p_x, p_y, -1)
                if tile == edge_value:
                    affected += 1
                    self.sety(plate_map, p_x, p_y, -1, fill_number)
                if tile == replace_number:
                    q.append((p_x, self.ny(p_y, -1)))
                    self.sety(plate_map, p_x, p_y, -1, temp_chosen_value)
            return affected


        # Go through each x,y value. If it is not empty, start a fill process.
        # Then, collect the plate information
        plates = []

        # p is used for the tile id. Make it one more than the empty tile to prevent a circular fill process
        p = empty_tile + 1
        self.loading_bar_reset()
        for x in range(self.width):
            self.loading_bar_update()
            for y in range(self.height):
                if plate_map[x][y] != empty_tile: continue
                aff = fill(x,y,p)
                plates += [[p, aff, (x,y)]]
                p += 1

        # Go through each plate and merge any plates that are too small
        removal = []
        if p > 2:
            for plate in plates:
                if plate[1] < min_size:

                    removal.append(plate[0] - 1)
                    x,y = plate[2]

                    # In order to merge plates, go in a random direction and find a different plate to merge with
                    dx,dy = 0, 0
                    while not (dx or dy):
                        dx = random.randint(-1,1)
                        dy = random.randint(-1,1)
                    n = plate[0]
                    while n == plate[0] or n == edge_value:
                        x += dx
                        y += dy
                        n = self.r(plate_map, x, y)

                    # Once a suitable plate is found, fill the old plate in with the new id, and add the affected tiles
                    aff = fill(plate[2][0], plate[2][1], self.r(plate_map, x, y), replace_number=plate[0])
                    plates[self.r(plate_map, x, y) - 1][1] += aff

        # Finally, go in reversed order (to make things simpler) and pop the replaced plates
        for i in reversed(removal):
            plates.pop(i)

        # Now that there are empty spaces in the numbering of the plates,
        # Go through and renumber both the plates and the map tiles so that they are consecutive
        for i, plate in enumerate(plates):
            n = plate[0]
            if i+1 == n: continue
            plates[i][0] = i+1
            fill(plate[2][0], plate[2][1], i + 1, replace_number=n)

        # To enforce this numbering, any tiles that do not have a number in the range (1, max_plate)
        # will become any of their valid neighbors
        # For edge tiles, this will be a NSEW tile
        # For invalid numbers, this will be the last safe tile that was processed
        max_plate = len(plates)
        last_safe = 1
        for x in range(self.width):
            for y in range(self.height):

                if plate_map[x][y] == edge_value:
                    options = []
                    tile = self.rx(plate_map, x, y, 1)
                    if tile != edge_value: options.append(tile)
                    tile = self.rx(plate_map, x, y, -1)
                    if tile != edge_value: options.append(tile)
                    tile = self.ry(plate_map, x, y, 1)
                    if tile != edge_value: options.append(tile)
                    tile = self.ry(plate_map, x, y, -1)
                    if tile != edge_value: options.append(tile)
                    if options: plate_map[x][y] = random.choice(options)
                    else: plate_map[x][y] = 1

                if plate_map[x][y] > max_plate: plate_map[x][y] = last_safe
                else: last_safe = plate_map[x][y]

        # Return the plate information so that future functions can use
        self.loading_bar(1)
        return plates

    def random_land_plates(self, plates, land_proportion):
        """Using plate information, randomly assign land plates based on land_proportion.

        Args:
            plates (list): A list of plate information.
            land_proportion (float): The ratio of land to ocean.

        Returns:
            Boolean list of plates selected to be land."""
        random.seed(self.seed * 3)

        # By default, set all plates to ocean
        # There are two buffer values because land plates start at 1 and idk lol
        land_plates = [False] * (len(plates) + 2)
        land = 0
        target_land_amount = self.width * self.height * land_proportion

        # Pick a number from the list of plates and make it land, then remove that number from the list
        # Keep doing this until we reach our target land amount
        pl = list(range(len(plates)))
        while land < target_land_amount and pl:
            n = random.choice(pl)
            land_plates[n + 1] = True
            land += plates[n][1]
            pl.remove(n)
        return land_plates

    def centralized_land_plates(self, plates, land_proportion, centers = 1, irregularity = 0, noise=Simplex2D(0.5, -1, 5, 0.4, 3), override_points=None):
        """Using plate information, assign land plates based on how close they are to random points.

        Args:
            plates (list): A list of plate information.
            land_proportion (float): The proportion of land tiles in the map
            centers (int): The number of centers to randomly assign
            irregularity (float): How irregular the assignment measures the distance of the point.
                0: near circular <-> 1: random simplex distribution
            noise (Simplex2D): The noise settings for the distance calculation
                * note: amplitude is set based on irregularity
            override_points (list): A list of points to use instead of randomly
        """
        random.seed(self.seed * 4)
        noise.dim(self.width, self.height)

        # Start with all plates as ocean plates
        # Track the amount of land that is used, increment until we reach a target land amount based on the land_proportion
        land_plates = [False] * (len(plates) + 2)
        land = 0
        target_land_amount = self.width * self.height * land_proportion

        # Assign under-the-hood noise parameters
        # noise amplitude is based off the approximation for the max_distance points can achieve on the torus
        # this value is multiplied by the irregularity to find the max distance we would want the noise function to achieve without interfering with another point's distance calculation
        noise.amplitude = (irregularity * math.sqrt(self.width ** 2 + self.height ** 2) * 0.7598 / math.sqrt(centers))**2
        seed_offset = random.randint(0, 255)

        # Create a list of the x and y values of the points to get the distance from
        # Either provided or randomly assigned
        point_x = []
        point_y = []
        if override_points:
            for point in override_points:
                point_x.append(point[0])
                point_y.append(point[1])
        else:
            for c in range(centers):
                point_x.append(random.randint(0,self.width))
                point_y.append(random.randint(0,self.height))

        # Get the closest distance on the torus
        # Get the distance of each point, plus a noise value, and choose the smallest distance as the distance to sort the plates
        def get_closest_torus_distance(p):
            min_distance = math.inf
            for c in range(centers):
                px, py = self.get_closest_alternate(point_x[c], point_y[c], p[0], p[1])
                distance = (point_x[c] - px) ** 2 + (point_y[c] - py) ** 2 + noise(p[0], p[1], self.seed + seed_offset)
                if distance < min_distance: min_distance = distance
            return min_distance
        plates.sort(key= lambda plate: get_closest_torus_distance(plate[2]))

        # After all plates are sorted, keep choosing the plates that are the closest until either
        # we have run out of plates or we have reached the target land amount
        i = 0
        pl = len(plates)
        while i < pl and land < target_land_amount:
            plate_id, size, pt = plates[i]
            land_plates[plate_id] = True
            land += size
            i += 1

        return land_plates

    # Size 400: scale=0.25, lines=10, alt_lacun=3, ang_lacun=1
    # Size 1000: scale=0.1, lines=20, alt_lacun=5, ang_lacun=3
    def continental(self, height_map, plate_map, land_plates, height, ocean_multiplier=0.5, smooth_range=10, lateral_scale=0.5, noise=Simplex2D(0.4, 1.3, 7, 0.6, 2.4), offset_radius_noise=Simplex2D(0.4, 1, 5, 0.7, 3), offset_angle_noise=Simplex2D(0.4, 1, 5, 0.8, 2)):
        """Creates the heightmap for continents.

        Args:
            height_map (np.array): The height to be created.
            plate_map (np.array): The plate map to reference.
            land_plates (boolean[]): Which plates will be land plates.
            height (int): The maximum height to achieve.
            ocean_multiplier (float): How much lower oceans will be relative to land.
            smooth_range (int): how far the program will search to smooth the boundaries between ocean and land plates.
            lateral_scale (float): How much thinner the perpendicular direction will be considered for the smoothness.
            noise (Simplex2D): The noise settings for the land generation.
            offset_radius_noise (Simplex2D): The noise settings for radial offset from the current coordinate.
            offset_angle_noise (Simplex2D): The noise settings for angular offset from the current coordinate."""
        random.seed(self.seed * 5)
        noise.dim(self.width, self.height)
        offset_radius_noise.dim(self.width, self.height)
        offset_angle_noise.dim(self.width, self.height)
        angle_bias = random.uniform(0, 2 * math.pi)
        self.loading_bar_reset()

        # Use each plate's travel direction to inform how the smoothness calculation will be made
        # Count the land tiles forwards, backwards, left, and right of every tile,
        # with the left and right sides scaled by the lateral scale. This is done for a whole plate at a time
        land = np.array(land_plates, dtype=int)[plate_map].ravel()
        land_count = land.copy()
        for plate, tiles in self.tiles_by_plate(plate_map):
            dx, dy = self.plate_dir(plate)
            for d in range(smooth_range):
                for step_x, step_y in ((dx * d, dy * d), (-lateral_scale * dy * d, lateral_scale * dx * d),
                                       (-dx * d, -dy * d), (lateral_scale * dy * d, -lateral_scale * dx * d)):
                    land_count[tiles] += land[self.step_tiles(tiles, step_x, step_y)]

        # This multiplier will be used to scale up the heightmap to the desired height / ocean height
        multiplier = land_count.reshape(self.width, self.height) / (smooth_range * 4 + 1)
        multiplier = (1 - multiplier) * ocean_multiplier + multiplier

        # Go through each column and calculate the noise values for the height map
        all_y = np.arange(self.height)
        for x in range(self.width):
            self.loading_bar_update()
            column = np.full(self.height, x)

            # Create a noise-based offset to the current coordinate
            # This creates whispy, valley like structures and irregularities in the heightmap, adding variety
            offset_r = 20 * offset_radius_noise.clamped_many(column, all_y, self.seed * 5)
            offset_th = 2 * offset_angle_noise.clamped_many(column, all_y, self.seed * 5 + 1) + angle_bias
            offset_x = offset_r * np.array([math.cos(th) for th in offset_th.tolist()])
            offset_y = offset_r * np.array([math.sin(th) for th in offset_th.tolist()])

            # Add the height calculation to the height map for each point
            altitude = 0.5 * (1 + noise.clamped_many(column + offset_x, all_y + offset_y, self.seed * 5)) + 0.1
            altitude = np.array([int((height - 1) * a**1.5) for a in altitude.tolist()])
            height_map[x] = height_map[x] + np.clip(multiplier[x] * altitude, 0, cfg.height_limit)
        self.loading_bar(1)

    def plate_dir(self, plate):
        """Quick, standardized method for finding randomized plate directions. Always returns a vector of length 1."""
        # A separate generator is used so that looking up a direction doesn't reset everyone else's randomness
        angle = random.Random(int(plate) * self.seed).uniform(0, 2 * math.pi)
        return math.cos(angle), math.sin(angle)

    def tiles_by_plate(self, plate_map):
        """List every plate with the indices of its tiles on the flattened map (index = x * height + y)."""
        plates = np.asarray(plate_map).ravel()
        by_plate = np.argsort(plates, kind="stable")
        starts = np.flatnonzero(np.diff(plates[by_plate])) + 1
        return [(plates[tiles[0]], tiles) for tiles in np.split(by_plate, starts)]

    def step_tiles(self, tiles, step_x, step_y):
        """Move tile indices of the flattened map by a step, wrapping around the map."""
        # Work out where each column and row ends up, then look up the tiles in those
        to_x = self.nx(np.arange(self.width), step_x).astype(int) * self.height
        to_y = self.ny(np.arange(self.height), step_y).astype(int)
        tile_x, tile_y = np.divmod(tiles, self.height)
        return to_x[tile_x] + to_y[tile_y]

    def tectonics(self, tectonic_map, plate_map, check_range=3, diverging_value=1, diverging_interior_value=2, divergence_threshold=0, converging_value=-1, converging_interior_value=-2, convergence_threshold=0):
        """Generates a plate boundary map highlighting where the plates converge and diverge.
        Useful for identifying good canidates for mountain ranges.

        Args:
            tectonic_map (np.array): The tectonic map to be generated.
            plate_map (np.array): The map that has all the plates.
            check_range (int, optional): The range for each tile to check if it is close to a plate boundary.
            diverging_value (int, optional): The value that tags tiles for moving apart.
            diverging_interior_value(int, optional): The value that tags tiles that are inside a region of apart values.
            divergence_threshold (int, optional): The cosine of the angle for how far apart the two angles have to be in order to be considered diverging.
            converging_value (int, optional): The value that tags tiles for converging together.
            converging_interior_value(int, optional): The value that tags tiles that are inside a region of converging values.
            convergence_threshold(int, optional): The cosine of the angle for how close together the two angles have to be in order to be considered converging."""
        self.loading_bar(0)
        plates = np.asarray(plate_map).ravel()
        forward_plate = plates.copy()
        behind_plate = plates.copy()

        # Go forwards and backwards from every tile along the direction its plate moves in to look for other plates
        # If we get a hit, we might have a candidate for a convergence or divergence
        # We start from far away to close so that we end up with the closest plate
        groups = self.tiles_by_plate(plate_map)
        for plate, tiles in groups:
            dx, dy = self.plate_dir(plate)
            for d in range(check_range, 0, -1):
                for found, sign in ((forward_plate, 1), (behind_plate, -1)):
                    reached = plates[self.step_tiles(tiles, sign * dx * d, sign * dy * d)]
                    found[tiles] = np.where(reached != plate, reached, found[tiles])
        self.loading_bar(0.5)

        # The dot product of two plates' directions is the cosine of the angle between their movements
        plate_ids = np.array([plate for plate, _ in groups])
        directions = np.array([self.plate_dir(plate) for plate in plate_ids])
        here = directions[np.searchsorted(plate_ids, plates)]
        forward_angle = (here * directions[np.searchsorted(plate_ids, forward_plate)]).sum(axis=1)
        behind_angle = (here * directions[np.searchsorted(plate_ids, behind_plate)]).sum(axis=1)

        # Moving against the plate in front means converging; moving against the plate behind means diverging
        shape = (self.width, self.height)
        converging = ((forward_plate != plates) & (forward_angle < convergence_threshold)).reshape(shape)
        diverging = ((behind_plate != plates) & (behind_angle < divergence_threshold)).reshape(shape)
        tectonic_map[converging] = converging_value
        tectonic_map[diverging] = diverging_value

        # Finally, label the interior tiles, which have the same value on all four sides
        # (Used for vertices in the mountain generation)
        original = np.array(tectonic_map)
        same_around = np.ones(shape, dtype=bool)
        for step, axis in ((1, 0), (-1, 0), (1, 1), (-1, 1)):
            same_around &= np.roll(original, step, axis=axis) == original
        tectonic_map[same_around & (original == converging_value)] = converging_interior_value
        tectonic_map[same_around & (original == diverging_value)] = diverging_interior_value
        self.loading_bar(1)

    def apply_tectonic_effects(self, height_map, tectonic_map, min_height, max_height, mountain_generation_probability=1, valley_generation_probability=1):
        """A function that does all tectonic effect functions at once.

        Args:
            height_map (np.array): The height map to apply the tectonic effects to.
            tectonic_map (np.array): The tectonic map to reference for tectonic effects.
            min_height (int): The minimum height allowed for any generated tectonic effect.
            max_height (int): The maximum height allowed for any generated tectonic effect.
            mountain_generation_probability (float, optional): The probability of generating mountains per each mountain range.
            valley_generation_probability (float, optional): The probability of generating valleys per each valley range."""

        # Get the ranges
        mountain_ranges = self.identify_ranges(tectonic_map)
        valley_ranges = self.identify_ranges(tectonic_map, 3, 1, 2, 3, 4, 5)

        # Then create the effects
        self.generate_all_ranges(height_map, mountain_ranges, min_height, max_height, mountain_generation_probability, mean_amplitude=40)
        self.generate_all_ranges(height_map, valley_ranges, min_height, max_height, valley_generation_probability, multiplier=-1, seed_offset=1, mean_amplitude=40)

    def identify_ranges(self, tectonic_map, min_range_length=3, undiscovered_region_value=-1, undiscovered_interior_value=-2, discovered_region_value=-3, discovered_interior_value=-4, vertex_value=-5):
        """A function that identifies the ranges of tectonic effects.
        Works with both mountains and valleys.

        Args:
            tectonic_map (np.array): The tectonic map to reference for tectonic effects.
            min_range_length (int, optional): The minimum length of a chain to be identified as a valid range.
            undiscovered_region_value (int, optional): The value to use as an undiscovered region.
            undiscovered_interior_value (int, optional): The value to use as an undiscovered interior.
            discovered_region_value (int, optional): The value to use as an discovered region.
            discovered_interior_value (int, optional): The value to use as an discovered interior.
            vertex_value (int, optional): The value to label the map when a proper vertex of the range is found."""
        activity_ranges = []
        starts = np.argwhere(np.asarray(tectonic_map) == undiscovered_interior_value).tolist()
        region_values = {undiscovered_region_value, undiscovered_interior_value, discovered_region_value, discovered_interior_value, vertex_value}
        # Single tiles are much faster to read and write in a plain list, so the labels are copied back at the end
        tiles = np.asarray(tectonic_map).tolist()

        def distance_squared(a, b):
            """The squared distance between two tiles when the world coordinates wrap around."""
            bx, by = self.get_closest_alternate(a[0], a[1], b[0], b[1])
            return (a[0] - bx) ** 2 + (a[1] - by) ** 2

        def is_connected(a, b):
            """Check if the straight line between two tiles stays within the region.
            We lerp between the two points and check where we land."""
            bx, by = self.get_closest_alternate(a[0], a[1], b[0], b[1])
            steps = math.ceil(math.hypot(a[0] - bx, a[1] - by) * 1.415)
            for step in range(1, steps):
                t = step / steps
                if tiles[self.ix(bx * t + a[0] * (1 - t))][self.iy(by * t + a[1] * (1 - t))] not in region_values: return False
            return True

        # Go through all the locations that are good starting points and flood the region around each of them
        # Then, identify the essential elements of its ranges, and return them as a nice list of range vertices
        for start_x, start_y in starts:
            # Only start if this interior tile hasn't become part of another region yet
            if tiles[start_x][start_y] != undiscovered_interior_value: continue
            tiles[start_x][start_y] = discovered_interior_value
            q = deque([(start_x, start_y)])
            # A region that branches or loops gets a separate chain for every branch
            chains = []
            while q:
                tile = q.popleft()
                x, y = tile
                for dx, dy in [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]:
                    nx, ny = self.nx(x, dx), self.ny(y, dy)
                    if tiles[nx][ny] == undiscovered_region_value:
                        tiles[nx][ny] = discovered_region_value
                        q.append((nx, ny))
                    elif tiles[nx][ny] == undiscovered_interior_value:
                        tiles[nx][ny] = discovered_interior_value
                        q.append((nx, ny))

                # Only interior tiles can be vertices; everything else is just part of the region
                if tiles[x][y] != discovered_interior_value: continue
                tiles[x][y] = vertex_value

                # Find the closest end of any chain that can be reached without leaving the region
                # end is 0 for the front of the chain and -1 for the back
                ends = [(distance_squared(tile, chain[end]), n, end) for n, chain in enumerate(chains) for end in (-1, 0)]
                for _, n, end in sorted(ends):
                    if is_connected(tile, chains[n][end]): break
                else:
                    # This tile can't be reached from any chain, so it is the start of a new branch
                    chains.append([tile])
                    continue
                chain = chains[n]

                # All the essential vertices only share a line inside the region with their previous vertex
                # If the vertex before the end also connects to this tile, then the end is redundant and gets replaced
                # Otherwise, the end is essential and this tile is added after it
                if len(chain) > 1 and is_connected(tile, chain[1 if end == 0 else -2]):
                    tiles[chain[end][0]][chain[end][1]] = discovered_region_value
                    chain[end] = tile
                elif end == 0 and len(chain) > 1: chain.insert(0, tile)
                else: chain.append(tile)

            # Once all this has been done for the region, add the chains that are long enough to our growing list
            activity_ranges += [chain for chain in chains if len(chain) >= min_range_length]

        tectonic_map[:] = tiles
        return activity_ranges

    def generate_all_ranges(self, map, range_list, min_height, max_height, generation_chance=1, multiplier=1, min_amplitude=15, max_amplitude=50, mean_amplitude=25, std_dev_amplitude=10, seed_offset=0):
        """Go through a list of tectonic ranges and apply all effects.

        Args:
            map (np.array): The map to apply the effects to.
            range_list (list): The ranges of where the effects will be applied.
            min_height (int): The minimum height to allow the map to become.
            max_height (int): The maximum height to allow the map to be become.
            generation_chance (int): The chance of generating the effects per range of points.
            multiplier (int): The multiplier to apply the effects per range of points (Is it a mountain 1 or valley -1 range?)
            min_amplitude (int): The minimum amplitude to apply the effects per range of points.
            max_amplitude (int): The maximum amplitude to apply the effects per range of points.
            mean_amplitude (int): The mean amplitude to apply the effects per range of points.
            std_dev_amplitude (int): The standard deviation to apply the effects per range of points.
            seed_offset (int): The seed offset to apply to the random seeding."""
        random.seed(self.seed * 10 + seed_offset)
        total = len(range_list)
        n = 0

        # Go through the entire range list and identify each individual range
        for points_of_interest in range_list:
            self.loading_bar(n/total)
            n += 1
            # If this does not pass the generation chance, don't bother doing any computation for this range
            if random.random() >= generation_chance: continue

            # Otherwise, generate the curve that runs through all the points of the range.
            # Determine a randomly determined amplitude for how tall and wide the range of effect will be
            amplitude = int(
                clamp(random.normalvariate(mean_amplitude, std_dev_amplitude), min_amplitude, max_amplitude))
            self.generate_range(map, points_of_interest, min_height, max_height, multiplier, max_effect=amplitude, effect_noise=Simplex2D(0.05, 0.6 * amplitude, 4, 0.4, 2), magnitude_noise=Simplex2D(0.05, 0.7 * amplitude, 4, 0.4, 2), seed_offset=seed_offset + n*2)
        self.loading_bar(1)

    def generate_range(self, map, points, min_height, max_height, multiplier, max_effect=20, sea_erosion=0.8, effect_noise=Simplex2D(0.05, 10, 4, 0.4, 2), magnitude_noise=Simplex2D(0.05, 20, 4, 0.4, 2), seed_offset=0):
        """Raise or lower the map along the line that runs through a list of points. The increase/decrease is based on how far away tiles are from the closest part of the line, and is randomly modulated both in the distance calculation (effect_noise) and the magnitude of the effect (magnitude_noise). Every tile is changed at most once, so the corners of the line don't get extra height.

        Args:
            map (np.array): The map to apply the effects to.
            points (list): The (x, y) points that the range runs through.
            min_height (int): The minimum height to allow the map to be become.
            max_height (int): The maximum height to allow the map to be become.
            multiplier (int): The multiplier to apply the effects (1 for mountains, -1 for valleys).
            max_effect (double): The maximum distance away that will be affected, before the noise bends the shape.
            sea_erosion (double): The scaling that will be applied to sea tiles.
            effect_noise (Simplex2D): The noise that will be applied to the distance calculation. This makes the shape of the effect irregular and more natural-looking.
            magnitude_noise (Simplex2D): The noise that will be applied to the magnitude of the change to the tiles. Its amplitude is the largest possible change in height.
            seed_offset (int): Changes the noise, so that each range gets its own shape."""
        effect_noise.dim(self.width, self.height)
        magnitude_noise.dim(self.width, self.height)
        noise_seed = self.seed * 11 + seed_offset
        shape = (self.width, self.height)

        # Strict effect is used in the magnitude calculation for how far the tile is away from the line
        strict_effect = max_effect - effect_noise.amplitude
        # The noise can move a tile this much closer to the line, so tiles further away than this are never affected
        reach = strict_effect + math.sqrt(2) * effect_noise.amplitude

        def nearby(middle, length, size):
            """List the coordinates that can be reached from one segment along one axis, without wrapping them.
            These are centered on the segment so that every tile is included once, in the spot closest to it."""
            half = min(length / 2 + reach, (size - 1) / 2)
            first = math.ceil(middle - half)
            return np.arange(first, first + min(math.floor(middle + half) - first + 1, size))

        # To save compute, only look at the tiles around each segment instead of at the entire map
        segments = []
        in_reach = np.zeros(shape, dtype=bool)
        for start, end in zip(points, points[1:]):
            end = self.get_closest_alternate(start[0], start[1], end[0], end[1])
            xs = nearby((start[0] + end[0]) / 2, abs(end[0] - start[0]), self.width)
            ys = nearby((start[1] + end[1]) / 2, abs(end[1] - start[1]), self.height)
            xs, ys = [a.ravel() for a in np.meshgrid(xs, ys, indexing="ij")]
            close = point_segment_distance_many(xs, ys, *start, *end) < reach
            xs, ys = xs[close], ys[close]
            tiles = (xs % self.width, ys % self.height)
            in_reach[tiles] = True
            segments.append((start, end, xs, ys, tiles))

        # The noise is only calculated once per tile, even when several segments reach it
        tile_x, tile_y = np.nonzero(in_reach)
        offset_x, offset_y = np.zeros(shape), np.zeros(shape)
        offset_x[in_reach] = effect_noise.many(tile_x, tile_y, noise_seed)
        offset_y[in_reach] = effect_noise.many(tile_x, tile_y, noise_seed + 1)

        # Find how far away each tile, plus some noise, is from the closest segment
        closeness_to_line = np.full(shape, np.inf)
        for start, end, xs, ys, tiles in segments:
            distance = point_segment_distance_many(xs + offset_x[tiles], ys + offset_y[tiles], *start, *end)
            closeness_to_line[tiles] = np.minimum(closeness_to_line[tiles], distance)

        # sea_erosion and the distance are combined to find the overall effect, and the noise decides how tall it is
        affected = np.nonzero(closeness_to_line < strict_effect)
        heights = map[affected]
        erosion = np.where(heights < cfg.tides, sea_erosion, 1) * (1 - closeness_to_line[affected] / strict_effect)**2
        # Keep the noise at its natural -1 to 1 size while offsetting it, and only then scale it up to the full magnitude
        unscaled = np.clip(magnitude_noise.many(*affected, noise_seed + 2) / magnitude_noise.amplitude, -1, 1)
        magnitude = magnitude_noise.amplitude * 0.5 * (1 + unscaled)
        # Round instead of cutting off the decimals, otherwise valleys would be lowered more than mountains are raised
        map[affected] = np.clip(np.rint(heights + multiplier * erosion * magnitude), min_height, max_height)

    def generate_volcanoes(self, height_map, tectonic_map, min_height, max_height, converging_density=0.0007, diverging_density=0.0004, min_spacing=25, shape_noise=Simplex2D(0.05, 1, 4, 0.5, 2)):
        """Generate volcanoes along the plate boundaries of a tectonic map.

        Converging plates create tall, steep cones, and diverging plates create low, wide shield volcanoes.
        Volcanoes are added on top of the terrain, so the ones that start in the sea can become islands.
        The tectonic map isn't changed, and it can be used before or after apply_tectonic_effects.

        Args:
            height_map (np.array): The height map to add the volcanoes to.
            tectonic_map (np.array): The tectonic map. Negative tiles are converging and positive tiles are diverging.
            min_height (int): The minimum height allowed for any volcano tile.
            max_height (int): The maximum height allowed for any volcano tile.
            converging_density (float): How many volcanoes to create for each converging tile.
            diverging_density (float): How many volcanoes to create for each diverging tile.
            min_spacing (float): The minimum distance between the centers of two volcanoes.
            shape_noise (Simplex2D): The noise that makes the outline of the volcanoes irregular.

        Returns:
            List of the volcanoes that were created, as (x, y, radius)."""
        random.seed(self.seed * 14)
        shape_noise.dim(self.width, self.height)
        tectonic_map = np.asarray(tectonic_map)
        self.loading_bar(0)

        # Each type has its tiles, its density, its range of radii and heights, and how steep it gets towards the top
        types = [(tectonic_map < 0, converging_density, (10, 18), (25, 45), 1.6),
                 (tectonic_map > 0, diverging_density, (14, 24), (12, 22), 1.0)]

        # Pick random boundary tiles, skipping the ones that are too close to another volcano
        volcanoes = []
        for boundary, density, radius_range, height_range, steepness in types:
            candidates = np.argwhere(boundary).tolist()
            random.shuffle(candidates)
            remaining = round(len(candidates) * density)
            for x, y in candidates:
                if remaining <= 0: break
                if any(self.get_distance(x, y, other[0], other[1]) < min_spacing for other in volcanoes): continue
                volcanoes.append((x, y, random.uniform(*radius_range), random.uniform(*height_range), steepness))
                remaining -= 1

        for n, (x, y, radius, height, steepness) in enumerate(volcanoes):
            self.loading_bar(n / len(volcanoes))

            # Only look at the tiles that the volcano can reach, including how far the noise can stretch it
            stretch = 0.25 * radius
            reach = math.ceil(radius + 2 * math.sqrt(2) * stretch)
            dx = np.arange(min(2 * reach + 1, self.width)) - min(reach, self.width // 2)
            dy = np.arange(min(2 * reach + 1, self.height)) - min(reach, self.height // 2)
            dx, dy = [a.ravel() for a in np.meshgrid(dx, dy, indexing="ij")]
            tiles = ((x + dx) % self.width, (y + dy) % self.height)

            # Use noise to bend the distance to the center. The bend at the center itself is taken out again,
            # so that the crater stays on the boundary tile that was picked
            center = np.flatnonzero((dx == 0) & (dy == 0))[0]
            bend_x = stretch * shape_noise.clamped_many(*tiles, self.seed * 14 + 2 * n)
            bend_y = stretch * shape_noise.clamped_many(*tiles, self.seed * 14 + 2 * n + 1)
            distance = np.hypot(dx + bend_x - bend_x[center], dy + bend_y - bend_y[center]) / radius

            # The slope rises towards the rim of the crater, and the crater sinks back down towards the center
            rim = 0.2
            rim_height = (1 - rim) ** steepness
            in_crater = distance < rim
            crater_depth = 0.3 * height
            ground = height_map[tiles]

            # Lower volcanoes that would be taller than the map allows, otherwise their tops would be cut off flat
            height = min(height, max(max_height - ground[in_crater].max(), 0) / rim_height)
            slope = height * np.clip(1 - distance, 0, 1) ** steepness
            crater = height * rim_height - crater_depth * (1 - (distance / rim) ** 2)
            change = np.where(in_crater, crater, slope)

            affected = distance < 1
            tiles = (tiles[0][affected], tiles[1][affected])
            height_map[tiles] = np.clip(np.rint(ground[affected] + change[affected]), min_height, max_height)
        self.loading_bar(1)
        return [(x, y, radius) for x, y, radius, _, _ in volcanoes]

    def generate_lava_flows(self, height_map, volcanoes, max_flows=4, flow_length=(15, 60), width_chance=0.5):
        """Fill the craters of volcanoes with lava and let it flow down their sides. Lava tiles use the volcano biome.

        Lava always spreads to the lowest tile it can reach, so it runs downhill, and if it gets stuck in a dip
        it fills the dip until it spills over. A flow ends when it runs out of lava or reaches the sea or a river.
        Volcanoes with a crater that is underwater don't create any lava.
        Run this after river_candidate, because rivers would treat the lava as water that they can flow into.

        Args:
            height_map (np.array): The height map to add the lava to.
            volcanoes (list): The (x, y, radius) of every volcano, as returned by generate_volcanoes.
            max_flows (int): The most flows a volcano can have. Every volcano gets at least one.
            flow_length (int, int): The shortest and longest that a flow can be, in tiles.
            width_chance (float): The chance for lava to spread to each side at the top of a flow. Flows get thinner
                further down."""
        random.seed(self.seed * 15)
        self.loading_bar(0)
        directions = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]
        lava = set()

        def neighbors(tile):
            return [(self.nx(tile[0], dx), self.ny(tile[1], dy)) for dx, dy in directions]

        def is_land(tile):
            return cfg.beach <= height_map[tile[0]][tile[1]] <= cfg.height_limit

        for n, (x, y, radius) in enumerate(volcanoes):
            self.loading_bar(n / len(volcanoes))
            if not is_land((x, y)): continue

            # Let the lava rise from the center of the crater until it is about to spill over the rim
            # This happens when the next lowest tile is lower than the lava already is
            crater = []
            level = height_map[x][y]
            heap = [(level, (x, y))]
            found = {(x, y)}
            while heap:
                height, tile = heapq.heappop(heap)
                if height < level or self.get_distance(x, y, *tile) > 0.35 * radius: break
                level = height
                crater.append(tile)
                for neighbor in neighbors(tile):
                    if neighbor not in found and is_land(neighbor):
                        found.add(neighbor)
                        heapq.heappush(heap, (height_map[neighbor[0]][neighbor[1]], neighbor))
            lava.update(crater)

            # The first flow starts where the rim is the lowest, and the others start anywhere along the rim
            rim = sorted({tile for inside in crater for tile in neighbors(inside) if tile not in lava and is_land(tile)})
            if not rim: continue
            starts = [min(rim, key=lambda tile: height_map[tile[0]][tile[1]])]
            starts += random.choices(rim, k=random.randint(1, max_flows) - 1)
            for start in starts:
                if start in lava: continue
                length = random.randint(*flow_length)
                flow = []
                heap = [(height_map[start[0]][start[1]], 0, start)]
                found = {start}
                while heap and len(flow) < length:
                    _, _, tile = heapq.heappop(heap)
                    flow.append(tile)
                    around = neighbors(tile)
                    # The lava cools down as soon as it touches water
                    if not all(is_land(neighbor) for neighbor in around): break
                    for neighbor in around:
                        if neighbor not in found and neighbor not in lava:
                            found.add(neighbor)
                            # Between tiles of the same height, continue from the newest part of the flow
                            order = -len(flow) - 3 * random.random()
                            heapq.heappush(heap, (height_map[neighbor[0]][neighbor[1]], order, neighbor))
                lava.update(flow)

                # Widen the flow, with less and less lava towards its end
                for step, tile in enumerate(flow):
                    for dx, dy in [(0, -1), (-1, 0), (1, 0), (0, 1)]:
                        side = (self.nx(tile[0], dx), self.ny(tile[1], dy))
                        if is_land(side) and random.random() < width_chance * (1 - step / len(flow)): lava.add(side)

        # Move all the lava into the volcano biome at once, so that the heights above could be compared directly
        for x, y in lava: height_map[x][y] += cfg.volcano
        self.loading_bar(1)

    def generate_rivers(self, height_map, wet_river_chance = 0.5, trials=5, granularity=0.05, min_source_offset=2, max_source_offset=5):
        """The beast *cry*"""
        random.seed(self.seed * 12)
        max_search_depth = -cfg.deciduous
        river_bezier_spread = 12**2

        def height(tile):
            return (tile - cfg.beach) % cfg.biome_slice

        self.loading_bar(0)

        peaks = []
        for sector_x in range(int(self.width * granularity)):
            self.loading_bar(0.5 * sector_x / self.width / granularity)
            for sector_y in range(int(self.height * granularity)):
                x = int(sector_x / granularity)
                y = int(sector_y / granularity)
                if height_map[x][y] < cfg.lowlands: continue
                river_map = np.zeros([self.width, self.height], dtype=int)
                p = (x,y)
                highest = (x, y, height_map[x][y])
                q = [(x, y, highest[2])]
                river_map[x][y] = max_search_depth
                while q:
                    qx, qy, qh = q.pop(0)
                    if river_map[qx][qy] >= -1: continue
                    for dx, dy in [(-1, -1), (0, -1), (1, -1), (-1, 0), (0, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]:
                        nx = self.nx(qx, dx)
                        ny = self.ny(qy, dy)
                        if river_map[nx][ny] == 0 and height_map[nx][ny] >= qh:
                            bisect.insort(q, (nx, ny, height_map[nx][ny]), key=lambda p: -p[2])
                            river_map[nx][ny] = river_map[qx][qy] + 1 * (height_map[nx][ny] != qh)
                            if height_map[nx][ny] > highest[2]:
                                highest = (nx, ny, height_map[nx][ny])

                if highest not in peaks: peaks.append(highest)

        self.loading_bar(0.5)

        river_paths = []
        peaks_processed = 0
        total_peaks = len(peaks)
        for peak in peaks:
            self.loading_bar(0.5 * (1 + peaks_processed / total_peaks))
            peaks_processed += 1

            x, y, h = peak
            for trial in range(random.randint(0, trials)):
                wet_river = random.random() < wet_river_chance
                river_map = np.zeros([self.width, self.height], dtype=int)
                source_offset = random.uniform(min_source_offset, max_source_offset)
                theta = random.uniform(0, 2 * math.pi)
                x = self.ix(x + source_offset * math.cos(theta))
                y = self.iy(y + source_offset * math.sin(theta))
                if height_map[x][y] < cfg.plains: continue

                source = (x, y)
                mouth_canidates = []
                join_canidates = []

                q = [(x, y, height_map[x][y])]
                river_map[x][y] = max_search_depth
                while q:
                    qx, qy, qh = q.pop(0)
                    if river_map[qx][qy] >= -1: continue
                    for dx, dy in [(-1, -1), (0, -1), (1, -1), (-1, 0), (0, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]:
                        nx = self.nx(qx, dx)
                        ny = self.ny(qy, dy)
                        if river_map[nx][ny] == 0 and height_map[nx][ny] >= cfg.height_limit:
                            river_map[nx][ny] = river_map[qx][qy] + 1
                            nnx, nny = self.get_closest_alternate(x, y, nx, ny)
                            join_canidates.append((nx, ny, (x - nnx)**2 + (y - nny)**2))
                        elif river_map[nx][ny] == 0 and cfg.tides < height_map[nx][ny] <= qh:
                            bisect.insort(q, (nx, ny, height_map[nx][ny]), key=lambda p: -p[2])
                            river_map[nx][ny] = river_map[qx][qy] + 1
                            if height(height_map[nx][ny]) == height_map[qx][qy]: river_map[nx][ny] = river_map[qx][qy] + 1
                            if height_map[nx][ny] < cfg.beach: mouth_canidates.append((nx, ny))
                if len(mouth_canidates) < 1: continue

                joined_river = False
                if len(join_canidates) < 1 or True:
                    mouth_canidates.sort(key=lambda p: self.get_distance(x, y, p[0], p[1]))
                    sx, sy = mouth_canidates[-1]
                else:
                    join_canidates.sort(key=lambda p: p[2])
                    sx, sy, sd = join_canidates[0]
                    joined_river = True
                px, py = sx, sy
                river_path = [(sx, sy)]
                while river_map[px][py] > max_search_depth:
                    h = river_map[px][py]
                    next_options = []
                    for nx in [self.nx(px,-1), px, self.nx(px,1)]:
                        for ny in [self.ny(py,-1), py, self.ny(py,1)]:
                            if river_map[nx][ny] < h:
                                next_options.append((nx, ny))
                    if len(next_options) <= 0: break
                    px, py = random.choice(next_options)
                    river_path.append((px, py))

                # Post processing for the chosen path
                river_path.append(source)
                n = 1
                while n < len(river_path) - 2:
                    x, y = river_path[-n]
                    nx, ny = river_path[-n - 1]
                    nx, ny = self.get_closest_alternate(x, y, nx, ny)
                    nnx, nny = river_path[-n - 2]
                    nnx, nny = self.get_closest_alternate(x, y, nnx, nny)

                    if (x - nx) ** 2 + (y - ny) ** 2 < river_bezier_spread:
                        river_path.pop(-n - 1)
                    elif (x - nnx) ** 2 + (y - nny) ** 2 < river_bezier_spread:
                        river_path.pop(-n - 2)
                    else: n += 1

                while len(river_path) > 2 and height_map[river_path[1][0]][river_path[1][1]] < cfg.tides:
                    river_path.pop(0)

                # if self.get_distance(river_path[0][0], river_path[0][1], river_path[-1][0], river_path[-1][1]) < 4: continue

                n = 1
                while n < len(river_path):
                    x, y = river_path[n]
                    nx, ny = river_path[n - 1]
                    nx, ny = self.get_closest_alternate(x, y, nx, ny)

                    dx = (nx - x)/2
                    dy = (ny - y)/2
                    perp_dx = -dy
                    perp_dy = dx

                    ang = random.uniform(-math.pi/4, math.pi/4) + random.uniform(-math.pi/4, math.pi/4)

                    dx = dx * math.cos(ang) + perp_dx * math.sin(ang)
                    dy = dy * math.cos(ang) + perp_dy * math.sin(ang)

                    bez = (int(self.nx(x, dx)), int(self.ny(y, dy)))
                    opp_bez = (int(self.nx(x, -dx)), int(self.ny(y, -dy)))

                    river_path.insert(n + 1, opp_bez)
                    river_path.insert(n, bez)
                    n += 3
                river_path.insert(0, (river_path[0][0], river_path[0][1]))

                river_paths.append(river_path)

                i = joined_river
                merged_with_river = False
                while i < len(river_path) - 3 and not merged_with_river:
                    p0_x, p0_y = river_path[i]
                    #if height(height_map[p0_x][p0_y]) < n_beach - 1: break
                    p1_x, p1_y = self.get_closest_alternate(p0_x, p0_y, river_path[i + 1][0], river_path[i + 1][1])
                    p2_x, p2_y = self.get_closest_alternate(p0_x, p0_y, river_path[i + 2][0], river_path[i + 2][1])
                    p3_x, p3_y = self.get_closest_alternate(p0_x, p0_y, river_path[i + 3][0], river_path[i + 3][1])

                    t = 0
                    last = None
                    while t <= 1:
                        bx = int(self.nx(p0_x * (1 - t) * (1 - t) * (1 - t),
                                         3 * p1_x * t * (1 - t) * (1 - t) + 3 * p2_x * t * t * (
                                                     1 - t) + p3_x * t * t * t))
                        by = int(self.ny(p0_y * (1 - t) * (1 - t) * (1 - t),
                                         3 * p1_y * t * (1 - t) * (1 - t) + 3 * p2_y * t * t * (
                                                     1 - t) + p3_y * t * t * t))
                        if last == (bx, by):
                            t += 0.05
                            continue
                        last = (bx, by)



                        for nx in [self.nx(bx, -1), bx, self.nx(bx, 1)]:
                            for ny in [self.ny(by, -1), by, self.ny(by, 1)]:
                                if cfg.beach - 2 <= height_map[nx][ny] <= cfg.height_limit and height_map[bx][by] < cfg.mountains:
                                    height_map[nx][ny] = max(height_map[nx][ny] - random.randint(0, 2), cfg.beach - 2)

                        if cfg.beach - 2 <= height_map[bx][by] <= cfg.height_limit: height_map[bx][by] -= random.randint(1, 2)
                        if height_map[bx][by] > cfg.height_limit:
                            merged_with_river = True
                            break
                        if wet_river and cfg.beach < height_map[bx][by] <= cfg.height_limit:
                            height_map[bx][by] = max(height_map[bx][by] + cfg.biome_slice, cfg.height_limit + 1)
                        t += 0.05
                    i += 3

    def river_candidate(self, height_map, min_flow=150, widen_flow=1500, wet_river_chance=1.0, erosion=1.0,
                        max_erosion=4, bank_erosion=1, edge_roughness=0.6, meander=6.0, meander_noise=Simplex2D(0.05, 1, 3, 0.5, 2)):
        """Generate rivers on a height map that has not had biomes added yet.

        Every land tile is given a downhill path to the sea with a priority flood that starts at the coast.
        Each tile then sends its rainfall down that path, and tiles that collect enough drainage become rivers.
        Every river is guaranteed to reach the ocean (or an existing river/lake) and to flow downhill.

        min_flow: how many tiles must drain through a tile before it becomes a river. Lower = more rivers.
        widen_flow: rivers draining at least this many tiles are widened by one tile on each side.
        wet_river_chance: chance for each drainage basin to have wet rivers (river biome).
            Dry rivers only carve their valleys into the terrain.
        erosion / max_erosion: how far rivers cut into the terrain, growing with the river's size.
        bank_erosion: how far tiles beside a river are lowered.
        edge_roughness: how ragged the edges of widened rivers are. This is the chance for an edge tile to be left
            out when the river is only just big enough to widen; the chance shrinks as the flow grows. 0 = solid edges.
        meander: how much the meander noise (in height units) is allowed to bend rivers off the steepest path."""
        random.seed(self.seed * 13)
        w, h = self.width, self.height
        n = w * h
        self.loading_bar(0)

        heights = np.asarray(height_map, dtype=int)
        # Water and tiles that already belong to a river or lake are where rivers end
        sink = (heights < cfg.beach) | (heights > cfg.height_limit)
        land = ~sink

        # Neighbor indices on the flattened, wrapping map. Index = x * h + y, matching height_map[x][y]
        index = np.arange(n).reshape(w, h)
        directions = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]
        neighbors = list(zip(*[np.roll(index, (-dx, -dy), axis=(0, 1)).ravel().tolist() for dx, dy in directions]))

        # Flood priority is the height, nudged by smooth noise so rivers wind across flat ground instead of running straight
        meander_noise.dim(w, h)
        noise_seed = self.seed * 13 + 5
        priority = heights.astype(float)
        for x in range(w):
            for y in range(h):
                if land[x][y]: priority[x][y] += meander * meander_noise(x, y, noise_seed)
        priority = priority.ravel().tolist()
        self.loading_bar(0.3)

        # Only sinks that touch land need to start the flood; the rest are closed off immediately
        coastal = np.zeros_like(sink)
        for dx, dy in directions:
            coastal |= sink & np.roll(land, (-dx, -dy), axis=(0, 1))
        if not coastal.any():
            # A map with no water: drain everything towards the lowest point
            lowest = np.unravel_index(np.argmin(heights), heights.shape)
            coastal[lowest] = True
            sink[lowest] = True
            land[lowest] = False

        closed = bytearray(sink.ravel().tolist())
        heap = [(priority[i], i) for i in np.flatnonzero(coastal).tolist()]
        heapq.heapify(heap)

        # Priority flood: each tile's parent is the tile it drains into; 'order' runs from the coast to the sources
        parent = [-1] * n
        order = []
        while heap:
            p, i = heapq.heappop(heap)
            order.append(i)
            for j in neighbors[i]:
                if not closed[j]:
                    closed[j] = 1
                    parent[j] = i
                    # Depressions are filled to the spill height so they drain out over their lowest rim
                    heapq.heappush(heap, (max(priority[j], p), j))
        self.loading_bar(0.6)

        # Flow accumulation: going from the sources to the coast, every tile passes its drainage downstream
        flow = land.ravel().astype(float).tolist()
        for i in reversed(order):
            if parent[i] >= 0: flow[parent[i]] += flow[i]

        # Each basin (everything draining into the same outlet) is either wet or dry
        land_flat = land.ravel().tolist()
        basin_wet = {}
        wet = [False] * n
        for i in order:
            if not land_flat[i]:
                continue
            outlet = parent[i] if not land_flat[parent[i]] else -1
            if outlet >= 0:
                if outlet not in basin_wet: basin_wet[outlet] = random.random() < wet_river_chance
                wet[i] = basin_wet[outlet]
            else:
                wet[i] = wet[parent[i]]
        self.loading_bar(0.7)

        is_river = [land_flat[i] and flow[i] >= min_flow for i in range(n)]
        new_heights = heights.ravel().tolist()

        # Breach: a river tile can never be lower than the tiles downstream of it, so rivers always flow downhill
        for i in reversed(order):
            if is_river[i]:
                p = parent[i]
                if land_flat[p] and new_heights[p] > new_heights[i]: new_heights[p] = new_heights[i]

        # Carve rivers deeper as they grow. Bigger rivers are always downstream, so the slope stays downhill
        for i in range(n):
            if is_river[i]:
                carve = min(max_erosion, int(erosion * math.log2(flow[i] / min_flow + 1)))
                new_heights[i] = max(cfg.beach, new_heights[i] - carve)
        self.loading_bar(0.8)

        new_heights = np.array(new_heights, dtype=int).reshape(w, h)
        river = np.array(is_river, dtype=bool).reshape(w, h)
        wet = np.array(wet, dtype=bool).reshape(w, h)
        flow = np.array(flow).reshape(w, h)
        big_river = river & (flow >= widen_flow)

        # Widen large rivers by one tile to each side, matching the height of the river beside them
        widened = np.zeros_like(river)
        widened_height = np.full((w, h), cfg.height_limit, dtype=int)
        widened_wet = np.zeros_like(river)
        widened_flow = np.zeros((w, h))
        for dx, dy in [(0, -1), (-1, 0), (1, 0), (0, 1)]:
            beside = np.roll(big_river, (-dx, -dy), axis=(0, 1)) & land & ~river
            widened |= beside
            widened_height = np.where(beside, np.minimum(widened_height, np.roll(new_heights, (-dx, -dy), axis=(0, 1))), widened_height)
            widened_wet |= beside & np.roll(wet, (-dx, -dy), axis=(0, 1))
            widened_flow = np.where(beside, np.maximum(widened_flow, np.roll(flow, (-dx, -dy), axis=(0, 1))), widened_flow)

        # Randomly leave out some of the edge tiles, more often where the river beside them is small.
        # The original one-tile channel is never touched, so rivers stay connected
        edge_chance = 1 - edge_roughness * widen_flow / np.maximum(widened_flow, widen_flow)
        widened &= np.random.default_rng(self.seed * 13).random((w, h)) < edge_chance
        new_heights = np.where(widened, np.minimum(new_heights, widened_height), new_heights)
        river |= widened
        wet = np.where(widened, widened_wet, wet)

        # Lower the banks into a shallow valley, but never below the river beside them or into the sea
        river_floor = np.where(river, new_heights, cfg.height_limit + 1)
        lowest_river_beside = np.full((w, h), cfg.height_limit + 1, dtype=int)
        for dx, dy in directions:
            lowest_river_beside = np.minimum(lowest_river_beside, np.roll(river_floor, (-dx, -dy), axis=(0, 1)))
        bank = land & ~river & (lowest_river_beside <= cfg.height_limit)
        banked = np.maximum(new_heights - bank_erosion, np.maximum(lowest_river_beside, cfg.beach))
        new_heights = np.where(bank, np.minimum(new_heights, banked), new_heights)

        # Wet rivers move into the river biome; sinks are left exactly as they were
        new_heights = np.where(river & wet, new_heights + cfg.biome_slice, new_heights)
        new_heights = np.where(sink, heights, new_heights)
        height_map[:] = new_heights
        self.loading_bar(1)

    def testing(self, height_map, n, min_source_offset=1, max_source_offset=3, step_size=5, mountain_step_size=4, mountain_river_tolerance=1, max_attempts=10, min_separation=8):

        # Go through n by n squares on the map and find their highest point
        dim_x = self.width // n
        dim_y = self.height // n
        extrema = np.zeros((dim_x, dim_y, 3), dtype=int)
        for x in range(dim_x):
            for y in range(dim_y):
                highest = (x * n, y * n, height_map[x * n][y * n])

                for dx in range(n):
                    for dy in range(n):
                        if height_map[x*n + dx][y*n + dy] > highest[2]:
                            highest = (x*n + dx, y * n + dy, height_map[x*n + dx][y*n + dy])

                extrema[x][y][0] = highest[0]
                extrema[x][y][1] = highest[1]
                extrema[x][y][2] = highest[2]

        # Now find the peaks that are higher than all their neighbors, and save those
        maxima = []
        for x in range(dim_x):
            for y in range(dim_y):
                px, py, p_height = extrema[x][y]

                viable = True
                for dx, dy in [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]:
                    nx = (x + dx + dim_x) % dim_x
                    ny = (y + dy + dim_y) % dim_y

                    if extrema[nx][ny][2] > p_height:
                        viable = False
                        break

                if viable:
                    bisect.insort(maxima, (px, py, p_height), key=lambda p: -p[2])

        # Rivers: If above h > mountains -> flows downward
        # any height lower and it can meander (go against the height map)
        # Cant touch beach either - unless it is going out into the ocean

        # Plan: generate random vectors of a fixed length
        # if starting on a mountain, use vectors that follow the gradient & don't go back up (lerp test)
        # if lower down, reject any vectors that fail conditions:
        # - no intersecting previous segments (cross product), no touching beach (value test), no going into mountains (lerp test)

        rivers = []
        for x, y, h in maxima[:1]:
            if h > cfg.plains:
                # for trial in range(random.randint(0, trials)):
                for trial in range(1):
                    # wet_river = random.random() < wet_river_chance
                    source_offset = random.uniform(min_source_offset, max_source_offset)
                    theta = random.uniform(0, 2 * math.pi)
                    source_x = self.ix(x + source_offset * math.cos(theta))
                    source_y = self.iy(y + source_offset * math.sin(theta))
                    source_h = height_map[source_x][source_y]

                    next_x = source_x
                    next_y = source_y
                    next_h = source_h
                    if source_h < cfg.plains: continue
                    valid = True
                    attempts = 0
                    river_trail = [(source_x, source_y)]
                    while valid:
                        # if we reached the ocean, end the search
                        if source_h <= cfg.beach: break
                        # If we are below the mountains, go in a random direction
                        if source_h < cfg.mountains:
                            attempts += 1

                            # Go in a random direction
                            theta = random.uniform(0, 2 * math.pi)
                            next_x = source_x + step_size * math.cos(theta)
                            next_y = source_y + step_size * math.sin(theta)
                            next_h = self.r(height_map, next_x, next_y)

                            # Now, we need to check that this meets the conditions
                            # Condition #1: can't intersect with the previous path
                            if attempts > max_attempts:
                                valid = False
                                break

                            if len(river_trail) > 2:
                                r = river_trail[-1]
                                intersecting = False
                                for i in range(len(river_trail) - 2):
                                    p = river_trail[i]
                                    q = river_trail[i + 1]
                                    if segments_intersect(p, q, r, (next_x, next_y)) or (q[0] - next_x)**2 + (q[1] - next_y)**2 < min_separation**2:
                                        intersecting = True
                                        break
                                if intersecting: continue

                            # Condition #3: trail doesnt go back up the mountain
                            if next_h >= cfg.mountains: continue

                            # If it gets here, we've passed!
                            # Tho, if its in the ocean, terminate the cycle
                            attempts = 0
                            if next_h < cfg.tides: valid = False

                        # If we are in the mountains, follow the gradient
                        else:
                            # Find the gradient
                            fx, fy = 0.01, 0.01
                            for dx, dy in [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]:
                                if dx != 0: fx += (self.r(height_map, source_x + dx, source_y + dy) - source_h) / dx
                                if dy != 0: fy += (self.r(height_map, source_x + dx, source_y + dy) - source_h) / dy

                            mag = math.sqrt(fx * fx + fy * fy)
                            fx /= mag
                            fy /= mag

                            # Lerp to the next point based on the gradient
                            # stop when either we have gone the full step size or we reach a tile higher than before
                            # Or also stop if we are below the shallows
                            target_x = source_x - fx * mountain_step_size
                            target_y = source_y - fy * mountain_step_size
                            t_step = 0.70710678 / mountain_step_size
                            t = t_step
                            while t <= 1:
                                lerp_x = source_x * (1 - t) + target_x * t
                                lerp_y = source_y * (1 - t) + target_y * t
                                lerp_h = self.r(height_map, lerp_x, lerp_y)
                                if lerp_h - mountain_river_tolerance > next_h or lerp_h < cfg.tides:
                                    break
                                next_x = lerp_x
                                next_y = lerp_y
                                next_h = lerp_h
                                t += t_step

                            for r_x, r_y in river_trail:
                                valid = valid and not (int(r_x) == int(next_x) and int(r_y) == int(next_y))

                            if not valid: break

                        river_trail.append((next_x, next_y))
                        source_x = next_x
                        source_y = next_y
                        source_h = next_h

                    n = 1
                    while n < len(river_trail):
                        x, y = river_trail[n]
                        nx, ny = river_trail[n - 1]
                        nx, ny = self.get_closest_alternate(x, y, nx, ny)

                        dx = (nx - x) / 2
                        dy = (ny - y) / 2
                        perp_dx = -dy
                        perp_dy = dx

                        ang = random.uniform(-math.pi / 4, math.pi / 4) + random.uniform(-math.pi / 4, math.pi / 4)

                        dx = dx * math.cos(ang) + perp_dx * math.sin(ang)
                        dy = dy * math.cos(ang) + perp_dy * math.sin(ang)

                        bez = (int(self.nx(x, dx)), int(self.ny(y, dy)))
                        opp_bez = (int(self.nx(x, -dx)), int(self.ny(y, -dy)))

                        river_trail.insert(n + 1, opp_bez)
                        river_trail.insert(n, bez)
                        n += 3
                    river_trail.insert(0, (river_trail[0][0], river_trail[0][1]))

                    rivers.append(river_trail)

                    i = 0
                    merged_with_river = False
                    while i < len(river_trail) - 3 and not merged_with_river:
                        p0_x, p0_y = river_trail[i]
                        # if height(height_map[p0_x][p0_y]) < n_beach - 1: break
                        p1_x, p1_y = self.get_closest_alternate(p0_x, p0_y, river_trail[i + 1][0], river_trail[i + 1][1])
                        p2_x, p2_y = self.get_closest_alternate(p0_x, p0_y, river_trail[i + 2][0], river_trail[i + 2][1])
                        p3_x, p3_y = self.get_closest_alternate(p0_x, p0_y, river_trail[i + 3][0], river_trail[i + 3][1])

                        t = 0
                        last = None
                        while t <= 1:
                            bx = int(self.nx(p0_x * (1 - t) * (1 - t) * (1 - t),
                                             3 * p1_x * t * (1 - t) * (1 - t) + 3 * p2_x * t * t * (
                                                     1 - t) + p3_x * t * t * t))
                            by = int(self.ny(p0_y * (1 - t) * (1 - t) * (1 - t),
                                             3 * p1_y * t * (1 - t) * (1 - t) + 3 * p2_y * t * t * (
                                                     1 - t) + p3_y * t * t * t))
                            if last == (bx, by):
                                t += 0.05
                                continue
                            last = (bx, by)

                            for nx in [self.nx(bx, -1), bx, self.nx(bx, 1)]:
                                for ny in [self.ny(by, -1), by, self.ny(by, 1)]:
                                    if cfg.beach - 2 <= height_map[nx][ny] <= cfg.height_limit and height_map[bx][
                                        by] < cfg.mountains:
                                        height_map[nx][ny] = max(height_map[nx][ny] - random.randint(0, 2),
                                                                 cfg.beach - 2)

                            if cfg.beach - 2 <= height_map[bx][by] <= cfg.height_limit: height_map[bx][
                                by] -= random.randint(1, 2)
                            if height_map[bx][by] > cfg.height_limit:
                                merged_with_river = True
                                break
                            if cfg.beach < height_map[bx][by] <= cfg.height_limit:
                                height_map[bx][by] = max(height_map[bx][by] + cfg.biome_slice, cfg.height_limit + 1)
                            t += 0.05
                        i += 3




        # for river in rivers:
        #     for x, y in river:
        #         print(x, y)
        #         h = self.r(height_map, x, y)
        #         self.set(height_map, x, y, h + 2 * cfg.biome_slice)

    def lakes(self, height_map, n, lake_generation_chance=0.5, min_lake_size=10, wet_river_chance=1, trials=1,
                    min_source_offset=2, max_source_offset=5, step_size=5, mountain_step_size=10, max_attempts=5):

        # Go through n by n squares on the map and find their lowest point
        dim_x = self.width // n
        dim_y = self.height // n
        extrema = np.zeros((dim_x, dim_y, 3), dtype=int)
        for x in range(dim_x):
            for y in range(dim_y):
                lowest = (x * n, y * n, height_map[x * n][y * n])

                for dx in range(n):
                    for dy in range(n):
                        if height_map[x * n + dx][y * n + dy] < lowest[2]:
                            lowest = (x * n + dx, y * n + dy, height_map[x * n + dx][y * n + dy])

                extrema[x][y][0] = lowest[0]
                extrema[x][y][1] = lowest[1]
                extrema[x][y][2] = lowest[2]

        # Now find the valleys that are lower than all their neighbors, and save those
        minima = []
        for x in range(dim_x):
            for y in range(dim_y):
                px, py, p_height = extrema[x][y]

                viable = True
                for dx, dy in [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]:
                    nx = (x + dx + dim_x) % dim_x
                    ny = (y + dy + dim_y) % dim_y

                    if extrema[nx][ny][2] < p_height:
                        viable = False
                        break

                if viable: minima.append((px, py, p_height))

        # for px, py, p_height in highest_peaks:
        #     height_map[px][py] += cfg.biome_slice

        # Make lakes
        # Go through the lowest points and "fill" the basins in
        for px, py, p_height in minima:
            # If this valley is too low, or its already been filled, or it fails the random chance, don't attempt to fill it
            if p_height <= cfg.beach or height_map[px][py] > cfg.height_limit or random.random() > lake_generation_chance: continue

            # Keep track of some important stats
            # We fill lakes level by level so that we avoid spilling over
            # next_to_fill is a cache that keeps track of the tiles marked for filling so that we don't accidentally overflow
            # filled is a cache that keeps track of all the tiles affected, in case we want to change them in bulk (like removing small lakes)
            lowest_height = p_height
            current_height = p_height
            next_to_fill = []
            filled = []

            # Start a queue, organized by height so that the lowest heights are used first
            q = [(px, py, p_height)]
            while q:
                qx, qy, q_height = q.pop(0)

                # If we encounter a height greater than the last, that means that all the lower heights in this region have been used up
                # We can use and clear the next_to_fill cache now
                # Otherwise, this tile can be added to the next_to_fill cache
                if q_height > current_height:
                    for x, y in next_to_fill:
                        height_map[x][y] += cfg.biome_slice
                    current_height = height_map[qx][qy]
                    for p in next_to_fill:
                        filled.append(p)
                    next_to_fill = []
                else:
                    next_to_fill.append((qx, qy))

                # Keep track of whether we will overflow
                # Overflowing occurs when we encounter a tile lower than our starting height
                # This can only happen if the highest tile currently eventually leads to a slope that goes too low
                # In this case, we want to stop what we are doing and ignore the rest of the next_to_fill cache, since
                # Anything in there at this point will include tiles the same height as the highest tile
                overflowing = False
                # Check all the neighbors of the current tile
                for dx, dy in [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]:
                    x = self.nx(qx, dx)
                    y = self.ny(qy, dy)

                    # If the tile has already been affected or is part of a queue, skip it
                    if height_map[x][y] > cfg.height_limit or (x, y) in next_to_fill or (x, y, height_map[x][y]) in q: continue
                    # If the tile is too low, its overflowing
                    if height_map[x][y] < lowest_height:
                        overflowing = True
                        continue
                    # We include any tiles that are greater than the lowest height - not the current height - because
                    # It gives more flexibility. Often there are low tiles that are still part of a bigger basin
                    # If it fits, add it to the queue
                    else: bisect.insort(q, (x, y, height_map[x][y]), key=lambda p: p[2])

                if overflowing: break

            # If the lake is too small, undo all the changes we made
            if len(filled) < min_lake_size:
                for x, y in filled:
                    height_map[x][y] -= cfg.biome_slice



    # Biome Mapping:
    #           Warm                            Cool
    #           0               1               2
    #   Dry 0_  Desert          Scrubland       Montane
    #       1_  Mediterranean   Steppe          Tundra
    #       2_  Savannah        Thornforest     Tiaga
    #   Wet 3_  Tropics         Rainforest      Deciduous
    #

    # Probabilities:
    #           0               1               2
    #       0_  10%             5%              7.5%
    #       1_  7.5%            10%             7.5%
    #       2_  10%             5%              10%
    #       3_  10%             7.5%            10%


    def generate_biomes(self, height_map, wetness_noise=Simplex2D(0.5, 1, 4, 0.2, 3), coolness_noise=Simplex2D(0.5, 1, 4, 0.2, 3)):

        random.seed(self.seed * 16)
        wetness_noise.dim(self.width, self.height)
        coolness_noise.dim(self.width, self.height)

        wetness_seed = self.seed + random.randint(0, 255)
        coolness_seed = wetness_seed * 2
        self.loading_bar_reset()
        for x in range(self.width):
            self.loading_bar_update()
            for y in range(self.height):
                wetness = wetness_noise(x, y, wetness_seed)
                coolness = coolness_noise(x, y, coolness_seed)

                biome = (coolness > -0.08) + (coolness > 0.08) + 3 * ( (wetness > -0.14) + (wetness > 0) + (wetness > 0.14) )
                if cfg.beach <= height_map[x][y] <= cfg.height_limit: height_map[x][y] += (2 + biome) * cfg.biome_slice


    def outline(self, a_map, value=0):
        """Quick helper function to create an outline on the map"""
        for x in range(self.width):
            a_map[x][0] = value

        for y in range(self.height):
            a_map[0][y] = value