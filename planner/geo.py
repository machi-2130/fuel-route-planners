"""Distance helper and the fixed spatial grid."""
import math

EARTH_RADIUS_MILES = 3958.8

# Grid cell size in degrees. A cell is at least ~11 miles wide anywhere in the contiguous US
# (0.25 deg of longitude at 49 N), which is what neighbour_radius() relies on.
CELL_DEGREES = 0.25
MIN_CELL_WIDTH_MILES = 11.0

Cell = tuple[int, int]


def distance_miles(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Equirectangular approximation, ~3x cheaper than haversine and within 0.5% under ~100 miles."""
    x = math.radians(lng2 - lng1) * math.cos(math.radians((lat1 + lat2) / 2))
    y = math.radians(lat2 - lat1)
    return EARTH_RADIUS_MILES * math.hypot(x, y)


def cell_of(lat: float, lng: float) -> Cell:
    return math.floor(lat / CELL_DEGREES), math.floor(lng / CELL_DEGREES)


def neighbour_radius(distance_miles: float) -> int:
    """How many cells in each direction cover `distance_miles`."""
    return max(1, math.ceil(distance_miles / MIN_CELL_WIDTH_MILES))
