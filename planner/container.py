"""Composition root: the only place concrete dependencies are constructed and wired together."""
from functools import lru_cache

import requests
from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured

from planner.location_resolver import LocationResolver
from planner.optimizer import FuelOptimizer
from planner.repositories import CityRepository, TruckStopRepository
from planner.route_index import RouteIndex
from planner.routing import CachingRoutingClient, OpenRouteServiceClient
from planner.trip_planner import TripPlanner


@lru_cache(maxsize=1)
def get_trip_planner() -> TripPlanner:
    """Build once per process; datasets are loaded into memory on first use."""
    if not settings.ORS_API_KEY:
        raise ImproperlyConfigured("ORS_API_KEY is not set.")

    routing = CachingRoutingClient(
        OpenRouteServiceClient(
            api_key=settings.ORS_API_KEY,
            base_url=settings.ORS_BASE_URL,
            session=requests.Session(),
            timeout=(settings.ORS_CONNECT_TIMEOUT_SECONDS, settings.ORS_READ_TIMEOUT_SECONDS),
        ),
        cache,
        settings.ROUTE_CACHE_SECONDS,
    )
    cities = CityRepository.from_csv(settings.PLANNER_DATA_DIR / "cities.csv")
    stops = TruckStopRepository.from_csv(settings.PLANNER_DATA_DIR / "truck_stops.csv")
    return TripPlanner(
        resolver=LocationResolver(cities),
        routing=routing,
        route_index=RouteIndex(stops, settings.STOP_CORRIDOR_MILES),
        optimizer=FuelOptimizer(settings.VEHICLE_RANGE_MILES, settings.VEHICLE_MILES_PER_GALLON),
        starting_fuel_search_miles=settings.STOP_CORRIDOR_MILES,
    )
