"""Finds the truck stops inside a route corridor and positions each by distance driven."""
import math
from collections import defaultdict

from planner.domain import Route, StopOnRoute
from planner.repositories import TruckStopRepository
from planner.geo import Cell, cell_of, distance_miles, neighbour_radius

# Spacing bounds for _resample. Snapping a stop to the nearest point is off by ~1 mile at most.
_MIN_POINT_SPACING_MILES = 0.5
_MAX_POINT_SPACING_MILES = 2.0


class RouteIndex:
    def __init__(self, stops: TruckStopRepository, corridor_miles: float) -> None:
        self._stops = stops
        self._corridor_miles = corridor_miles
        self._radius = neighbour_radius(corridor_miles)

    def stops_along(self, route: Route) -> list[StopOnRoute]:
        lats, lngs, miles = _resample(route)
        grid: dict[Cell, list[int]] = defaultdict(list)
        for index, (lat, lng) in enumerate(zip(lats, lngs)):
            grid[cell_of(lat, lng)].append(index)

        candidate_cells = {
            (row + d_row, col + d_col)
            for row, col in grid
            for d_row in range(-self._radius, self._radius + 1)
            for d_col in range(-self._radius, self._radius + 1)
        }
        on_route: list[StopOnRoute] = []
        for stop in self._stops.in_cells(candidate_cells):
            nearest = self._nearest_point(stop.location.lat, stop.location.lng, lats, lngs, grid)
            if nearest is not None:
                on_route.append(StopOnRoute(stop, miles[nearest]))
        return sorted(on_route, key=lambda item: (item.mile_marker, item.stop.price_per_gallon))

    def _nearest_point(
        self, lat: float, lng: float, lats: list[float], lngs: list[float], grid: dict[Cell, list[int]]
    ) -> int | None:
        row, col = cell_of(lat, lng)
        best_index, best_distance = None, self._corridor_miles
        for d_row in range(-self._radius, self._radius + 1):
            for d_col in range(-self._radius, self._radius + 1):
                for index in grid.get((row + d_row, col + d_col), ()):
                    distance = distance_miles(lat, lng, lats[index], lngs[index])
                    if distance <= best_distance:
                        best_index, best_distance = index, distance
        return best_index


def _resample(route: Route) -> tuple[list[float], list[float], list[float]]:
    """Evenly spaced route points plus cumulative miles scaled to the provider's distance.

    Providers return a vertex every few dozen metres on curves but only every few miles on straight
    highway. Dense runs are thinned and long segments subdivided, so every point is roughly
    `_MIN_POINT_SPACING_MILES` to `_MAX_POINT_SPACING_MILES` from its neighbours.
    """
    lats: list[float] = []
    lngs: list[float] = []
    miles: list[float] = []
    total = 0.0
    last_index = len(route.geometry) - 1
    for index, (lng, lat) in enumerate(route.geometry):
        if lats:
            prev_lat, prev_lng = lats[-1], lngs[-1]
            segment = distance_miles(prev_lat, prev_lng, lat, lng)
            if segment < _MIN_POINT_SPACING_MILES and index != last_index:
                continue
            steps = math.ceil(segment / _MAX_POINT_SPACING_MILES)
            for step in range(1, steps):
                fraction = step / steps
                lats.append(prev_lat + (lat - prev_lat) * fraction)
                lngs.append(prev_lng + (lng - prev_lng) * fraction)
                miles.append(total + segment * fraction)
            total += segment
        lats.append(lat)
        lngs.append(lng)
        miles.append(total)

    scale = route.distance_miles / total if total > 0 else 1.0
    return lats, lngs, [value * scale for value in miles]
