from django.urls import path
from responders.views import RescueTeamListCreateView

urlpatterns = [
    path("teams/", RescueTeamListCreateView.as_view(), name="team-list-create"),
]
