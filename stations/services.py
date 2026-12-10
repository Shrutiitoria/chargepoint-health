import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q

from .models import HealthReport, Station

logger = logging.getLogger(__name__)

# Scoring configuration
CONNECTIVITY_WEIGHT = 0.40
LATENCY_WEIGHT = 0.30
ERROR_WEIGHT = 0.30


def calculate_latency_score(latency_ms):
    """
    Calculate score based on network latency.
    """

    if latency_ms <= 100:
        return 100

    elif latency_ms <= 200:
        return 80

    elif latency_ms <= 500:
        return 50

    elif latency_ms <= 1000:
        return 20

    return 0


def calculate_error_score(error_count):
    """
    Calculate score based on error count.
    """

    if error_count == 0:
        return 100

    elif error_count <= 2:
        return 80

    elif error_count <= 5:
        return 50

    elif error_count <= 10:
        return 20

    return 0


def calculate_hygiene_score(connectivity_status, latency_ms, error_count):
    """
    Calculate overall network hygiene score (0-100).
    """

    connectivity_score = 100 if connectivity_status == "online" else 0

    latency_score = calculate_latency_score(latency_ms)

    error_score = calculate_error_score(error_count)

    final_score = (
        connectivity_score * CONNECTIVITY_WEIGHT
        + latency_score * LATENCY_WEIGHT
        + error_score * ERROR_WEIGHT
    )

    return round(final_score, 2)


@transaction.atomic
def create_health_report(validated_data):
    """
    Store a health report and its hygiene score.

    Idempotent per (station_id, timestamp): stations retry on timeouts and
    queues redeliver, so a report already stored is returned unchanged
    instead of being counted twice (first write wins).

    Returns (report, created).
    """

    station_id = validated_data.pop("station_id")
    region = validated_data.pop("region", None)

    station, _ = Station.objects.get_or_create(station_id=station_id)

    # Region is optional metadata; keep the most recent non-empty value.
    if region and station.region != region:
        station.region = region
        station.save(update_fields=["region"])

    existing = HealthReport.objects.filter(
        station=station, timestamp=validated_data["timestamp"]
    ).first()
    if existing is not None:
        logger.info(
            "Duplicate health report ignored: station=%s timestamp=%s",
            station_id,
            validated_data["timestamp"].isoformat(),
        )
        return existing, False

    hygiene_score = calculate_hygiene_score(
        connectivity_status=validated_data["connectivity_status"],
        latency_ms=validated_data["latency_ms"],
        error_count=validated_data["error_count"],
    )

    try:
        # Savepoint, so losing a race with a concurrent duplicate doesn't
        # break the surrounding transaction.
        with transaction.atomic():
            report = HealthReport.objects.create(
                station=station, hygiene_score=hygiene_score, **validated_data
            )
    except IntegrityError:
        report = HealthReport.objects.get(
            station=station, timestamp=validated_data["timestamp"]
        )
        return report, False

    update_station_latest_state(station, report)

    return report, True


def update_station_latest_state(station, report):
    """
    Point the station's current state at `report`, if it is newer than
    what the station already has.

    A single conditional UPDATE, so it is safe under concurrent ingestion:
    PostgreSQL re-checks the WHERE clause after waiting on a row lock, so
    the newest timestamp always wins and the state only moves forward.
    """

    Station.objects.filter(pk=station.pk).filter(
        Q(latest_report_at__isnull=True) | Q(latest_report_at__lt=report.timestamp)
    ).update(
        latest_report=report,
        latest_report_at=report.timestamp,
        latest_score=report.hygiene_score,
        latest_connectivity_status=report.connectivity_status,
    )


def get_hygiene_threshold():
    return settings.HYGIENE_SCORE_THRESHOLD


def is_poor_hygiene(score, threshold=None, connectivity_status=None):
    """
    A station has poor hygiene when it is offline, or when its score
    is below the threshold.

    Offline is flagged unconditionally: with connectivity weighted at
    40%, an offline station with perfect latency and no errors would
    otherwise score exactly 60 and slip past the default threshold.
    """

    if connectivity_status == HealthReport.ConnectivityStatus.OFFLINE:
        return True

    if score is None:
        return False

    if threshold is None:
        threshold = get_hygiene_threshold()

    return score < threshold
