from rest_framework import generics
from core.auth import IsAegisAdmin
from responders.models import RescueTeam
from responders.serializers import RescueTeamSerializer


class RescueTeamListCreateView(generics.ListCreateAPIView):
    """GET /api/v1/teams/ and POST /api/v1/teams/ (Admin only)."""

    permission_classes = [IsAegisAdmin]
    serializer_class = RescueTeamSerializer

    def get_queryset(self):
        queryset = RescueTeam.objects.prefetch_related("resources").all()
        availability = self.request.query_params.get("availability_status")
        team_type = self.request.query_params.get("team_type")
        region_code = self.request.query_params.get("region_code")

        if availability:
            queryset = queryset.filter(availability_status=availability.upper())
        if team_type:
            queryset = queryset.filter(team_type=team_type.upper())
        if region_code:
            queryset = queryset.filter(region_code=region_code)
        return queryset
