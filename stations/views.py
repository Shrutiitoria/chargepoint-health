import logging

from django.views.generic import TemplateView
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from .selectors import (
    get_health_metrics,
    get_station_with_latest_report,
    get_unhealthy_stations,
)
from .serializers import (
    HealthMetricsSerializer,
    HealthReportCreatedSerializer,
    HealthReportSerializer,
    StationHealthSerializer,
    UnhealthyStationListSerializer,
    UnhealthyStationSerializer,
    UnhealthyStationsQuerySerializer,
)
from .services import create_health_report, get_hygiene_threshold

logger = logging.getLogger(__name__)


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
        if not serializer.is_valid():
            logger.warning(
                "Rejected health report: station=%s errors=%s",
                request.data.get("station_id")
                if hasattr(request.data, "get")
                else None,
                serializer.errors,
            )
            raise ValidationError(serializer.errors)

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
        station = get_station_with_latest_report(station_id)

        if station is None:
            raise NotFound("Station or health report not found.")

        return Response(StationHealthSerializer(station).data)


class UnhealthyStationsPagination(LimitOffsetPagination):
    default_limit = 50
    max_limit = 500

    def get_paginated_response(self, data, threshold):
        return Response(
            {
                "threshold": threshold,
                "count": self.count,
                "next": self.get_next_link(),
                "previous": self.get_previous_link(),
                "results": data,
            }
        )


class UnhealthyStationsView(APIView):
    pagination_class = UnhealthyStationsPagination

    @extend_schema(
        parameters=[UnhealthyStationsQuerySerializer],
        responses={200: UnhealthyStationListSerializer},
        summary="List stations with poor hygiene",
        description=(
            "Stations whose latest report is offline or scores below the "
            "threshold, worst score first. Paginated with `limit` / `offset`."
        ),
    )
    def get(self, request):
        query = UnhealthyStationsQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        threshold = query.validated_data.get("threshold", get_hygiene_threshold())

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(
            get_unhealthy_stations(threshold), request, view=self
        )

        return paginator.get_paginated_response(
            UnhealthyStationSerializer(page, many=True).data, threshold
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
