from django.contrib import admin

from .models import HealthReport, Station


@admin.register(Station)
class StationAdmin(admin.ModelAdmin):
    list_display = ("station_id", "region", "created_at")
    search_fields = ("station_id",)
    list_filter = ("region",)


@admin.register(HealthReport)
class HealthReportAdmin(admin.ModelAdmin):
    list_display = (
        "station",
        "timestamp",
        "connectivity_status",
        "latency_ms",
        "error_count",
        "hygiene_score",
    )
    list_filter = ("connectivity_status",)
    search_fields = ("station__station_id",)
    raw_id_fields = ("station",)
