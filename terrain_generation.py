import bisect
import math
import random
import statistics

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

        # Go through each coordinate and calculate the noise value for the height map
        for x in range(self.width):
            self.loading_bar_update()
            for y in range(self.height):
                # Use the plate's travel direction to inform how the smoothness calculation will be made
                # The multiplier is an average of all the plates forwards, backwards, left, and right
                # with the left and right sides scaled by the lateral scale
                plate = plate_map[x][y]
                dx, dy = self.plate_dir(plate)
                multiplier = land_plates[plate]
                for d in range(smooth_range):
                    multiplier += land_plates[self.rn(plate_map, x, y, dx*d, dy*d)]
                    multiplier += land_plates[self.rn(plate_map, x, y, -lateral_scale*dy*d, lateral_scale*dx*d)]
                    multiplier += land_plates[self.rn(plate_map, x, y, -dx * d, -dy * d)]
                    multiplier += land_plates[self.rn(plate_map, x, y, lateral_scale * dy * d, -lateral_scale * dx * d)]

                # This multiplier will be used to scale up the heightmap to the desired height / ocean height
                multiplier /= smooth_range * 4 + 1
                multiplier = (1-multiplier) * ocean_multiplier + multiplier

                # Create a noise-based offset to the current coordinate
                # This creates whispy, valley like structures and irregularities in the heightmap, adding variety
                offset_r = 20*offset_radius_noise.clamped(x, y, self.seed * 5)
                offset_th = 2*offset_angle_noise.clamped(x, y, self.seed * 5 + 1) + angle_bias
                offset = (offset_r * math.cos(offset_th), offset_r * math.cos(offset_th))


                # Add the height calculation to the height map for each point
                height_map[x][y] += clamp(multiplier * int( (height - 1) * (noise.con(x + offset[0], y + offset[1], self.seed) + 0.1)**1.5 ), 0, cfg.height_limit)

    def plate_dir(self, plate):
        """Quick, standardized method for finding randomized plate directions"""
        random.seed(int(plate) * self.seed)
        dx = math.cos(random.uniform(0, 2 * math.pi))
        dy = math.sin(random.uniform(0, 2 * math.pi))
        return dx, dy

    def tectonics(self, tectonic_map, plate_map, check_range=3, apart_value=1, apart_interior_value=2, together_value=-1, together_interior_value=-2):

        random.seed(self.seed * 7)

        self.loading_bar_reset()
        for x in range(self.width):
            self.loading_bar_update()
            for y in range(self.height):
                this_plate = plate_map[x][y]

                dx, dy = self.plate_dir(this_plate)

                next_plate = this_plate
                prev_plate = this_plate

                for d in range(check_range, -1, -1):
                    forward_plate = self.rn(plate_map, x, y, dx*d, dy*d)
                    if forward_plate != this_plate: next_plate = forward_plate

                    backward_plate = self.rn(plate_map, x, y, -dx * d, -dy * d)
                    if backward_plate != this_plate: prev_plate = backward_plate

                if next_plate != this_plate:
                    nx, ny = self.plate_dir(next_plate)
                    ang = dx * nx + dy * ny

                    # Plates moving together
                    if ang < 0: tectonic_map[x][y] = together_value

                if prev_plate != this_plate:
                    nx, ny = self.plate_dir(prev_plate)
                    ang = dx * nx + dy * ny

                    # Plates moving apart
                    if ang < 0: tectonic_map[x][y] = apart_value

        for x in range(self.width):
            for y in range(self.height):
                if (tectonic_map[x][y] == together_value) and self.rx(tectonic_map, x, y, 1) == together_value and self.rx(tectonic_map, x, y, -1) == together_value and self.ry(tectonic_map, x, y, 1) == together_value and self.ry(tectonic_map, x, y, -1) == together_value:
                    tectonic_map[x][y] = together_interior_value
                if (tectonic_map[x][y] == apart_value) and self.rx(tectonic_map, x, y, 1) == apart_value and self.rx(tectonic_map, x, y, -1) == apart_value and self.ry(tectonic_map, x, y, 1) == apart_value and self.ry(tectonic_map, x, y, -1) == apart_value:
                    tectonic_map[x][y] = apart_interior_value


    def apply_tectonic_effects(self, height_map, tectonic_map, min_height, max_height, mtn_generation_probability=1, vly_generation_probability=1):
        mountain_ranges = self.identify_mountain_ranges(tectonic_map)
        valley_ranges = self.identify_valley_ranges(tectonic_map)
        self.generate_all_mountain_ranges(height_map, mountain_ranges, max_height, generation_chance=mtn_generation_probability)
        self.generate_all_valley_ranges(height_map, valley_ranges, min_height, generation_chance=vly_generation_probability)

    def identify_mountain_ranges(self, tectonic_map):

        def get_mountain_chain(x, y):
            endpoint = [(x,y)]
            tectonic_map[x][y] = -4
            q = [(self.nx(x,1),y),(self.nx(x,-1),y),(x, self.ny(y,-1)),(x, self.ny(y,1))]
            while q:
                qx, qy = q.pop(0)
                if tectonic_map[qx][qy] != -1 and tectonic_map[qx][qy] != -2:
                    continue

                nx = self.nx(qx, 1)
                nnx = self.nx(qx, -1)
                ny = self.ny(qy, 1)
                nny = self.ny(qy, -1)
                q.append((nx, qy))
                q.append((nnx,qy))
                q.append((qx,ny))
                q.append((qx,nny))
                q.append((nx, ny))
                q.append((nnx, ny))
                q.append((nx,nny))
                q.append((nnx,nny))

                if tectonic_map[qx][qy] == -1:
                    tectonic_map[qx][qy] = -3
                else:
                    tectonic_map[qx][qy] = -4

                    if len(endpoint) == 1:
                        endpoint.append((qx,qy))
                        continue

                    front_x, front_y = self.get_closest_alternate(qx, qy, endpoint[0][0], endpoint[0][1])
                    back_x, back_y = self.get_closest_alternate(qx, qy, endpoint[-1][0], endpoint[-1][1])
                    dist_front = (qx - front_x)**2 + (qy - front_y)**2
                    dist_back = (qx - back_x) ** 2 + (qy - back_y) ** 2

                    if dist_front < dist_back:
                        px, py = self.get_closest_alternate(qx, qy, endpoint[1][0], endpoint[1][1])
                        dsqr2 = math.sqrt((qx - px)**2 + (qy - py)**2/2)
                        t = 0
                        new_pt = False
                        while t < 1:
                            t += 1/dsqr2
                            tx = int(self.nx(px * t , qx * (1-t)))
                            ty = int(self.ny(py * t , qy * (1-t)))

                            if not(-4 <= tectonic_map[tx][ty] <= -1):
                                endpoint.insert(0, (qx,qy))
                                new_pt = True
                                break

                        if new_pt: continue
                        tectonic_map[endpoint[0][0]][endpoint[0][1]] = -3
                        endpoint[0] = (qx, qy)
                    else:
                        px, py = self.get_closest_alternate(qx, qy, endpoint[-2][0], endpoint[-2][1])
                        dsqr2 = math.sqrt(((qx - px) ** 2 + (qy - py) ** 2) * 2 )
                        t = 0
                        new_pt = False
                        while t < 1:
                            t += 1 / dsqr2
                            tx = int(self.nx(px * t, qx * (1 - t)))
                            ty = int(self.ny(py * t, qy * (1 - t)))

                            if not (-4 <= tectonic_map[tx][ty] <= -1):
                                endpoint.append((qx, qy))
                                new_pt = True
                                break

                        if new_pt: continue

                        tectonic_map[endpoint[-1][0]][endpoint[-1][1]] = -3
                        endpoint[-1] = (qx, qy)
            return endpoint

        mnt_range = []
        for x in range(self.width):
            for y in range(self.height):
                if tectonic_map[x][y] == -2:
                    m = get_mountain_chain(x, y)
                    if len(m) < 3: continue
                    use = True
                    # for i in range(len(m) - 1):
                    #     if abs(m[i+1][0] - m[i][0]) > self.width / 2 or abs(m[i+1][1] - m[i][1]) > self.height / 2:
                    #         use = False
                    if use: mnt_range.append(m)

        return mnt_range

    def identify_valley_ranges(self, tectonic_map):

        def get_valley_chain(x, y):
            endpoint = [(x,y)]
            tectonic_map[x][y] = 4
            q = [(self.nx(x,1),y),(self.nx(x,-1),y),(x, self.ny(y,-1)),(x, self.ny(y,1))]
            while q:
                qx, qy = q.pop(0)
                if tectonic_map[qx][qy] != 1 and tectonic_map[qx][qy] != 2:
                    continue

                nx = self.nx(qx, 1)
                nnx = self.nx(qx, -1)
                ny = self.ny(qy, 1)
                nny = self.ny(qy, -1)
                q.append((nx, qy))
                q.append((nnx,qy))
                q.append((qx,ny))
                q.append((qx,nny))
                q.append((nx, ny))
                q.append((nnx, ny))
                q.append((nx,nny))
                q.append((nnx,nny))

                if tectonic_map[qx][qy] == 1:
                    tectonic_map[qx][qy] = 3
                else:
                    tectonic_map[qx][qy] = 4

                    if len(endpoint) == 1:
                        endpoint.append((qx,qy))
                        continue

                    front_x, front_y = self.get_closest_alternate(qx, qy, endpoint[0][0], endpoint[0][1])
                    back_x, back_y = self.get_closest_alternate(qx, qy, endpoint[-1][0], endpoint[-1][1])
                    dist_front = (qx - front_x)**2 + (qy - front_y)**2
                    dist_back = (qx - back_x) ** 2 + (qy - back_y) ** 2

                    if dist_front < dist_back:
                        px, py = self.get_closest_alternate(qx, qy, endpoint[1][0], endpoint[1][1])
                        dsqr2 = math.sqrt((qx - px)**2 + (qy - py)**2/2)
                        t = 0
                        new_pt = False
                        while t < 1:
                            t += 1/dsqr2
                            tx = int(self.nx(px * t , qx * (1-t)))
                            ty = int(self.ny(py * t , qy * (1-t)))

                            if not(1 <= tectonic_map[tx][ty] <= 4):
                                endpoint.insert(0, (qx,qy))
                                new_pt = True
                                break

                        if new_pt: continue
                        tectonic_map[endpoint[0][0]][endpoint[0][1]] = 3
                        endpoint[0] = (qx, qy)
                    else:
                        px, py = self.get_closest_alternate(qx, qy, endpoint[-2][0], endpoint[-2][1])
                        dsqr2 = math.sqrt(((qx - px) ** 2 + (qy - py) ** 2) * 2 )
                        t = 0
                        new_pt = False
                        while t < 1:
                            t += 1 / dsqr2
                            tx = int(self.nx(px * t, qx * (1 - t)))
                            ty = int(self.ny(py * t, qy * (1 - t)))

                            if not (1 <= tectonic_map[tx][ty] <= 4):
                                endpoint.append((qx, qy))
                                new_pt = True
                                break

                        if new_pt: continue

                        tectonic_map[endpoint[-1][0]][endpoint[-1][1]] = 3
                        endpoint[-1] = (qx, qy)
            return endpoint

        vly_range = []
        for x in range(self.width):
            for y in range(self.height):
                if tectonic_map[x][y] == 2:
                    v = get_valley_chain(x, y)
                    if len(v) < 3: continue
                    use = True
                    # for i in range(len(m) - 1):
                    #     if abs(m[i+1][0] - m[i][0]) > self.width / 2 or abs(m[i+1][1] - m[i][1]) > self.height / 2:
                    #         use = False
                    if use: vly_range.append(v)

        return vly_range


    def generate_all_mountain_ranges(self, map, mountain_ranges, height, generation_chance=1):
        total = len(mountain_ranges)
        n = 0
        for mountain_range in mountain_ranges:
            self.loading_bar(n/total)
            n += 1
            if random.random() > generation_chance: continue
            for i in range(1,len(mountain_range)):
                amplitude = int(clamp(random.normalvariate(25, 10), 15, 50))
                self.generate_mountain_range(map, mountain_range[i - 1], mountain_range[i], height, max_effect=amplitude,
                                             max_offset=int(0.6 * amplitude), magnitude=int(0.7 * amplitude))
        self.loading_bar(1)

    def generate_mountain_range(self, map, start, end, height, max_effect=20, max_offset=10, magnitude=20, sea_erosion=0.8, scale=0.05):

        true_end = self.get_closest_alternate(start[0], start[1], end[0], end[1])

        def closeness_to_line(x1, y1):
            px = x1 + max_offset * snoise2(x1 / self.width / scale, y1 / self.height / scale, 4, 0.4, 2, 1 / scale, 1 / scale,
                            base=self.seed % 256)
            py = y1 + max_offset * snoise2(x1 / self.width / scale, y1 / self.height / scale, 4, 0.4, 2, 1 / scale, 1 / scale,
                              base=(self.seed + 1) % 256)
            px_alt, py_alt = self.get_closest_alternate(start[0], start[1], px, py)
            return point_segment_distance(px_alt, py_alt, start[0], start[1], true_end[0], true_end[1])

        dy = true_end[1] - start[1]
        dx = true_end[0] - start[0]
        d = math.sqrt(dx*dx + dy*dy)
        sq2d = math.sqrt(2) * d
        sq2eff = int(math.sqrt(2) * max_effect)
        dy /= sq2d
        dx /= sq2d

        strict_effect = max_effect - max_offset
        amplitude = height / strict_effect

        last_cache = []
        cache = []
        for l in range(-sq2eff, sq2eff + 1 + int(sq2d)):
            last_cache = cache
            cache = []
            for w in range(-sq2eff, sq2eff + 1):
                x = (int(start[0] + l * dx - w * dy) + self.width) % self.width
                y = (int(start[1] + l * dy + w * dx) + self.height) % self.height
                if (x, y) in cache or (x,y) in last_cache: continue
                cache.append((x, y))

                mag = magnitude
                if map[x][y] < 30:
                    mag *= sea_erosion
                mnt = mag * (max(strict_effect - closeness_to_line(x, y), 0) / strict_effect)**2
                map[x][y] = min(map[x][y] + mnt * (clamp(snoise2(x / self.width / scale, y / self.height / scale, 4, 0.4, 2, 1 / scale, 1 / scale,
                                base=(self.seed + 2) % 256))+1)/2, height)

    def generate_all_valley_ranges(self, map, valley_ranges, depth, generation_chance=1):
        total = len(valley_ranges)
        n = 0
        for valley_range in valley_ranges:
            self.loading_bar(n/total)
            n += 1
            if random.random() > generation_chance: continue
            for i in range(1,len(valley_range)):
                amplitude = int(clamp(random.normalvariate(25, 10), 15, 50))
                self.generate_valley_range(map, valley_range[i - 1], valley_range[i], depth, max_effect=amplitude, max_offset=int(0.7 * amplitude), magnitude=int(0.5 * amplitude))
        self.loading_bar(1)

    def generate_valley_range(self, map, start, end, depth, max_effect=30, max_offset=20, magnitude=15, scale=0.05):

        true_end = self.get_closest_alternate(start[0], start[1], end[0], end[1])

        def closeness_to_line(x1, y1):
            px = x1 + max_offset * snoise2(x1 / self.width / scale, y1 / self.height / scale, 4, 0.4, 2, 1 / scale, 1 / scale,
                            base=self.seed % 256)
            py = y1 + max_offset * snoise2(x1 / self.width / scale, y1 / self.height / scale, 4, 0.4, 2, 1 / scale, 1 / scale,
                              base=(self.seed + 1) % 256)
            px_alt, py_alt = self.get_closest_alternate(start[0], start[1], px, py)
            return point_segment_distance(px_alt, py_alt, start[0], start[1], true_end[0], true_end[1])

        dy = true_end[1] - start[1]
        dx = true_end[0] - start[0]
        d = math.sqrt(dx*dx + dy*dy)
        sq2d = math.sqrt(2) * d
        sq2eff = int(math.sqrt(2) * max_effect)
        dy /= sq2d
        dx /= sq2d

        strict_effect = max_effect - max_offset
        amplitude = depth / strict_effect

        last_cache = []
        cache = []
        for l in range(-sq2eff, sq2eff + 1 + int(sq2d)):
            last_cache = cache
            cache = []
            for w in range(-sq2eff, sq2eff + 1):
                x = (int(start[0] + l * dx - w * dy) + self.width) % self.width
                y = (int(start[1] + l * dy + w * dx) + self.height) % self.height
                if (x, y) in cache or (x,y) in last_cache: continue
                cache.append((x, y))

                vly = magnitude*(max(strict_effect - closeness_to_line(x, y), 0) / strict_effect)**2
                map[x][y] = max(map[x][y] - vly * (clamp(snoise2(x / self.width / scale, y / self.height / scale, 4, 0.4, 2, 1 / scale, 1 / scale,
                                base=(self.seed + 2) % 256))+1) / 2, depth)


    def generate_rivers(self, height_map, wet_river_chance = 0.5, trials=5, granularity=0.05):
        random.seed(self.seed * 15)
        max_search_depth = -767
        river_bezier_spread = 9**2

        def height(tile):
            return (tile - cfg.beach) % cfg.biome_slice

        self.loading_bar(0)

        peaks = []
        for sector_x in range(int(self.width * granularity)):
            self.loading_bar(0.5 * sector_x / self.width / granularity)
            for sector_y in range(int(self.height * granularity)):
                x = int(sector_x / granularity)
                y = int(sector_y / granularity)
                river_map = np.zeros([self.width, self.height], dtype=int)
                if height_map[x][y] < cfg.lowlands: continue
                p = (x,y)
                highest = (x, y, height_map[x][y])
                q = [(x, y, highest[2])]
                river_map[x][y] = max_search_depth
                while q:
                    qx, qy, qh = q.pop(0)
                    if river_map[qx][qy] >= -1: continue
                    for dx in [-1, 0, 1]:
                        for dy in [-1, 0, 1]:
                            nx = self.nx(qx, dx)
                            ny = self.ny(qy, dy)
                            if river_map[nx][ny] == 0 and height_map[nx][ny] >= qh:
                                bisect.insort(q, (nx, ny, height_map[nx][ny]), key=lambda p: -p[2])
                                river_map[nx][ny] = river_map[qx][qy] + 10 * (height_map[nx][ny] != qh)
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
                r = random.uniform(2, 4)
                theta = random.uniform(0, 2 * math.pi)
                x = self.nx(x, int(r * math.cos(theta)))
                y = self.ny(y, int(r * math.sin(theta)))
                if height_map[x][y] < cfg.plains: continue

                source = (x, y)
                mouth_canidates = []
                join_canidates = []

                q = [(x, y, height_map[x][y])]
                river_map[x][y] = max_search_depth
                while q:
                    qx, qy, qh = q.pop(0)
                    if river_map[qx][qy] >= -1: continue
                    for dx in [-1, 0, 1]:
                        for dy in [-1, 0, 1]:
                            nx = self.nx(qx, dx)
                            ny = self.ny(qy, dy)
                            if river_map[nx][ny] == 0 and height_map[nx][ny] >= cfg.height_limit:
                                river_map[nx][ny] = river_map[qx][qy] + 1
                                nnx, nny = self.get_closest_alternate(x, y, nx, ny)
                                join_canidates.append((nx, ny, (x - nnx)**2 + (y - nny)**2))
                            elif river_map[nx][ny] == 0 and cfg.tides < height_map[nx][ny] <= qh:
                                bisect.insort(q, (nx, ny, height_map[nx][ny]), key=lambda p: -p[2])
                                river_map[nx][ny] = river_map[qx][qy] + 2
                                if height(height_map[nx][ny]) == height_map[qx][qy]: river_map[nx][ny] = river_map[qx][qy] + 1
                                if height_map[nx][ny] < cfg.beach: mouth_canidates.append((nx, ny))
                if len(mouth_canidates) < 1: continue

                joined_river = False
                if len(join_canidates) < 1 or True:
                    sx, sy = random.choice(mouth_canidates)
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
                    p1_x, p1_y = river_path[i + 1]
                    p1_x, p1_y = self.get_closest_alternate(p0_x, p0_y, p1_x, p1_y)
                    p2_x, p2_y = river_path[i + 2]
                    p2_x, p2_y = self.get_closest_alternate(p0_x, p0_y, p2_x, p2_y)
                    p3_x, p3_y = river_path[i + 3]
                    p3_x, p3_y = self.get_closest_alternate(p0_x, p0_y, p3_x, p3_y)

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



    def filamentous(self, height_map, rnge, scale=0.1):
        minimum = rnge[0]
        maximum = rnge[1]
        delta = maximum - minimum

        self.loading_bar_reset()
        for x in range(self.width):
            self.loading_bar_update()
            for y in range(self.height):
                alt = (clamp(snoise2(x/self.width, y/self.height, 5, 0.5, 2.5, 1, 1, base=(self.seed+1)%256)))
                ang = (clamp(snoise2(x/self.width, y/self.height, 5, 0.5, 2, 1, 1, base=(self.seed+2)%256)))
                height_map[x][y] += int((clamp(-0.7 + 3 * snoise2(
                    x/self.width/scale + alt*math.cos(ang),
                    y/self.height/scale + alt*math.sin(ang),
                    5,
                    0.5,
                    2,
                    1/scale,
                    1/scale,
                    base=self.seed%256))
                                              + 1) / 2 * delta + minimum)