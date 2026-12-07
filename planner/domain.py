"""Value objects shared across the planner, and the errors it raises (each maps to one HTTP status in api.py)."""
from dataclasses import dataclass

# (lng, lat) like GeoJSON. Plain tuples because a route can have tens of thousands of points.
LngLat = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Coordinate:
    lat: float
    lng: float


@dataclass(frozen=True, slots=True)
class TruckStop:
    opis_id: int
    name: str
    address: str
    city: str
    state: str
    price_per_gallon: float
    location: Coordinate


@dataclass(frozen=True, slots=True)
class Route:
    """Driving route as returned by the routing provider."""

    geometry: tuple[LngLat, ...]
    distance_miles: float
    duration_minutes: float


@dataclass(frozen=True, slots=True)
class StopOnRoute:
    """A truck stop inside the route corridor, positioned by distance driven from the start."""

    stop: TruckStop
    mile_marker: float


@dataclass(frozen=True, slots=True)
class FuelPurchase:
    stop: TruckStop
    mile_marker: float
    gallons: float
    cost: float
    is_starting_fuel: bool = False


@dataclass(frozen=True, slots=True)
class FuelPlan:
    purchases: tuple[FuelPurchase, ...]
    gallons_burned: float
    starting_fuel_included: bool
    starting_fuel_cost: float
    total_cost: float


@dataclass(frozen=True, slots=True)
class PlannedTrip:
    route: Route
    plan: FuelPlan


class PlannerError(Exception):
    """Base class for every expected, user-facing planner failure."""

    code = "planner_error"


class LocationNotFound(PlannerError):
    code = "location_not_found"


class NoRouteFound(PlannerError):
    code = "no_route_found"


class NoFeasibleFuelPlan(PlannerError):
    """A stretch of road longer than the vehicle range has no truck stop."""

    code = "no_feasible_fuel_plan"


class StartingFuelUnavailable(PlannerError):
    """No priced truck stop is available near the trip origin."""

    code = "starting_fuel_unavailable"


class RoutingProviderError(PlannerError):
    code = "routing_provider_error"


class RoutingTimeout(PlannerError):
    code = "routing_timeout"
