from django.db import models
from django.db.models import Q


class Station(models.Model):
    """
    Represents an EV charging station.
    """

    station_id = models.CharField(max_length=100, unique=True)

    # Region can be populated when station metadata is available.
    # NULL (not "") means "unknown", so metrics group it as a missing region.
    region = models.CharField(  # noqa: DJ001
        max_length=100, blank=True, null=True, db_index=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    # Current state, copied from the station's newest report on ingest.
    # "Latest health" and "unhealthy stations" read these instead of
    # searching the (much larger) report history. Only a report with a
    # newer timestamp may replace them, so late, older reports can't.
    latest_report = models.ForeignKey(
        "HealthReport",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    latest_report_at = models.DateTimeField(null=True, blank=True)
    latest_score = models.FloatField(null=True, blank=True)
    latest_connectivity_status = models.CharField(max_length=10, blank=True, default="")

    class Meta:
        ordering = ["station_id"]
        indexes = [
            models.Index(fields=["latest_score"], name="station_latest_score_idx"),
            models.Index(
                fields=["latest_connectivity_status"],
                name="station_latest_status_idx",
            ),
        ]

    def __str__(self):
        return self.station_id


class HealthReport(models.Model):
    """
    Stores historical health reports received from a station.
    """

    class ConnectivityStatus(models.TextChoices):
        ONLINE = "online", "Online"
        OFFLINE = "offline", "Offline"

    station = models.ForeignKey(
        Station, on_delete=models.CASCADE, related_name="health_reports"
    )

    timestamp = models.DateTimeField()

    connectivity_status = models.CharField(
        max_length=10, choices=ConnectivityStatus.choices
    )

    latency_ms = models.FloatField()

    error_count = models.PositiveIntegerField()

    firmware_version = models.CharField(max_length=100)

    # Will be calculated in Segment 4.
    hygiene_score = models.FloatField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]

        indexes = [
            models.Index(fields=["timestamp"], name="health_timestamp_idx"),
        ]

        constraints = [
            # One report per station per timestamp: retried or redelivered
            # reports are recognised as duplicates instead of double-counted.
            # Its index also serves "latest report for a station" lookups
            # (PostgreSQL scans a b-tree in either direction).
            models.UniqueConstraint(
                fields=["station", "timestamp"],
                name="unique_station_report_timestamp",
            ),
            models.CheckConstraint(
                condition=Q(latency_ms__gte=0), name="latency_non_negative"
            ),
            models.CheckConstraint(
                condition=(
                    Q(hygiene_score__isnull=True)
                    | Q(hygiene_score__gte=0, hygiene_score__lte=100)
                ),
                name="hygiene_score_valid",
            ),
        ]

    def __str__(self):
        return f"{self.station.station_id} - {self.timestamp}"
