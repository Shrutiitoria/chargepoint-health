import pytest
from rest_framework.test import APIClient

INGEST_URL = "/api/health-reports/"


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def make_payload():
    """Build a valid health report payload, overriding any field."""

    def _make(**overrides):
        payload = {
            "station_id": "CP-TEST-001",
            "timestamp": "2026-12-10T10:00:00Z",
            "connectivity_status": "online",
            "latency_ms": 45,
            "error_count": 0,
            "firmware_version": "1.0.0",
        }
        payload.update(overrides)
        return payload

    return _make


@pytest.fixture
def ingest(api_client, make_payload):
    """Post a health report through the real API and assert it was created."""

    def _ingest(**overrides):
        response = api_client.post(
            INGEST_URL, make_payload(**overrides), format="json"
        )
        assert response.status_code == 201, response.data
        return response

    return _ingest
