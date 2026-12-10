from django.db.models import Avg, Count, Q

from .models import HealthReport, Station
from .services import get_hygiene_threshold


def get_station_with_latest_report(station_id):
    """
    Return the station with its latest report loaded, or None if the
    station is unknown or has no reports.
    """

    return (
        Station.objects.select_related("latest_report")
        .filter(station_id=station_id, latest_report__isnull=False)
        .first()
    )


def get_unhealthy_stations(threshold=None):
    """
    Return stations whose latest report is offline or has
    a hygiene score below the threshold, worst score first.

    Reads the station's stored current state, so the cost depends on the
    number of stations, not on the size of the report history.
    """

    if threshold is None:
        threshold = get_hygiene_threshold()

    return Station.objects.filter(
        Q(latest_score__lt=threshold)
        | Q(latest_connectivity_status=HealthReport.ConnectivityStatus.OFFLINE)
    ).order_by("latest_score", "station_id")


def get_health_metrics():
    overall = HealthReport.objects.aggregate(
        total_reports=Count("id"),
        average_latency=Avg("latency_ms"),
    )

    regional_metrics = (
        HealthReport.objects.values("station__region")
        .annotate(
            total_reports=Count("id"),
            average_latency=Avg("latency_ms"),
        )
        .order_by("station__region")
    )

    stations = Station.objects.filter(latest_report__isnull=False).aggregate(
        reporting=Count("id"),
        offline=Count(
            "id",
            filter=Q(
                latest_connectivity_status=HealthReport.ConnectivityStatus.OFFLINE
            ),
        ),
    )

    return {
        "total_stations": stations["reporting"],
        "offline_stations": stations["offline"],
        "total_reports": overall["total_reports"],
        "average_latency_ms": round(overall["average_latency"], 2)
        if overall["average_latency"] is not None
        else 0,
        "regional_metrics": [
            {
                "region": item["station__region"],
                "total_reports": item["total_reports"],
                "average_latency_ms": round(item["average_latency"], 2),
            }
            for item in regional_metrics
        ],
    }
