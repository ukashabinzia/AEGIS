from django.urls import path
from responders.views import (
    EmergencyStationDetailView,
    EmergencyStationListCreateView,
    EmergencyStationToggleActiveView,
    RescueTeamListCreateView,
)

urlpatterns = [
    path("teams/", RescueTeamListCreateView.as_view(), name="team-list-create"),
    path("stations/", EmergencyStationListCreateView.as_view(), name="station-list-create"),
    path("stations/<uuid:station_id>/", EmergencyStationDetailView.as_view(), name="station-detail"),
    path(
        "stations/<uuid:station_id>/toggle/",
        EmergencyStationToggleActiveView.as_view(),
        name="station-toggle-active",
    ),
]
