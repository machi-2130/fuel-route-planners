from unittest import TestCase

from planner.domain import Coordinate, Route, TruckStop
from planner.repositories import TruckStopRepository
from planner.geo import distance_miles
from planner.route_index import RouteIndex


def truck_stop(name: str, lat: float, lng: float) -> TruckStop:
    return TruckStop(abs(hash(name)) % 10_000, name, "I-70", "Town", "KS", 3.0, Coordinate(lat, lng))


class RouteIndexTests(TestCase):
    def setUp(self) -> None:
        # Straight east-west route along 40 N, vertices a degree apart (~53 miles) so the
        # index has to subdivide long segments.
        geometry = tuple((float(lng), 40.0) for lng in range(-100, -89))
        distance = distance_miles(40.0, -100.0, 40.0, -90.0)
        self.route = Route(geometry, distance, 600.0)
        self.stops = TruckStopRepository(
            [
                truck_stop("near-mid-segment", 40.05, -95.5),  # ~3.5 mi off the road, between vertices
                truck_stop("too-far", 41.0, -95.0),  # ~69 mi off the road
                truck_stop("off-the-end", 40.0, -80.0),  # nowhere near the route
            ]
        )

    def test_returns_only_stops_inside_the_corridor_with_distance_driven(self) -> None:
        found = RouteIndex(self.stops, corridor_miles=10).stops_along(self.route)

        self.assertEqual([item.stop.name for item in found], ["near-mid-segment"])
        expected = distance_miles(40.0, -100.0, 40.0, -95.5)
        self.assertAlmostEqual(found[0].mile_marker, expected, delta=2.0)

    def test_results_are_ordered_along_the_route(self) -> None:
        stops = TruckStopRepository([truck_stop("late", 40.0, -92.0), truck_stop("early", 40.0, -98.0)])

        found = RouteIndex(stops, corridor_miles=10).stops_along(self.route)

        self.assertEqual([item.stop.name for item in found], ["early", "late"])

    def test_wider_corridor_includes_more_stops(self) -> None:
        found = RouteIndex(self.stops, corridor_miles=80).stops_along(self.route)

        self.assertCountEqual([item.stop.name for item in found], ["near-mid-segment", "too-far"])
