"""Offline build of the cleaned, geocoded datasets the API serves from memory."""
import csv
import re
from dataclasses import dataclass
from pathlib import Path

from planner.domain import Coordinate, TruckStop
from planner.repositories import PlaceKey, normalize_city, place_key

_PARENTHETICAL = re.compile(r"\s*\(.*?\)")
# Census appends the place type to every name ("Abilene city"); longest first so
# "city and borough" is not cut down to "city and".
_PLACE_SUFFIXES = (
    "city and borough", "consolidated government", "metropolitan government", "unified government",
    "urban county", "zona urbana", "comunidad", "municipality", "township", "borough", "village",
    "town", "city", "cdp", "ccd", "plantation",
)
# The Census internal point of San Francisco is in the Pacific (the Farallon Islands belong to the
# city), so the routing service finds no road near it.
_CENTROID_OVERRIDES = {place_key("San Francisco", "CA"): Coordinate(37.7749, -122.4194)}
# Everyday names for places the Census lists under a longer name.
_ALIASES = {
    ("Nashville", "TN"): ("Nashville-Davidson", "TN"),
    ("Lexington", "KY"): ("Lexington-Fayette", "KY"),
    ("Boise", "ID"): ("Boise City", "ID"),
}


@dataclass(frozen=True, slots=True)
class Place:
    state: str
    name: str
    location: Coordinate


@dataclass(frozen=True, slots=True)
class BuildReport:
    rows_read: int
    non_us_rows: int
    duplicate_rows_merged: int
    unmatched: tuple[str, ...]
    stops_written: int


def strip_place_suffix(census_name: str) -> str:
    name = _PARENTHETICAL.sub("", census_name).strip()
    lowered = name.lower()
    for suffix in _PLACE_SUFFIXES:
        if lowered.endswith(" " + suffix):
            return name[: -len(suffix) - 1].strip()
    return name


def load_gazetteer(*paths: Path) -> dict[PlaceKey, Place]:
    """Parse Census gazetteer files in priority order; later files only fill names not yet seen.

    Within one file, colliding names prefer incorporated and larger places. The places file alone
    misses New England and other township-based areas, hence the county-subdivision fallback.
    """
    merged: dict[PlaceKey, Place] = {}
    for path in paths:
        for key, place in _load_one(path).items():
            merged.setdefault(key, place)
    for key, location in _CENTROID_OVERRIDES.items():
        if key in merged:
            merged[key] = Place(merged[key].state, merged[key].name, location)
    for (name, state), official in _ALIASES.items():
        target = merged.get(place_key(*official))
        if target is not None:
            merged.setdefault(place_key(name, state), Place(state, name, target.location))
    return merged


def _load_one(path: Path) -> dict[PlaceKey, Place]:
    best: dict[PlaceKey, tuple[tuple[bool, int], Place]] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        reader.fieldnames = [field.strip() for field in reader.fieldnames or ()]
        for row in reader:
            name = strip_place_suffix(row["NAME"])
            place = Place(row["USPS"], name, Coordinate(float(row["INTPTLAT"]), float(row["INTPTLONG"])))
            rank = (row["FUNCSTAT"].strip() == "A", int(row["ALAND"]))
            key = place_key(name, place.state)
            if key not in best or rank > best[key][0]:
                best[key] = (rank, place)
    return {key: place for key, (_, place) in best.items()}


def build_truck_stops(
    fuel_csv: Path, places: dict[PlaceKey, Place]
) -> tuple[list[TruckStop], BuildReport]:
    """Drop non-US rows, merge duplicate listings (lowest price wins), geocode by city centroid."""
    us_states = {place.state for place in places.values()}
    cheapest: dict[tuple[str, str, str, str], TruckStop] = {}
    unmatched: list[str] = []
    rows_read = non_us = merged = 0

    with fuel_csv.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            rows_read += 1
            city, state = row["City"].strip(), row["State"].strip().upper()
            if state not in us_states:
                non_us += 1
                continue
            place = places.get(place_key(city, state))
            if place is None:
                unmatched.append(f"{city}, {state}")
                continue
            stop = TruckStop(
                opis_id=int(row["OPIS Truckstop ID"]),
                name=row["Truckstop Name"].strip(),
                address=row["Address"].strip(),
                city=city,
                state=state,
                price_per_gallon=float(row["Retail Price"]),
                location=place.location,
            )
            key = (str(stop.opis_id), stop.address, normalize_city(city), state)
            if key in cheapest:
                merged += 1
            if key not in cheapest or stop.price_per_gallon < cheapest[key].price_per_gallon:
                cheapest[key] = stop

    stops = sorted(cheapest.values(), key=lambda stop: stop.opis_id)
    report = BuildReport(rows_read, non_us, merged, tuple(unmatched), len(stops))
    return stops, report
