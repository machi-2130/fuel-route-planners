from django.urls import path

from planner.api import RouteView, demo_page

urlpatterns = [
    path("", demo_page, name="demo"),
    path("api/v1/route", RouteView.as_view(), name="route"),
]
