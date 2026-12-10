"""Dashboard page and demo-data command."""

import pytest
from django.core.management import call_command

from stations.models import HealthReport, Station

pytestmark = pytest.mark.django_db


def test_dashboard_page_renders(client):
    response = client.get("/")

    assert response.status_code == 200
    content = response.content.decode()
    assert "Station Health" in content
    assert "/api/stations/unhealthy/" in content
    assert "const DEFAULT_THRESHOLD = 60" in content


def test_dashboard_uses_configured_threshold(client, settings):
    settings.HYGIENE_SCORE_THRESHOLD = 75

    response = client.get("/")

    assert "const DEFAULT_THRESHOLD = 75" in response.content.decode()


def test_seed_demo_creates_stations_and_reports():
    call_command("seed_demo", stations=5, reports=3, stdout=None)

    assert Station.objects.count() == 5
    assert HealthReport.objects.count() == 15
    assert not Station.objects.filter(region__isnull=True).exists()


def test_seed_demo_clear_replaces_existing_data():
    call_command("seed_demo", stations=5, reports=2)
    call_command("seed_demo", stations=2, reports=2, clear=True)

    assert Station.objects.count() == 2
