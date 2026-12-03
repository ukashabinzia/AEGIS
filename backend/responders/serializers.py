from rest_framework import serializers
from responders.models import EmergencyStation, RescueTeam, Resource


class EmergencyStationSerializer(serializers.ModelSerializer):
    linked_team_count = serializers.SerializerMethodField()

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
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "linked_team_count", "created_at", "updated_at"]

    def get_linked_team_count(self, obj) -> int:
        return obj.teams.count()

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

    class Meta:
        model = RescueTeam
        fields = [
            "id",
            "team_code",
            "name",
            "team_type",
            "availability_status",
            "current_latitude",
            "current_longitude",
            "personnel_count",
            "contact_info",
            "station",
            "region_code",
            "is_demo_data",
            "resources",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_current_latitude(self, value: float) -> float:
        if value < -90.0 or value > 90.0:
            raise serializers.ValidationError("Latitude must be between -90 and 90.")
        return value

    def validate_current_longitude(self, value: float) -> float:
        if value < -180.0 or value > 180.0:
            raise serializers.ValidationError("Longitude must be between -180 and 180.")
        return value
