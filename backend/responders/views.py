from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.auth import IsAegisAdmin
from responders.models import EmergencyStation, RescueTeam
from responders.serializers import EmergencyStationSerializer, RescueTeamSerializer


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


class EmergencyStationListCreateView(generics.ListCreateAPIView):
    """GET /api/v1/stations/ and POST /api/v1/stations/ (Admin only)."""

    permission_classes = [IsAegisAdmin]
    serializer_class = EmergencyStationSerializer

    def get_queryset(self):
        qs = EmergencyStation.objects.prefetch_related("teams").all()
        station_type = self.request.query_params.get("station_type")
        active_only = self.request.query_params.get("is_active")
        if station_type:
            qs = qs.filter(station_type=station_type.upper())
        if active_only is not None:
            qs = qs.filter(is_active=active_only.lower() in ("true", "1", "yes"))
        return qs


class EmergencyStationDetailView(APIView):
    """GET/PATCH/DELETE /api/v1/stations/<uuid:station_id>/ (Admin only)."""

    permission_classes = [IsAegisAdmin]

    def get(self, request, station_id):
        station = get_object_or_404(EmergencyStation, id=station_id)
        return Response(EmergencyStationSerializer(station).data, status=status.HTTP_200_OK)

    def patch(self, request, station_id):
        station = get_object_or_404(EmergencyStation, id=station_id)
        serializer = EmergencyStationSerializer(station, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        return Response(EmergencyStationSerializer(updated).data, status=status.HTTP_200_OK)

    def delete(self, request, station_id):
        station = get_object_or_404(EmergencyStation, id=station_id)
        if station.teams.exists():
            return Response(
                {
                    "detail": (
                        "Cannot hard-delete a station referenced by rescue teams or historical assignments. "
                        "Deactivate the station instead."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )
        station.delete()
        return Response({"detail": "Station deleted."}, status=status.HTTP_200_OK)


class EmergencyStationToggleActiveView(APIView):
    """POST /api/v1/stations/<uuid:station_id>/toggle/ — activate or deactivate a station."""

    permission_classes = [IsAegisAdmin]

    def post(self, request, station_id):
        station = get_object_or_404(EmergencyStation, id=station_id)
        station.is_active = not station.is_active
        station.operational_status = (
            EmergencyStation.OperationalStatus.ACTIVE
            if station.is_active
            else EmergencyStation.OperationalStatus.INACTIVE
        )
        station.save(update_fields=["is_active", "operational_status", "updated_at"])
        return Response(EmergencyStationSerializer(station).data, status=status.HTTP_200_OK)
