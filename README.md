# Fuel Route Planner API

Django API that takes a start and finish inside the USA and returns the driving route, the cheapest places to fuel up along it (vehicle range 500 miles), and the total fuel cost at 10 mpg.

- One external call per request: a single OpenRouteService directions call. Locations, truck stops and the optimizer all run locally on in-memory data.
- Stack: Python 3.12, Django 6.1, Django REST Framework, `requests`.

## Live demo

- Try it in the browser: <https://fuel-route-planners.onrender.com/>
- API endpoint: `POST https://fuel-route-planners.onrender.com/api/v1/route`

```bash
curl -X POST https://fuel-route-planners.onrender.com/api/v1/route \
  -H "Content-Type: application/json" \
  -d '{"start": "New York, NY", "finish": "Los Angeles, CA"}'
```

The demo runs on Render's free tier, which puts the instance to sleep when it is idle. The first request after a quiet period can take up to a minute while it wakes up; if the page does not load right away, wait a moment and reload. Requests after that return in about a second.

## Run it

```bash
python -m venv .venv && .venv/Scripts/activate        # source .venv/bin/activate on macOS/Linux
pip install -r requirements.txt

cp .env.example .env                                    # then fill in ORS_API_KEY (free key: openrouteservice.org)
python manage.py test planner                           # 41 tests, no network or database needed
python manage.py runserver
```

Then open <http://127.0.0.1:8000/> for a small page where you enter a start and finish and see the cost, the fuel stops and the route on a map. It calls the same API described below.

The routing base URL defaults to `https://api.heigit.org/openrouteservice` (the old `api.openrouteservice.org` host was shut down on 2026-11-24). Override it with `ORS_BASE_URL` if it moves again.

Production: `gunicorn config.wsgi --workers 4` with `DJANGO_DEBUG=false`, `DJANGO_SECRET_KEY` and `DJANGO_ALLOWED_HOSTS` set.

## API

`POST /api/v1/route`

```json
{ "start": "New York, NY", "finish": { "lat": 34.05, "lng": -118.24 } }
```

Each endpoint is either `"City, ST"` or `{"lat", "lng"}`. Both are resolved locally, so they never trigger a geocoding call.

Response (abridged):

```json
{
  "distance_miles": 2809.1,
  "duration_minutes": 2694,
  "gallons_burned": 280.91,
  "starting_fuel_included": true,
  "starting_fuel_cost": 161.95,
  "total_fuel_cost": 842.97,
  "fuel_stops": [
    { "name": "SHEETZ #639", "city": "Youngstown", "state": "OH", "price_per_gallon": 3.059,
      "mile_marker": 393.9, "gallons_purchased": 6.1, "cost": 18.55, "is_starting_fuel": false,
      "location": {"lat": 41.1, "lng": -80.6} }
  ],
  "map": { "type": "FeatureCollection", "features": ["route LineString", "one Point per fuel stop"] }
}
```

`map` is GeoJSON: paste it into <https://geojson.io> to see the route and stops.
By default the total covers all the fuel the trip uses. The starting tank is priced at the cheapest listed
truck stop within 10 route miles of the start (a full 50 gallons, or only the fuel the trip burns if it is
shorter than 500 miles), and the fuel bought along the way is added to it. The starting purchase is marked
`"is_starting_fuel": true`. If there is no priced stop near the start, the starting tank is left out and
`starting_fuel_included` is `false`. Send `"include_starting_fuel": false` to charge only for fuel bought
along the route.

Errors always use `{"error": {"code", "message"}}`:

| Status | code | Cause |
|---|---|---|
| 400 | `invalid_request` | Malformed body, out-of-range coordinates |
| 404 | `location_not_found` | Unknown city, bad `City, ST`, or outside the contiguous USA |
| 422 | `no_route_found` | Provider cannot route between the points |
| 422 | `no_feasible_fuel_plan` | A road stretch over 500 miles with no truck stop |
| 502 | `routing_provider_error` | Provider failure, bad credentials, rate limit |
| 504 | `routing_timeout` | Provider timed out |

## How it works

```
view -> TripPlanner -> LocationResolver      "City, ST" / lat,lng -> Coordinate   (local gazetteer)
                    -> RoutingClient         1 HTTP call (cached by start/finish) (OpenRouteService)
                    -> RouteIndex            truck stops within 10 mi of the route, with mile markers
                    -> FuelOptimizer         cheapest fuel plan
```

- Optimizer: the classic gas-station greedy. The car starts with a full tank. At each stop it buys just enough to reach the nearest cheaper stop within range; if none is in range it fills up and drives to the cheapest stop within range. The start and destination are treated as free stops, so one rule covers every case. A unit test compares it with an exact DP solver on 400 random trips.
- Speed: datasets load into memory once per process. `RouteIndex` buckets stops and route points on a spatial grid (no per-stop scan of the route) and resamples the route to about 0.5-2 mile spacing. NY to LA (2,800 mi, 35k route points) takes about 25 ms of local compute. Repeat trips skip the provider call via the Django cache. Responses are gzipped.
- Layout: services take their dependencies through the constructor. `container.py` is the only place that builds concrete objects. `RoutingClient` is a `Protocol`, so the provider is swappable and tests use a fake.

## Data

`python manage.py build_truck_stop_dataset` regenerates `planner/data/{truck_stops,cities}.csv` from `data/raw/` (the supplied fuel CSV plus the US Census gazetteers `2024_Gaz_place_national` and `2024_Gaz_cousubs_national`, downloaded into `data/raw/gazetteer/`). The generated CSVs are committed, so you only need to rerun it if the source data changes.

The build drops non-US rows (Canadian provinces), merges duplicate listings of the same truck stop keeping the lowest price, and geocodes each stop to its city centroid.

## Known limits

- Stop locations are city centroids, not exact addresses (the CSV has none, and highway exit text cannot be geocoded reliably). Stops are matched within a 10-mile corridor (`STOP_CORRIDOR_MILES`). A stop may sit a few miles off the road in reality. Upgrade path: geocode exact addresses and shrink the corridor.
- About 3% of US rows (247 of ~7,500) name places the Census files do not list (mostly unincorporated communities) and are dropped.
- Duplicate listings with different prices are merged to the lowest price.
- The supplied price list is sparse in places: it has only 16 rows in California (8 after merging duplicates), for example. A route with more than 500 miles of road and no listed stop returns `422 no_feasible_fuel_plan`. Portland to Los Angeles does, because it runs through California.
- The starting tank is priced at a stop within 10 route miles of the start. Some start cities have none in this dataset (for example Los Angeles and San Francisco), and then the starting tank is not counted.
- The optimizer minimises cost only, so it may include short top-ups when a slightly cheaper stop is just ahead.
