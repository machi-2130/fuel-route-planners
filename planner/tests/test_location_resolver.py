from pathlib import Path
from unittest import TestCase

from planner.domain import Coordinate, LocationNotFound
from planner.repositories import CityRepository, place_key
from planner.location_resolver import LocationResolver

DALLAS = Coordinate(32.79, -96.77)


class LocationResolverTests(TestCase):
    def setUp(self) -> None:
        cities = CityRepository({place_key("Dallas", "TX"): DALLAS, place_key("Saint Louis", "MO"): Coordinate(38.63, -90.24)})
        self.resolver = LocationResolver(cities)

    def test_resolves_city_and_state_ignoring_case_and_spacing(self) -> None:
        self.assertEqual(self.resolver.resolve("  dallas ,tx"), DALLAS)

    def test_expands_common_abbreviations(self) -> None:
        self.assertEqual(self.resolver.resolve("St. Louis, MO"), Coordinate(38.63, -90.24))

    def test_passes_through_coordinates_inside_the_usa(self) -> None:
        self.assertEqual(self.resolver.resolve(DALLAS), DALLAS)

    def test_rejects_coordinates_outside_the_usa(self) -> None:
        with self.assertRaises(LocationNotFound):
            self.resolver.resolve(Coordinate(51.5, -0.12))

    def test_rejects_unknown_city(self) -> None:
        with self.assertRaises(LocationNotFound):
            self.resolver.resolve("Atlantis, TX")

    def test_rejects_text_without_state(self) -> None:
        with self.assertRaises(LocationNotFound):
            self.resolver.resolve("Dallas")


class BundledCityDataTests(TestCase):
    """Checks on the generated planner/data/cities.csv itself."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.cities = CityRepository.from_csv(Path(__file__).resolve().parents[1] / "data" / "cities.csv")

    def test_everyday_names_for_long_census_names_resolve(self) -> None:
        for city, state in [("Nashville", "TN"), ("Lexington", "KY"), ("Boise", "ID")]:
            with self.subTest(city=city):
                self.assertIsNotNone(self.cities.find(city, state))

    def test_san_francisco_point_is_on_land_not_in_the_pacific(self) -> None:
        self.assertGreater(self.cities.find("San Francisco", "CA").lng, -122.6)
