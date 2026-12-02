from rest_framework import serializers
from responders.models import RescueTeam, Resource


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
