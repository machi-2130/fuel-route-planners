from django.urls import path

from planner.api import RouteView

urlpatterns = [
    path("api/v1/route", RouteView.as_view(), name="route"),
]
