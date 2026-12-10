from django.db import migrations
from django.db.models import OuterRef, Subquery


def backfill(apps, schema_editor):
    """Copy each station's newest report into its current-state columns."""

    Station = apps.get_model("stations", "Station")
    HealthReport = apps.get_model("stations", "HealthReport")

    newest = HealthReport.objects.filter(station=OuterRef("pk")).order_by(
        "-timestamp", "-id"
    )

    Station.objects.update(
        latest_report_id=Subquery(newest.values("id")[:1]),
        latest_report_at=Subquery(newest.values("timestamp")[:1]),
        latest_score=Subquery(newest.values("hygiene_score")[:1]),
        latest_connectivity_status=Subquery(
            newest.values("connectivity_status")[:1]
        ),
    )
    # Stations with no reports get NULL status from the subquery.
    Station.objects.filter(latest_connectivity_status__isnull=True).update(
        latest_connectivity_status=""
    )


class Migration(migrations.Migration):
    dependencies = [
        ("stations", "0003_station_latest_state"),
    ]

    operations = [
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
