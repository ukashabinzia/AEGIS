from rest_framework import serializers
from responders.models import EmergencyStation, RescueTeam, Resource


class ResourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Resource
        fields = [
            "id",
            "name",
            "resource_type",
            "quantity",
            "region_code",
            "is_demo_data",
            "updated_at",
        ]
        read_only_fields = ["id", "updated_at"]


class RescueTeamSerializer(serializers.ModelSerializer):
    resources = ResourceSerializer(many=True, read_only=True)
    station_name = serializers.CharField(source="station.name", read_only=True, default="")
    station_is_active = serializers.SerializerMethodField()
    category_label = serializers.CharField(source="get_team_type_display", read_only=True)
    current_latitude = serializers.FloatField(required=False)
    current_longitude = serializers.FloatField(required=False)

    class Meta:
        model = RescueTeam
        fields = [
            "id",
            "team_code",
            "name",
            "team_type",
            "category_label",
            "availability_status",
            "current_latitude",
            "current_longitude",
            "personnel_count",
            "contact_info",
            "station",
            "station_name",
            "station_is_active",
            "region_code",
            "is_demo_data",
            "resources",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "station_name",
            "station_is_active",
            "category_label",
            "created_at",
            "updated_at",
        ]

    def get_station_is_active(self, obj) -> bool:
        if obj.station is None:
            return True
        return bool(obj.station.is_active)

    def validate_current_latitude(self, value: float) -> float:
        if value < -90.0 or value > 90.0:
            raise serializers.ValidationError("Latitude must be between -90 and 90.")
        return value

    def validate_current_longitude(self, value: float) -> float:
        if value < -180.0 or value > 180.0:
            raise serializers.ValidationError("Longitude must be between -180 and 180.")
        return value

    def validate(self, attrs):
        station = attrs.get("station") or (self.instance.station if self.instance else None)
        if "current_latitude" not in attrs and self.instance is None:
            if station is not None:
                attrs["current_latitude"] = station.latitude
            else:
                raise serializers.ValidationError(
                    {"current_latitude": "Latitude is required when no parent station is specified."}
                )
        if "current_longitude" not in attrs and self.instance is None:
            if station is not None:
                attrs["current_longitude"] = station.longitude
            else:
                raise serializers.ValidationError(
                    {"current_longitude": "Longitude is required when no parent station is specified."}
                )
        return attrs


class EmergencyStationSerializer(serializers.ModelSerializer):
    teams = RescueTeamSerializer(many=True, read_only=True)
    linked_team_count = serializers.SerializerMethodField()
    total_teams = serializers.SerializerMethodField()
    available_teams = serializers.SerializerMethodField()
    deployed_teams = serializers.SerializerMethodField()

    class Meta:
        model = EmergencyStation
        fields = [
            "id",
            "name",
            "station_type",
            "address",
            "latitude",
            "longitude",
            "contact_number",
            "available_resources",
            "capacity",
            "operational_status",
            "is_active",
            "linked_team_count",
            "total_teams",
            "available_teams",
            "deployed_teams",
            "teams",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "linked_team_count",
            "total_teams",
            "available_teams",
            "deployed_teams",
            "teams",
            "created_at",
            "updated_at",
        ]

    def get_linked_team_count(self, obj) -> int:
        return obj.teams.count()

    def get_total_teams(self, obj) -> int:
        return obj.teams.count()

    def get_available_teams(self, obj) -> int:
        return sum(
            1
            for t in obj.teams.all()
            if t.availability_status == RescueTeam.AvailabilityStatus.AVAILABLE
        )

    def get_deployed_teams(self, obj) -> int:
        return sum(
            1 for t in obj.teams.all() if t.availability_status in RescueTeam.DEPLOYED_STATUSES
        )

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError("Station name must be at least 2 characters.")
        return cleaned

    def validate_address(self, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise serializers.ValidationError("Station address is required.")
        return cleaned

    def validate_latitude(self, value: float) -> float:
        if value < -90.0 or value > 90.0:
            raise serializers.ValidationError("Latitude must be between -90 and 90.")
        return value

    def validate_longitude(self, value: float) -> float:
        if value < -180.0 or value > 180.0:
            raise serializers.ValidationError("Longitude must be between -180 and 180.")
        return value

    def validate(self, attrs):
        op_status = attrs.get("operational_status")
        is_active = attrs.get("is_active")
        if op_status == EmergencyStation.OperationalStatus.INACTIVE and is_active is None:
            attrs["is_active"] = False
        elif op_status == EmergencyStation.OperationalStatus.ACTIVE and is_active is None:
            attrs["is_active"] = True
        elif is_active is False and op_status is None:
            attrs["operational_status"] = EmergencyStation.OperationalStatus.INACTIVE
        elif is_active is True and op_status is None:
            attrs["operational_status"] = EmergencyStation.OperationalStatus.ACTIVE
        return attrs
