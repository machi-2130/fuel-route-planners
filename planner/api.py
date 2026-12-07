"""HTTP layer: request validation, the view, the JSON response body, and the error handler."""
import logging
from pathlib import Path
from typing import Any

from django.http import HttpRequest, HttpResponse
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.views import exception_handler as drf_exception_handler

from planner.container import get_trip_planner
from planner.domain import (
    Coordinate,
    FuelPurchase,
    LocationNotFound,
    NoFeasibleFuelPlan,
    NoRouteFound,
    PlannedTrip,
    PlannerError,
    RoutingProviderError,
    RoutingTimeout,
    StartingFuelUnavailable,
)

logger = logging.getLogger(__name__)

_COORDINATE_DECIMALS = 5  # ~1 m; keeps the long route geometry compact

_STATUS_BY_ERROR: dict[type[PlannerError], int] = {
    LocationNotFound: status.HTTP_404_NOT_FOUND,
    NoRouteFound: status.HTTP_422_UNPROCESSABLE_ENTITY,
    NoFeasibleFuelPlan: status.HTTP_422_UNPROCESSABLE_ENTITY,
    StartingFuelUnavailable: status.HTTP_422_UNPROCESSABLE_ENTITY,
    RoutingProviderError: status.HTTP_502_BAD_GATEWAY,
    RoutingTimeout: status.HTTP_504_GATEWAY_TIMEOUT,
}


class _CoordinateSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lng = serializers.FloatField(min_value=-180, max_value=180)


class LocationField(serializers.Field):
    """Accepts {"lat", "lng"} or a "City, ST" string."""

    default_error_messages = {"invalid": 'Provide an object with "lat" and "lng", or a "City, ST" string.'}

    def to_internal_value(self, data: object) -> Coordinate | str:
        if isinstance(data, str) and data.strip():
            return data.strip()
        if isinstance(data, dict):
            parsed = _CoordinateSerializer(data=data)
            parsed.is_valid(raise_exception=True)
            return Coordinate(**parsed.validated_data)
        self.fail("invalid")

    def to_representation(self, value: Coordinate | str) -> object:
        return value


class RouteRequestSerializer(serializers.Serializer):
    start = LocationField()
    finish = LocationField()
    include_starting_fuel = serializers.BooleanField(required=False, default=False)


class RouteView(APIView):
    """POST /api/v1/route."""

    def post(self, request: Request) -> Response:
        serializer = RouteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        trip = get_trip_planner().plan(
            serializer.validated_data["start"],
            serializer.validated_data["finish"],
            include_starting_fuel=serializer.validated_data["include_starting_fuel"],
        )
        return Response(trip_to_payload(trip))


_DEMO_PAGE = Path(__file__).with_name("demo.html").read_text(encoding="utf-8")


def demo_page(request: HttpRequest) -> HttpResponse:
    """A small form and map for trying the API from a browser."""
    return HttpResponse(_DEMO_PAGE)


def trip_to_payload(trip: PlannedTrip) -> dict[str, Any]:
    """Builds the response body. Money is rounded to cents only here."""
    purchases = trip.plan.purchases
    return {
        "distance_miles": round(trip.route.distance_miles, 1),
        "duration_minutes": round(trip.route.duration_minutes),
        "gallons_burned": round(trip.plan.gallons_burned, 2),
        "starting_fuel_included": trip.plan.starting_fuel_included,
        "starting_fuel_cost": round(trip.plan.starting_fuel_cost, 2),
        "total_fuel_cost": round(trip.plan.total_cost, 2),
        "fuel_stops": [_stop_payload(purchase) for purchase in purchases],
        "map": _feature_collection(trip),
    }


def _stop_payload(purchase: FuelPurchase) -> dict[str, Any]:
    stop = purchase.stop
    return {
        "name": stop.name,
        "address": stop.address,
        "city": stop.city,
        "state": stop.state,
        "price_per_gallon": round(stop.price_per_gallon, 3),
        "mile_marker": round(purchase.mile_marker, 1),
        "gallons_purchased": round(purchase.gallons, 2),
        "cost": round(purchase.cost, 2),
        "is_starting_fuel": purchase.is_starting_fuel,
        "location": {"lat": stop.location.lat, "lng": stop.location.lng},
    }


def _feature_collection(trip: PlannedTrip) -> dict[str, Any]:
    """GeoJSON the client can render directly (for example by pasting it into geojson.io)."""
    route = {
        "type": "Feature",
        "properties": {"kind": "route"},
        "geometry": {
            "type": "LineString",
            "coordinates": [
                [round(lng, _COORDINATE_DECIMALS), round(lat, _COORDINATE_DECIMALS)]
                for lng, lat in trip.route.geometry
            ],
        },
    }
    stops = [
        {
            "type": "Feature",
            "properties": {
                "kind": "starting_fuel" if purchase.is_starting_fuel else "fuel_stop",
                "is_starting_fuel": purchase.is_starting_fuel,
                "order": order,
                "name": purchase.stop.name,
                "price_per_gallon": round(purchase.stop.price_per_gallon, 3),
                "cost": round(purchase.cost, 2),
            },
            "geometry": {
                "type": "Point",
                "coordinates": [purchase.stop.location.lng, purchase.stop.location.lat],
            },
        }
        for order, purchase in enumerate(trip.plan.purchases, start=1)
    ]
    return {"type": "FeatureCollection", "features": [route, *stops]}


def handle_exception(exc: Exception, context: dict[str, Any]) -> Response | None:
    """Renders every failure as {"error": {"code", "message"}}."""
    if isinstance(exc, PlannerError):
        http_status = _STATUS_BY_ERROR.get(type(exc), status.HTTP_500_INTERNAL_SERVER_ERROR)
        if http_status >= 500:
            logger.error("%s: %s", exc.code, exc, exc_info=exc)
        return Response({"error": {"code": exc.code, "message": str(exc)}}, status=http_status)

    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # unexpected error: let Django log it and return a 500
    code = "invalid_request" if response.status_code == status.HTTP_400_BAD_REQUEST else "request_error"
    response.data = {"error": {"code": code, "message": "The request was rejected.", "details": response.data}}
    return response
