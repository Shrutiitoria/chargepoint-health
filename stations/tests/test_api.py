"""Integration tests: HTTP API -> services -> PostgreSQL."""

import logging
from datetime import timedelta

import pytest
from django.utils import timezone

from stations.models import HealthReport, Station

from .conftest import INGEST_URL

pytestmark = pytest.mark.django_db


# --- Ingestion -------------------------------------------------------------


def test_ingestion_creates_station_and_report(ingest):
    response = ingest()

    assert response.data["station_id"] == "CP-TEST-001"
    assert response.data["hygiene_score"] == 100.0
    assert Station.objects.count() == 1
    assert HealthReport.objects.filter(station__station_id="CP-TEST-001").exists()


def test_ingestion_reuses_existing_station(ingest):
    ingest(timestamp="2026-12-10T10:00:00Z")
    ingest(timestamp="2026-12-10T10:05:00Z")

    assert Station.objects.count() == 1
    assert HealthReport.objects.count() == 2


def test_duplicate_report_is_idempotent(api_client, make_payload, ingest):
    first = ingest()

    retry = api_client.post(INGEST_URL, make_payload(), format="json")

    assert retry.status_code == 200
    assert retry.data["duplicate"] is True
    assert retry.data["report_id"] == first.data["report_id"]
    assert first.data["duplicate"] is False
    assert HealthReport.objects.count() == 1


def test_duplicate_keeps_first_report(api_client, make_payload, ingest):
    ingest(latency_ms=45)

    api_client.post(INGEST_URL, make_payload(latency_ms=999), format="json")

    assert HealthReport.objects.get().latency_ms == 45


def test_same_timestamp_different_stations_are_not_duplicates(ingest):
    ingest(station_id="CP-A")
    ingest(station_id="CP-B")

    assert HealthReport.objects.count() == 2


def test_ingestion_stores_hygiene_score(ingest):
    ingest(
        station_id="CP-TEST-002",
        connectivity_status="offline",
        latency_ms=800,
        error_count=12,
    )

    report = HealthReport.objects.get(station__station_id="CP-TEST-002")

    # 0 * 0.4 + 20 * 0.3 + 0 * 0.3
    assert report.hygiene_score == 6.0


def test_ingestion_sets_optional_region(ingest):
    ingest(region="us-west")

    assert Station.objects.get(station_id="CP-TEST-001").region == "us-west"


@pytest.mark.parametrize(
    "overrides, bad_field",
    [
        ({"latency_ms": -1}, "latency_ms"),
        ({"error_count": -1}, "error_count"),
        ({"connectivity_status": "unknown"}, "connectivity_status"),
        ({"timestamp": "not-a-date"}, "timestamp"),
        ({"station_id": "   "}, "station_id"),
        ({"latency_ms": "fast"}, "latency_ms"),
    ],
)
def test_ingestion_rejects_invalid_values(
    api_client, make_payload, overrides, bad_field
):
    response = api_client.post(INGEST_URL, make_payload(**overrides), format="json")

    assert response.status_code == 400
    assert bad_field in response.data
    assert HealthReport.objects.count() == 0


def test_ingestion_rejects_future_timestamp(api_client, make_payload):
    future = (timezone.now() + timedelta(hours=1)).isoformat()

    response = api_client.post(
        INGEST_URL, make_payload(timestamp=future), format="json"
    )

    assert response.status_code == 400
    assert "timestamp" in response.data


def test_ingestion_allows_small_clock_skew(ingest):
    ingest(timestamp=(timezone.now() + timedelta(seconds=60)).isoformat())


def test_rejected_report_is_logged(api_client, make_payload, caplog):
    with caplog.at_level(logging.WARNING, logger="stations.views"):
        api_client.post(INGEST_URL, make_payload(latency_ms=-1), format="json")

    assert "Rejected health report: station=CP-TEST-001" in caplog.text


@pytest.mark.parametrize(
    "missing",
    [
        "station_id",
        "timestamp",
        "connectivity_status",
        "latency_ms",
        "error_count",
        "firmware_version",
    ],
)
def test_ingestion_requires_all_fields(api_client, make_payload, missing):
    payload = make_payload()
    del payload[missing]

    response = api_client.post(INGEST_URL, payload, format="json")

    assert response.status_code == 400
    assert missing in response.data


# --- Stored current state ------------------------------------------------


def test_station_state_tracks_newest_report(ingest):
    ingest(timestamp="2026-12-10T10:00:00Z", latency_ms=45)
    ingest(timestamp="2026-12-10T12:00:00Z", connectivity_status="offline")

    station = Station.objects.get(station_id="CP-TEST-001")

    assert station.latest_report_at.isoformat() == "2026-12-10T12:00:00+00:00"
    assert station.latest_connectivity_status == "offline"
    assert station.latest_score == station.latest_report.hygiene_score


def test_late_older_report_does_not_replace_station_state(ingest):
    newest = ingest(timestamp="2026-12-10T12:00:00Z")
    ingest(timestamp="2026-12-10T09:00:00Z", connectivity_status="offline")

    station = Station.objects.get(station_id="CP-TEST-001")

    assert station.latest_report_id == newest.data["report_id"]
    assert station.latest_connectivity_status == "online"


def test_duplicate_does_not_change_station_state(api_client, make_payload, ingest):
    first = ingest()
    api_client.post(INGEST_URL, make_payload(latency_ms=999), format="json")

    station = Station.objects.get(station_id="CP-TEST-001")

    assert station.latest_report_id == first.data["report_id"]


# --- Latest station health -------------------------------------------------


def test_latest_health_returns_most_recent_report(api_client, ingest):
    ingest(timestamp="2026-12-10T10:00:00Z", latency_ms=45)
    ingest(timestamp="2026-12-10T12:00:00Z", latency_ms=300)
    # Arrives late but is older: must not become "latest".
    ingest(timestamp="2026-12-10T11:00:00Z", latency_ms=900)

    response = api_client.get("/api/stations/CP-TEST-001/health/")

    assert response.status_code == 200
    assert response.data["station_id"] == "CP-TEST-001"
    latest = response.data["latest_health"]
    assert latest["latency_ms"] == 300
    assert latest["hygiene_score"] == 85.0
    assert latest["is_poor_hygiene"] is False


def test_latest_health_flags_poor_hygiene(api_client, ingest):
    ingest(connectivity_status="offline", latency_ms=800, error_count=12)

    response = api_client.get("/api/stations/CP-TEST-001/health/")

    assert response.data["latest_health"]["is_poor_hygiene"] is True


def test_latest_health_flags_offline_station_with_good_metrics(api_client, ingest):
    ingest(connectivity_status="offline", latency_ms=50, error_count=0)

    response = api_client.get("/api/stations/CP-TEST-001/health/")

    latest = response.data["latest_health"]
    assert latest["hygiene_score"] == 60.0
    assert latest["is_poor_hygiene"] is True


def test_latest_health_unknown_station_returns_404(api_client):
    response = api_client.get("/api/stations/DOES-NOT-EXIST/health/")

    assert response.status_code == 404


# --- Unhealthy stations ----------------------------------------------------


def test_unhealthy_stations_uses_latest_report_only(api_client, ingest):
    # Bad station: latest report is poor.
    ingest(
        station_id="CP-BAD",
        connectivity_status="offline",
        latency_ms=800,
        error_count=12,
    )
    # Recovered station: was poor, latest report is healthy.
    ingest(
        station_id="CP-RECOVERED",
        timestamp="2026-12-10T09:00:00Z",
        connectivity_status="offline",
        latency_ms=800,
        error_count=12,
    )
    ingest(station_id="CP-RECOVERED", timestamp="2026-12-10T10:00:00Z")
    # Healthy station.
    ingest(station_id="CP-GOOD")

    response = api_client.get("/api/stations/unhealthy/")

    assert response.status_code == 200
    assert response.data["threshold"] == 60
    station_ids = [s["station_id"] for s in response.data["results"]]
    assert station_ids == ["CP-BAD"]
    assert response.data["count"] == 1
    assert response.data["results"][0]["hygiene_score"] == 6.0
    assert response.data["results"][0]["connectivity_status"] == "offline"


def test_unhealthy_stations_include_offline_regardless_of_score(api_client, ingest):
    # Offline but otherwise perfect: score 60, not below threshold 60.
    ingest(
        station_id="CP-OFFLINE",
        connectivity_status="offline",
        latency_ms=50,
        error_count=0,
    )
    ingest(station_id="CP-GOOD")

    response = api_client.get("/api/stations/unhealthy/")
    lenient = api_client.get("/api/stations/unhealthy/?threshold=0")

    assert [s["station_id"] for s in response.data["results"]] == ["CP-OFFLINE"]
    assert [s["station_id"] for s in lenient.data["results"]] == ["CP-OFFLINE"]


def test_station_back_online_is_no_longer_flagged(api_client, ingest):
    ingest(timestamp="2026-12-10T09:00:00Z", connectivity_status="offline")
    ingest(timestamp="2026-12-10T10:00:00Z", connectivity_status="online")

    response = api_client.get("/api/stations/unhealthy/")

    assert response.data["count"] == 0


def test_unhealthy_stations_custom_threshold(api_client, ingest):
    ingest(station_id="CP-OK", latency_ms=300, error_count=4)  # score 70

    default = api_client.get("/api/stations/unhealthy/")
    strict = api_client.get("/api/stations/unhealthy/?threshold=80")

    assert default.data["count"] == 0
    assert [s["station_id"] for s in strict.data["results"]] == ["CP-OK"]


def test_unhealthy_stations_are_paginated(api_client, ingest):
    for i in range(5):
        ingest(station_id=f"CP-{i}", connectivity_status="offline", error_count=i)

    first = api_client.get("/api/stations/unhealthy/?limit=2")
    last = api_client.get("/api/stations/unhealthy/?limit=2&offset=4")

    assert first.data["count"] == 5
    assert len(first.data["results"]) == 2
    assert "offset=2" in first.data["next"]
    assert first.data["previous"] is None
    assert len(last.data["results"]) == 1
    assert last.data["next"] is None


def test_unhealthy_pagination_keeps_threshold_in_links(api_client, ingest):
    for i in range(3):
        ingest(station_id=f"CP-{i}", latency_ms=300, error_count=4)  # score 70

    response = api_client.get("/api/stations/unhealthy/?threshold=80&limit=1")

    assert response.data["count"] == 3
    assert "threshold=80" in response.data["next"]


@pytest.mark.parametrize("bad", ["abc", "-1", "101"])
def test_unhealthy_stations_invalid_threshold(api_client, bad):
    response = api_client.get(f"/api/stations/unhealthy/?threshold={bad}")

    assert response.status_code == 400
    assert "threshold" in response.data


@pytest.mark.parametrize("query", ["limit=0", "limit=501", "offset=-1"])
def test_unhealthy_stations_invalid_paging(api_client, query):
    assert api_client.get(f"/api/stations/unhealthy/?{query}").status_code == 400


# --- Metrics ---------------------------------------------------------------


def test_metrics_empty_database(api_client):
    response = api_client.get("/api/metrics/")

    assert response.status_code == 200
    assert response.data == {
        "total_stations": 0,
        "offline_stations": 0,
        "total_reports": 0,
        "average_latency_ms": 0,
        "regional_metrics": [],
    }


def test_metrics_overall_and_per_region(api_client, ingest):
    ingest(station_id="CP-1", region="us-west", latency_ms=100)
    ingest(station_id="CP-2", region="us-west", latency_ms=200)
    ingest(station_id="CP-3", region="eu-central", latency_ms=60)

    ingest(
        station_id="CP-3",
        region="eu-central",
        latency_ms=60,
        timestamp="2026-12-10T11:00:00Z",
        connectivity_status="offline",
    )

    response = api_client.get("/api/metrics/")

    assert response.status_code == 200
    assert response.data["total_stations"] == 3
    assert response.data["offline_stations"] == 1
    assert response.data["total_reports"] == 4
    assert response.data["average_latency_ms"] == 105.0
    assert response.data["regional_metrics"] == [
        {"region": "eu-central", "total_reports": 2, "average_latency_ms": 60.0},
        {"region": "us-west", "total_reports": 2, "average_latency_ms": 150.0},
    ]


# --- API docs ----------------------------------------------------------------


def test_openapi_schema_is_served(api_client):
    response = api_client.get("/api/schema/")

    assert response.status_code == 200
    assert b"/api/health-reports/" in response.content


@pytest.mark.parametrize("url", ["/api/docs/", "/api/redoc/"])
def test_docs_pages_are_served(api_client, url):
    response = api_client.get(url)

    assert response.status_code == 200
