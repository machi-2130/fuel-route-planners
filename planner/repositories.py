"""In-memory stores loaded from the CSVs in planner/data: places by name, truck stops by grid cell."""
import csv
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path

from planner.domain import Coordinate, TruckStop
from planner.geo import Cell, cell_of

CITY_COLUMNS = ("state", "name", "lat", "lng")
STOP_COLUMNS = ("opis_id", "name", "address", "city", "state", "price", "lat", "lng")

_ABBREVIATIONS = {"st": "saint", "ste": "sainte", "ft": "fort", "mt": "mount"}
_PUNCTUATION = re.compile(r"[.,'’]")

PlaceKey = tuple[str, str]


def normalize_city(name: str) -> str:
    """Lower-case, strip punctuation and expand St/Ft/Mt so spelling variants share one key."""
    unaccented = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    words = _PUNCTUATION.sub("", unaccented.lower()).replace("-", " ").split()
    return " ".join(_ABBREVIATIONS.get(word, word) for word in words)


def place_key(city: str, state: str) -> PlaceKey:
    return normalize_city(city), state.strip().upper()


class CityRepository:
    def __init__(self, places: Mapping[PlaceKey, Coordinate]) -> None:
        self._places = places

    @classmethod
    def from_csv(cls, path: Path) -> "CityRepository":
        with path.open(newline="", encoding="utf-8") as handle:
            places = {
                place_key(row["name"], row["state"]): Coordinate(float(row["lat"]), float(row["lng"]))
                for row in csv.DictReader(handle)
            }
        return cls(places)

    def find(self, city: str, state: str) -> Coordinate | None:
        return self._places.get(place_key(city, state))

    def __len__(self) -> int:
        return len(self._places)


class TruckStopRepository:
    def __init__(self, stops: Iterable[TruckStop]) -> None:
        self._by_cell: dict[Cell, list[TruckStop]] = defaultdict(list)
        self._count = 0
        for stop in stops:
            self._by_cell[cell_of(stop.location.lat, stop.location.lng)].append(stop)
            self._count += 1

    @classmethod
    def from_csv(cls, path: Path) -> "TruckStopRepository":
        with path.open(newline="", encoding="utf-8") as handle:
            stops = [
                TruckStop(
                    opis_id=int(row["opis_id"]),
                    name=row["name"],
                    address=row["address"],
                    city=row["city"],
                    state=row["state"],
                    price_per_gallon=float(row["price"]),
                    location=Coordinate(float(row["lat"]), float(row["lng"])),
                )
                for row in csv.DictReader(handle)
            ]
        return cls(stops)

    def in_cells(self, cells: Iterable[Cell]) -> list[TruckStop]:
        return [stop for cell in cells for stop in self._by_cell.get(cell, ())]

    def __len__(self) -> int:
        return self._count
