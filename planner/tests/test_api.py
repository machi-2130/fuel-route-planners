from unittest.mock import patch

from rest_framework.test import APISimpleTestCase

from planner.domain import (
    Coordinate,
    NoRouteFound,
    PlannerError,
    Route,
    RoutingProviderError,
    RoutingTimeout,
    StopOnRoute,
    TruckStop,
)
from planner.repositories import CityRepository, TruckStopRepository, place_key
from planner.location_resolver import LocationResolver
from planner.optimizer import FuelOptimizer
from planner.route_index import RouteIndex
from planner.trip_planner import TripPlanner

URL = "/api/v1/route"
CITIES = CityRepository(
    {place_key("Kansas City", "MO"): Coordinate(39.1, -94.6), place_key("Denver", "CO"): Coordinate(39.74, -104.99)}
)
# East-west route along 39.5 N, ~1000 miles, so at least one fuel stop is required.
ROUTE = Route(tuple((float(lng), 39.5) for lng in range(-110, -91)), 1000.0, 900.0)
STOP_DATA = [
    TruckStop(i, f"Stop {i}", "I-70", "Town", "KS", price, Coordinate(39.5, lng))
    for i, (lng, price) in enumerate([(-104.0, 3.2), (-100.0, 3.0), (-96.0, 3.4)], start=1)
]
STOPS = TruckStopRepository(STOP_DATA)
STOPS_WITH_START = TruckStopRepository(
    [TruckStop(0, "Start stop", "I-70", "Town", "KS", 2.5, Coordinate(39.5, -110.0)), *STOP_DATA]
)


class StubRouting:
    def __init__(self, error: PlannerError | None = None) -> None:
        self.error = error
        self.calls = 0

    def get_route(self, start: Coordinate, finish: Coordinate) -> Route:
        self.calls += 1
        if self.error:
            raise self.error
        return ROUTE


def planner_with(routing: StubRouting, stops: TruckStopRepository = STOPS) -> TripPlanner:
    return TripPlanner(
        LocationResolver(CITIES), routing, RouteIndex(stops, 10), FuelOptimizer(500, 10)
    )


class RouteApiTests(APISimpleTestCase):
    def post(self, body: object, routing: StubRouting | None = None):
        with patch("planner.api.get_trip_planner", return_value=planner_with(routing or StubRouting())):
            return self.client.post(URL, body, format="json")

    def test_returns_route_stops_and_total_cost(self) -> None:
        routing = StubRouting()

        response = self.post({"start": "Denver, CO", "finish": {"lat": 39.1, "lng": -94.6}}, routing)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(routing.calls, 1)
        self.assertEqual(body["distance_miles"], 1000.0)
        self.assertEqual(body["gallons_burned"], 100.0)
        self.assertFalse(body["starting_fuel_included"])
        self.assertEqual(body["starting_fuel_cost"], 0)
        self.assertGreater(len(body["fuel_stops"]), 0)
        self.assertAlmostEqual(body["total_fuel_cost"], sum(stop["cost"] for stop in body["fuel_stops"]), places=1)
        kinds = [feature["properties"]["kind"] for feature in body["map"]["features"]]
        self.assertEqual(kinds, ["route"] + ["fuel_stop"] * len(body["fuel_stops"]))

    def test_can_include_initial_full_tank_cost(self) -> None:
        with patch(
            "planner.api.get_trip_planner",
            return_value=planner_with(StubRouting(), STOPS_WITH_START),
        ):
            response = self.client.post(
                URL,
                {
                    "start": "Denver, CO",
                    "finish": "Kansas City, MO",
                    "include_starting_fuel": True,
                },
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["starting_fuel_included"])
        self.assertEqual(body["starting_fuel_cost"], 125.0)
        self.assertTrue(body["fuel_stops"][0]["is_starting_fuel"])
        self.assertEqual(body["fuel_stops"][0]["gallons_purchased"], 50.0)
        self.assertEqual(body["map"]["features"][1]["properties"]["kind"], "starting_fuel")
        self.assertAlmostEqual(body["total_fuel_cost"], sum(stop["cost"] for stop in body["fuel_stops"]))

    def test_starting_tank_is_included_by_default_when_a_stop_is_near_the_start(self) -> None:
        with patch(
            "planner.api.get_trip_planner",
            return_value=planner_with(StubRouting(), STOPS_WITH_START),
        ):
            response = self.client.post(URL, {"start": "Denver, CO", "finish": "Kansas City, MO"}, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["starting_fuel_included"])
        self.assertEqual(response.json()["starting_fuel_cost"], 125.0)

    def test_starting_tank_is_left_out_when_no_stop_is_near_the_start(self) -> None:
        response = self.post({"start": "Denver, CO", "finish": "Kansas City, MO", "include_starting_fuel": True})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["starting_fuel_included"])
        self.assertEqual(response.json()["starting_fuel_cost"], 0)

    def test_starting_tank_can_be_turned_off(self) -> None:
        with patch(
            "planner.api.get_trip_planner",
            return_value=planner_with(StubRouting(), STOPS_WITH_START),
        ):
            response = self.client.post(
                URL,
                {"start": "Denver, CO", "finish": "Kansas City, MO", "include_starting_fuel": False},
                format="json",
            )

        self.assertFalse(response.json()["starting_fuel_included"])
        self.assertEqual(response.json()["starting_fuel_cost"], 0)

    def test_demo_page_is_served_at_the_root(self) -> None:
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response["Content-Type"])
        self.assertIn(b"/api/v1/route", response.content)

    def test_invalid_body_is_400_with_error_envelope(self) -> None:
        response = self.post({"start": 123})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "invalid_request")
        self.assertIn("start", response.json()["error"]["details"])
        self.assertIn("finish", response.json()["error"]["details"])

    def test_out_of_range_coordinates_are_400(self) -> None:
        response = self.post({"start": {"lat": 120, "lng": 0}, "finish": "Denver, CO"})

        self.assertEqual(response.status_code, 400)

    def test_unknown_city_is_404(self) -> None:
        response = self.post({"start": "Atlantis, TX", "finish": "Denver, CO"})

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "location_not_found")

    def test_provider_failures_map_to_http_statuses(self) -> None:
        cases = [(NoRouteFound("x"), 422), (RoutingProviderError("x"), 502), (RoutingTimeout("x"), 504)]
        for error, expected in cases:
            with self.subTest(error=type(error).__name__):
                response = self.post({"start": "Denver, CO", "finish": "Kansas City, MO"}, StubRouting(error))

                self.assertEqual(response.status_code, expected)
                self.assertEqual(response.json()["error"]["code"], error.code)

    def test_infeasible_fuel_plan_is_422(self) -> None:
        sparse = TripPlanner(
            LocationResolver(CITIES), StubRouting(), RouteIndex(TruckStopRepository([]), 10), FuelOptimizer(500, 10)
        )

        with patch("planner.api.get_trip_planner", return_value=sparse):
            response = self.client.post(URL, {"start": "Denver, CO", "finish": "Kansas City, MO"}, format="json")

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["code"], "no_feasible_fuel_plan")


class FixedIndex:
    """Route index that returns the given stops, so a test controls the exact mile markers."""

    def __init__(self, *stops: StopOnRoute) -> None:
        self._stops = list(stops)

    def stops_along(self, route: Route) -> list[StopOnRoute]:
        return self._stops


class StartingFuelSearchDistanceTests(APISimpleTestCase):
    def plan_with_start_stop_at(self, mile_marker: float):
        start_stop = StopOnRoute(TruckStop(1, "Start", "I-70", "Town", "KS", 2.5, Coordinate(39.5, -110.0)), mile_marker)
        middle_stop = StopOnRoute(TruckStop(2, "Middle", "I-70", "Town", "KS", 3.0, Coordinate(39.5, -100.0)), 500.0)
        planner = TripPlanner(
            LocationResolver(CITIES), StubRouting(), FixedIndex(start_stop, middle_stop), FuelOptimizer(500, 10)
        )
        return planner.plan("Denver, CO", "Kansas City, MO")

    def test_a_stop_exactly_ten_route_miles_from_the_start_counts(self) -> None:
        self.assertTrue(self.plan_with_start_stop_at(10.0).plan.starting_fuel_included)

    def test_a_stop_just_past_ten_route_miles_does_not(self) -> None:
        self.assertFalse(self.plan_with_start_stop_at(10.01).plan.starting_fuel_included)
