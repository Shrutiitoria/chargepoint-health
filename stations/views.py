from django.views.generic import TemplateView
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .selectors import (
    get_health_metrics,
    get_latest_station_report,
    get_unhealthy_stations,
)
from .serializers import (
    HealthMetricsSerializer,
    HealthReportCreatedSerializer,
    HealthReportSerializer,
    StationHealthSerializer,
    UnhealthyStationListSerializer,
    UnhealthyStationSerializer,
)
from .services import create_health_report, get_hygiene_threshold


class HealthReportIngestionView(APIView):
    @extend_schema(
        request=HealthReportSerializer,
        responses={
            201: HealthReportCreatedSerializer,
            200: OpenApiResponse(
                HealthReportCreatedSerializer,
                description=(
                    "Duplicate: a report for this station and timestamp was "
                    "already stored. The stored report is returned unchanged."
                ),
            ),
        },
        summary="Ingest a station health report",
        description=(
            "Idempotent per (station_id, timestamp), so stations can safely "
            "retry. A new report returns 201; a repeat returns 200 with "
            "`duplicate: true`."
        ),
    )
    def post(self, request):
        serializer = HealthReportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        report, created = create_health_report(serializer.validated_data.copy())

        return Response(
            {
                "message": (
                    "Health report received successfully"
                    if created
                    else "Duplicate report; already stored"
                ),
                "station_id": report.station.station_id,
                "report_id": report.id,
                "hygiene_score": report.hygiene_score,
                "duplicate": not created,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class StationLatestHealthView(APIView):
    @extend_schema(
        responses={200: StationHealthSerializer},
        summary="Latest health status for a station",
    )
    def get(self, request, station_id):

        report = get_latest_station_report(station_id)

        if report is None:
            return Response(
                {"error": "Station or health report not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        station = report.station
        station.latest_report = report

        serializer = StationHealthSerializer(station)

        return Response(serializer.data)


class UnhealthyStationsView(APIView):
    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="threshold",
                type=float,
                required=False,
                description=(
                    "Score below which a station is flagged. "
                    "Defaults to HYGIENE_SCORE_THRESHOLD (60)."
                ),
            ),
        ],
        responses={200: UnhealthyStationListSerializer},
        summary="List stations with poor hygiene",
    )
    def get(self, request):

        threshold = request.query_params.get("threshold")

        if threshold is None:
            threshold = get_hygiene_threshold()
        else:
            field = serializers.FloatField(min_value=0, max_value=100)
            try:
                threshold = field.run_validation(threshold)
            except serializers.ValidationError as exc:
                return Response(
                    {"threshold": exc.detail},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        stations = get_unhealthy_stations(threshold)

        serializer = UnhealthyStationSerializer(stations, many=True)

        return Response(
            {
                "threshold": threshold,
                "count": len(serializer.data),
                "results": serializer.data,
            }
        )


class HealthMetricsView(APIView):
    @extend_schema(
        responses={200: HealthMetricsSerializer},
        summary="Aggregated health metrics, overall and per region",
    )
    def get(self, request):
        return Response(get_health_metrics())


class DashboardView(TemplateView):
    """
    Read-only HTML dashboard. All data is loaded in the browser from the
    public JSON APIs above, so the page adds no new backend logic.
    """

    template_name = "stations/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["threshold"] = get_hygiene_threshold()
        return context
