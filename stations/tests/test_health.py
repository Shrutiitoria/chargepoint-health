"""Liveness and readiness probes."""

from unittest import mock

import pytest
from django.db.utils import OperationalError


def test_liveness_does_not_need_database(client):
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.django_db
def test_readiness_checks_database(client):
    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json()["checks"] == {"database": "ok"}


@pytest.mark.django_db
def test_readiness_returns_503_when_database_down(client):
    with mock.patch(
        "config.health.connection.cursor",
        side_effect=OperationalError("connection refused"),
    ):
        response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"


def test_probes_are_not_cached(client):
    response = client.get("/healthz")

    assert "no-cache" in response["Cache-Control"]
