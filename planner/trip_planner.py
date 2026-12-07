"""Orchestrates one trip: resolve locations, fetch the route, pick fuel stops."""
from planner.domain import Coordinate, PlannedTrip, StartingFuelUnavailable
from planner.routing import RoutingClient
from planner.location_resolver import LocationResolver
from planner.optimizer import FuelOptimizer
from planner.route_index import RouteIndex


class TripPlanner:
    def __init__(
        self,
        resolver: LocationResolver,
        routing: RoutingClient,
        route_index: RouteIndex,
        optimizer: FuelOptimizer,
        starting_fuel_search_miles: float = 10.0,
    ) -> None:
        self._resolver = resolver
        self._routing = routing
        self._route_index = route_index
        self._optimizer = optimizer
        self._starting_fuel_search_miles = starting_fuel_search_miles

    def plan(
        self,
        start: Coordinate | str,
        finish: Coordinate | str,
        include_starting_fuel: bool = False,
    ) -> PlannedTrip:
        route = self._routing.get_route(self._resolver.resolve(start), self._resolver.resolve(finish))
        stops = self._route_index.stops_along(route)
        initial_fill_stop = None
        if include_starting_fuel:
            start_stops = [
                stop for stop in stops if 0.0 <= stop.mile_marker <= self._starting_fuel_search_miles
            ]
            if not start_stops:
                raise StartingFuelUnavailable(
                    f"No truck stop with a fuel price was found within "
                    f"{self._starting_fuel_search_miles:.0f} route miles of the start."
                )
            initial_fill_stop = min(
                start_stops,
                key=lambda stop: (stop.stop.price_per_gallon, stop.mile_marker),
            )
        plan = self._optimizer.plan(stops, route.distance_miles, initial_fill_stop)
        return PlannedTrip(route, plan)
