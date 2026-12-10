from rest_framework import serializers

from .models import HealthReport, Station
from .services import is_poor_hygiene


class HealthReportSerializer(serializers.ModelSerializer):
    """
    Validates an incoming health report.
    """

    station_id = serializers.CharField(
        max_length=100,
        write_only=True,
    )

    # Not part of the original payload; optional station metadata used
    # for the per-region metrics.
    region = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        write_only=True,
    )

    latency_ms = serializers.FloatField(min_value=0)

    error_count = serializers.IntegerField(min_value=0)

    class Meta:
        model = HealthReport

        fields = [
            "station_id",
            "region",
            "timestamp",
            "connectivity_status",
            "latency_ms",
            "error_count",
            "firmware_version",
        ]

    def validate_station_id(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError(
                "Station ID cannot be blank."
            )
        return value


class HealthReportCreatedSerializer(serializers.Serializer):
    message = serializers.CharField()
    station_id = serializers.CharField()
    report_id = serializers.IntegerField()
    hygiene_score = serializers.FloatField()


class LatestHealthSerializer(serializers.ModelSerializer):

    is_poor_hygiene = serializers.SerializerMethodField()

    class Meta:
        model = HealthReport
        fields = [
            "timestamp",
            "connectivity_status",
            "latency_ms",
            "error_count",
            "firmware_version",
            "hygiene_score",
            "is_poor_hygiene",
        ]

    def get_is_poor_hygiene(self, report) -> bool:
        return is_poor_hygiene(
            report.hygiene_score,
            connectivity_status=report.connectivity_status,
        )


class StationHealthSerializer(serializers.ModelSerializer):

    latest_health = serializers.SerializerMethodField()

    class Meta:
        model = Station
        fields = [
            "station_id",
            "region",
            "latest_health",
        ]

    def get_latest_health(self, station) -> LatestHealthSerializer:

        report = getattr(station, "latest_report", None)

        if not report:
            return None

        return LatestHealthSerializer(report).data


class UnhealthyStationSerializer(serializers.ModelSerializer):

    hygiene_score = serializers.FloatField(
        source="latest_score"
    )

    connectivity_status = serializers.CharField(
        source="latest_connectivity"
    )

    last_report_time = serializers.DateTimeField(
        source="latest_report_time"
    )

    class Meta:
        model = Station
        fields = [
            "station_id",
            "region",
            "hygiene_score",
            "connectivity_status",
            "last_report_time",
        ]


class UnhealthyStationListSerializer(serializers.Serializer):
    threshold = serializers.FloatField()
    count = serializers.IntegerField()
    results = UnhealthyStationSerializer(many=True)


class RegionMetricsSerializer(serializers.Serializer):
    region = serializers.CharField(allow_null=True)
    total_reports = serializers.IntegerField()
    average_latency_ms = serializers.FloatField()


class HealthMetricsSerializer(serializers.Serializer):
    total_reports = serializers.IntegerField()
    average_latency_ms = serializers.FloatField()
    regional_metrics = RegionMetricsSerializer(many=True)
