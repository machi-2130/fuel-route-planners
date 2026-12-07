"""Routing provider contract, the OpenRouteService client, and a caching decorator that keeps repeat trips off the network."""
import logging
import time
from typing import Protocol

import requests
from django.core.cache import BaseCache

from planner.domain import Coordinate, NoRouteFound, Route, RoutingProviderError, RoutingTimeout

logger = logging.getLogger(__name__)

_DIRECTIONS_PATH = "/v2/directions/driving-car/geojson"
# ORS error codes for "no routable point near the coordinate" and "no route between the points".
_NO_ROUTE_CODES = {2009, 2010}
_UNLIMITED_SNAP_RADIUS = -1


class RoutingClient(Protocol):
    def get_route(self, start: Coordinate, finish: Coordinate) -> Route:
        """Return the driving route, or raise a PlannerError subclass."""
        ...


class OpenRouteServiceClient:
    """Exactly one HTTP call per route."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        session: requests.Session,
        timeout: tuple[float, float],
    ) -> None:
        self._api_key = api_key
        self._url = base_url.rstrip("/") + _DIRECTIONS_PATH
        self._session = session
        self._timeout = timeout

    def get_route(self, start: Coordinate, finish: Coordinate) -> Route:
        started = time.perf_counter()
        response = self._post(start, finish)
        self._raise_for_error(response)
        route = self._parse(response)
        logger.info("ORS route fetched in %.0f ms (%.0f mi)", (time.perf_counter() - started) * 1000, route.distance_miles)
        return route

    def _post(self, start: Coordinate, finish: Coordinate) -> requests.Response:
        body = {
            "coordinates": [[start.lng, start.lat], [finish.lng, finish.lat]],
            "radiuses": [_UNLIMITED_SNAP_RADIUS, _UNLIMITED_SNAP_RADIUS],
            "instructions": False,
            "units": "mi",
        }
        try:
            return self._session.post(
                self._url, json=body, headers={"Authorization": self._api_key}, timeout=self._timeout
            )
        except requests.Timeout as error:
            raise RoutingTimeout("The routing provider timed out.") from error
        except requests.RequestException as error:
            raise RoutingProviderError("The routing provider could not be reached.") from error

    @staticmethod
    def _raise_for_error(response: requests.Response) -> None:
        status = response.status_code
        if status == 200:
            return
        if status == 404 or (status == 400 and _error_code(response) in _NO_ROUTE_CODES):
            raise NoRouteFound("No drivable route exists between the two locations.")
        if status in (401, 403):
            raise RoutingProviderError("The routing provider rejected the configured credentials.")
        if status == 429:
            raise RoutingProviderError("The routing provider rate limit was reached.")
        raise RoutingProviderError(f"The routing provider failed with HTTP {status}.")

    @staticmethod
    def _parse(response: requests.Response) -> Route:
        try:
            feature = response.json()["features"][0]
            summary = feature["properties"]["summary"]
            geometry = tuple((float(lng), float(lat)) for lng, lat in feature["geometry"]["coordinates"])
            return Route(geometry, float(summary["distance"]), float(summary["duration"]) / 60)
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise RoutingProviderError("The routing provider returned an unexpected response.") from error


def _error_code(response: requests.Response) -> int | None:
    try:
        return int(response.json()["error"]["code"])
    except (ValueError, KeyError, TypeError):
        return None


class CachingRoutingClient:
    """Wraps any RoutingClient. Coordinates are rounded to ~100 m so near-identical trips share a key."""

    def __init__(self, inner: RoutingClient, cache: BaseCache, ttl_seconds: int) -> None:
        self._inner = inner
        self._cache = cache
        self._ttl_seconds = ttl_seconds

    def get_route(self, start: Coordinate, finish: Coordinate) -> Route:
        key = f"route:{start.lat:.3f},{start.lng:.3f}:{finish.lat:.3f},{finish.lng:.3f}"
        route = self._cache.get(key)
        if route is None:
            route = self._inner.get_route(start, finish)
            self._cache.set(key, route, self._ttl_seconds)
        return route
