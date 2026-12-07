from typing import Any
from unittest import TestCase

import requests

from planner.domain import Coordinate, NoRouteFound, RoutingProviderError, RoutingTimeout
from planner.routing import OpenRouteServiceClient

START, FINISH = Coordinate(40.7, -74.0), Coordinate(34.0, -118.2)
GOOD_BODY = {
    "features": [
        {
            "geometry": {"coordinates": [[-74.0, 40.7], [-118.2, 34.0]]},
            "properties": {"summary": {"distance": 2790.5, "duration": 150_000}},
        }
    ]
}


class FakeResponse:
    def __init__(self, status_code: int, body: Any = None) -> None:
        self.status_code = status_code
        self._body = body

    def json(self) -> Any:
        if self._body is None:
            raise ValueError("no body")
        return self._body


class FakeSession:
    def __init__(self, outcome: FakeResponse | Exception) -> None:
        self.outcome = outcome
        self.calls: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def client_for(outcome: FakeResponse | Exception) -> tuple[OpenRouteServiceClient, FakeSession]:
    session = FakeSession(outcome)
    return OpenRouteServiceClient("<API_KEY>", "https://ors.test/", session, (1, 2)), session  # type: ignore[arg-type]


class OpenRouteServiceClientTests(TestCase):
    def test_parses_route_with_a_single_request(self) -> None:
        client, session = client_for(FakeResponse(200, GOOD_BODY))

        route = client.get_route(START, FINISH)

        self.assertEqual(len(session.calls), 1)
        self.assertEqual(session.calls[0]["url"], "https://ors.test/v2/directions/driving-car/geojson")
        self.assertEqual(session.calls[0]["json"]["coordinates"], [[-74.0, 40.7], [-118.2, 34.0]])
        self.assertEqual(session.calls[0]["headers"], {"Authorization": "<API_KEY>"})
        self.assertEqual(route.geometry, ((-74.0, 40.7), (-118.2, 34.0)))
        self.assertEqual(route.distance_miles, 2790.5)
        self.assertEqual(route.duration_minutes, 2500)

    def test_not_found_maps_to_no_route(self) -> None:
        with self.assertRaises(NoRouteFound):
            client_for(FakeResponse(404, {"error": {"code": 2010}}))[0].get_route(START, FINISH)

    def test_unroutable_point_error_code_maps_to_no_route(self) -> None:
        with self.assertRaises(NoRouteFound):
            client_for(FakeResponse(400, {"error": {"code": 2010}}))[0].get_route(START, FINISH)

    def test_other_bad_request_is_a_provider_error(self) -> None:
        with self.assertRaises(RoutingProviderError):
            client_for(FakeResponse(400, {"error": {"code": 2004}}))[0].get_route(START, FINISH)

    def test_rejected_credentials_do_not_leak_the_key(self) -> None:
        with self.assertRaises(RoutingProviderError) as caught:
            client_for(FakeResponse(403))[0].get_route(START, FINISH)

        self.assertNotIn("<API_KEY>", str(caught.exception))

    def test_rate_limit_is_a_provider_error(self) -> None:
        with self.assertRaises(RoutingProviderError):
            client_for(FakeResponse(429))[0].get_route(START, FINISH)

    def test_timeout_maps_to_routing_timeout(self) -> None:
        with self.assertRaises(RoutingTimeout):
            client_for(requests.ReadTimeout())[0].get_route(START, FINISH)

    def test_connection_failure_maps_to_provider_error(self) -> None:
        with self.assertRaises(RoutingProviderError):
            client_for(requests.ConnectionError())[0].get_route(START, FINISH)

    def test_malformed_success_body_is_a_provider_error(self) -> None:
        with self.assertRaises(RoutingProviderError):
            client_for(FakeResponse(200, {"features": []}))[0].get_route(START, FINISH)
