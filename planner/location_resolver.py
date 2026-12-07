"""Turns a client-supplied location (coordinates or "City, ST") into a Coordinate, offline."""
from planner.domain import Coordinate, LocationNotFound
from planner.repositories import CityRepository

# Bounding box of the contiguous USA; the fuel dataset covers nothing outside it.
_MIN_LAT, _MAX_LAT = 24.0, 50.0
_MIN_LNG, _MAX_LNG = -125.0, -66.0


class LocationResolver:
    def __init__(self, cities: CityRepository) -> None:
        self._cities = cities

    def resolve(self, location: Coordinate | str) -> Coordinate:
        coordinate = location if isinstance(location, Coordinate) else self._lookup(location)
        if not (_MIN_LAT <= coordinate.lat <= _MAX_LAT and _MIN_LNG <= coordinate.lng <= _MAX_LNG):
            raise LocationNotFound(f"({coordinate.lat}, {coordinate.lng}) is outside the contiguous USA.")
        return coordinate

    def _lookup(self, text: str) -> Coordinate:
        city, separator, state = text.rpartition(",")
        if not separator or not city.strip() or len(state.strip()) != 2:
            raise LocationNotFound(f"'{text}' is not in the form 'City, ST'.")
        coordinate = self._cities.find(city, state)
        if coordinate is None:
            raise LocationNotFound(f"No US place named '{text}' was found.")
        return coordinate
