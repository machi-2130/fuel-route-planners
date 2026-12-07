"""Cost-minimising fuel stop selection (classic gas-station greedy)."""
from collections.abc import Sequence
from dataclasses import dataclass

from planner.domain import FuelPlan, FuelPurchase, NoFeasibleFuelPlan, StopOnRoute

_EPSILON = 1e-9


@dataclass(frozen=True, slots=True)
class _Node:
    """A position on the route. `stop` is None for the virtual start and destination."""

    mile_marker: float
    price: float
    stop: StopOnRoute | None


class FuelOptimizer:
    """Plans purchases for a vehicle that starts with a full tank and must reach the destination.

    The start and destination are modelled as free (price 0) stops, so one rule covers every case:
    at each stop, buy just enough to reach the nearest cheaper stop within range; if none is in
    range, fill up and drive to the cheapest stop within range.
    """

    def __init__(self, range_miles: float, miles_per_gallon: float) -> None:
        self._range = range_miles
        self._mpg = miles_per_gallon

    def plan(
        self,
        stops: Sequence[StopOnRoute],
        trip_miles: float,
        initial_fill_stop: StopOnRoute | None = None,
    ) -> FuelPlan:
        nodes = self._build_nodes(stops, trip_miles)
        destination = len(nodes) - 1
        starting_fuel_cost = 0.0
        purchases: list[FuelPurchase] = []
        if initial_fill_stop is not None:
            gallons = self._range / self._mpg
            starting_fuel_cost = gallons * initial_fill_stop.stop.price_per_gallon
            purchases.append(
                FuelPurchase(
                    initial_fill_stop.stop,
                    0.0,
                    gallons,
                    starting_fuel_cost,
                    is_starting_fuel=True,
                )
            )
        position, fuel_miles = 0, self._range

        while position != destination:
            reachable = self._reachable(nodes, position)
            if not reachable:
                raise NoFeasibleFuelPlan(
                    f"No truck stop within {self._range:.0f} miles after mile {nodes[position].mile_marker:.0f}."
                )
            current = nodes[position]
            cheaper = next((index for index in reachable if nodes[index].price < current.price), None)
            if cheaper is not None:
                target, buy_miles = cheaper, max(0.0, nodes[cheaper].mile_marker - current.mile_marker - fuel_miles)
            else:
                target = self._cheapest_farthest(nodes, reachable)
                buy_miles = self._range - fuel_miles

            if buy_miles > _EPSILON and current.stop is not None:
                purchases.append(self._purchase(current, buy_miles))
            fuel_miles += buy_miles - (nodes[target].mile_marker - current.mile_marker)
            position = target

        return FuelPlan(
            purchases=tuple(purchases),
            gallons_burned=trip_miles / self._mpg,
            starting_fuel_included=initial_fill_stop is not None,
            starting_fuel_cost=starting_fuel_cost,
            total_cost=sum(purchase.cost for purchase in purchases),
        )

    def _build_nodes(self, stops: Sequence[StopOnRoute], trip_miles: float) -> list[_Node]:
        between = sorted(
            (item for item in stops if 0.0 <= item.mile_marker <= trip_miles),
            key=lambda item: item.mile_marker,
        )
        return [
            _Node(0.0, 0.0, None),
            *(_Node(item.mile_marker, item.stop.price_per_gallon, item) for item in between),
            _Node(trip_miles, 0.0, None),
        ]

    def _reachable(self, nodes: list[_Node], position: int) -> list[int]:
        reachable: list[int] = []
        for index in range(position + 1, len(nodes)):
            if nodes[index].mile_marker - nodes[position].mile_marker > self._range + _EPSILON:
                break
            reachable.append(index)
        return reachable

    @staticmethod
    def _cheapest_farthest(nodes: list[_Node], candidates: list[int]) -> int:
        return min(candidates, key=lambda index: (nodes[index].price, -nodes[index].mile_marker))

    def _purchase(self, node: _Node, buy_miles: float) -> FuelPurchase:
        assert node.stop is not None
        gallons = buy_miles / self._mpg
        return FuelPurchase(node.stop.stop, node.mile_marker, gallons, gallons * node.price)
