
from django.urls import path

from .views import (
    HealthReportIngestionView,
    StationLatestHealthView,
    UnhealthyStationsView,
    HealthMetricsView,
)


urlpatterns = [
    path(
        "health-reports/",
        HealthReportIngestionView.as_view(),
        name="health-report-ingestion",
    ),

    path(
        "stations/unhealthy/",
        UnhealthyStationsView.as_view(),
        name="unhealthy-stations",
    ),

    path(
        "stations/<str:station_id>/health/",
        StationLatestHealthView.as_view(),
        name="station-latest-health",
    ),
    path(
        "metrics/", 
        HealthMetricsView.as_view(), 
        name="health-metrics"),
    
]
