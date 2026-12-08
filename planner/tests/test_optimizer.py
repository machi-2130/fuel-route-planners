import random
from unittest import TestCase

from planner.domain import Coordinate, NoFeasibleFuelPlan, StopOnRoute, TruckStop
from planner.optimizer import FuelOptimizer


def stop_at(mile_marker: float, price: float) -> StopOnRoute:
    truck_stop = TruckStop(1, f"Stop {mile_marker}", "I-0", "Town", "TX", price, Coordinate(0.0, 0.0))
    return StopOnRoute(truck_stop, mile_marker)


def cheapest_cost_by_dp(markers: list[int], prices: list[int], trip: int, tank: int) -> float | None:
    """Exact optimum with 1 mile per gallon (cost = miles bought x price), by DP over (stop, fuel)."""
    nodes = [(0, 0), *zip(markers, prices), (trip, 0)]
    infinity = float("inf")
    best = [0 if fuel == tank else infinity for fuel in range(tank + 1)]
    for index, (marker, price) in enumerate(nodes):
        for fuel in range(tank):  # buying one more mile of fuel here
            best[fuel + 1] = min(best[fuel + 1], best[fuel] + price)
        if index == len(nodes) - 1:
            break
        gap = nodes[index + 1][0] - marker
        best = [best[fuel + gap] if fuel + gap <= tank else infinity for fuel in range(tank + 1)]
    result = min(best)
    return None if result == infinity else float(result)


class FuelOptimizerTests(TestCase):
    def setUp(self) -> None:
        self.optimizer = FuelOptimizer(range_miles=500, miles_per_gallon=10)

    def test_trip_within_range_buys_nothing(self) -> None:
        plan = self.optimizer.plan([stop_at(100, 3.0)], trip_miles=400)

        self.assertEqual(plan.purchases, ())
        self.assertEqual(plan.total_cost, 0)
        self.assertAlmostEqual(plan.gallons_burned, 40)

    def test_drives_to_cheapest_reachable_stop_and_buys_only_what_is_needed(self) -> None:
        stops = [stop_at(100, 4.0), stop_at(400, 3.0), stop_at(700, 3.5)]

        plan = self.optimizer.plan(stops, trip_miles=800)

        self.assertEqual([purchase.mile_marker for purchase in plan.purchases], [400])
        self.assertAlmostEqual(plan.purchases[0].gallons, 30)  # 300 miles still to go after the 100 left
        self.assertAlmostEqual(plan.total_cost, 90)

    def test_fills_up_when_no_cheaper_stop_is_in_range(self) -> None:
        stops = [stop_at(400, 3.0), stop_at(850, 4.0)]

        plan = self.optimizer.plan(stops, trip_miles=1200)

        self.assertEqual([purchase.mile_marker for purchase in plan.purchases], [400, 850])
        self.assertAlmostEqual(plan.purchases[0].gallons, 40)  # full tank (400 miles) at the cheap stop
        self.assertAlmostEqual(plan.purchases[1].gallons, 30)  # 350 miles to go, 50 already in the tank

    def test_raises_when_gap_exceeds_range(self) -> None:
        with self.assertRaises(NoFeasibleFuelPlan):
            self.optimizer.plan([stop_at(100, 3.0)], trip_miles=800)

    def test_ignores_stops_outside_the_trip(self) -> None:
        plan = self.optimizer.plan([stop_at(-5, 1.0), stop_at(900, 1.0)], trip_miles=400)

        self.assertEqual(plan.purchases, ())

    def test_starting_tank_on_a_long_trip_is_a_full_tank(self) -> None:
        plan = self.optimizer.plan([stop_at(400, 3.0)], trip_miles=800, initial_fill_stop=stop_at(0, 3.0))

        self.assertAlmostEqual(plan.starting_fuel_cost, 150)  # 50 gallons
        self.assertAlmostEqual(plan.total_cost, 240)  # plus 30 gallons at mile 400

    def test_starting_tank_on_a_short_trip_pays_only_for_fuel_burned(self) -> None:
        plan = self.optimizer.plan([], trip_miles=200, initial_fill_stop=stop_at(0, 3.0))

        self.assertAlmostEqual(plan.starting_fuel_cost, 60)  # 20 gallons, not 50
        self.assertAlmostEqual(plan.total_cost, 60)

    def test_matches_exact_dp_solution_on_random_trips(self) -> None:
        rng = random.Random(7)
        tank = 20
        optimizer = FuelOptimizer(range_miles=tank, miles_per_gallon=1)
        for _ in range(400):
            trip = rng.randint(5, 90)
            markers = sorted(rng.sample(range(1, trip), k=rng.randint(0, min(10, trip - 1))))
            prices = [rng.randint(1, 9) for _ in markers]
            expected = cheapest_cost_by_dp(markers, prices, trip, tank)
            stops = [stop_at(marker, price) for marker, price in zip(markers, prices)]

            if expected is None:
                with self.assertRaises(NoFeasibleFuelPlan):
                    optimizer.plan(stops, trip)
            else:
                self.assertAlmostEqual(optimizer.plan(stops, trip).total_cost, expected, msg=f"{markers} {prices} {trip}")
