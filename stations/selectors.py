from django.db.models import Avg, Count, OuterRef, Q, Subquery

from .models import Station, HealthReport
from .services import get_hygiene_threshold


def get_latest_station_report(station_id):
    """
    Return the latest health report for a station.
    """

    return (
        HealthReport.objects
        .filter(station__station_id=station_id)
        .order_by("-timestamp", "-id")
        .first()
    )


def get_unhealthy_stations(threshold=None):
    """
    Return stations whose latest report is offline or has
    a hygiene score below the threshold.
    """

    if threshold is None:
        threshold = get_hygiene_threshold()

    latest_report = (
        HealthReport.objects
        .filter(station=OuterRef("pk"))
        .order_by("-timestamp", "-id")
    )

    return (
        Station.objects
        .annotate(
            latest_score=Subquery(
                latest_report.values("hygiene_score")[:1]
            ),
            latest_report_time=Subquery(
                latest_report.values("timestamp")[:1]
            ),
            latest_connectivity=Subquery(
                latest_report.values("connectivity_status")[:1]
            ),
        )
        .filter(
            Q(latest_score__lt=threshold)
            | Q(latest_connectivity=HealthReport.ConnectivityStatus.OFFLINE)
        )
        .order_by("latest_score", "station_id")
    )


def get_health_metrics():
    overall = HealthReport.objects.aggregate(
        total_reports=Count("id"),
        average_latency=Avg("latency_ms"),
    )

    regional_metrics = (
        HealthReport.objects
        .values("station__region")
        .annotate(
            total_reports=Count("id"),
            average_latency=Avg("latency_ms"),
        )
        .order_by("station__region")
    )

    return {
        "total_reports": overall["total_reports"],
        "average_latency_ms": round(overall["average_latency"], 2)
        if overall["average_latency"] is not None else 0,
        "regional_metrics": [
            {
                "region": item["station__region"],
                "total_reports": item["total_reports"],
                "average_latency_ms": round(item["average_latency"], 2),
            }
            for item in regional_metrics
        ],
    }
