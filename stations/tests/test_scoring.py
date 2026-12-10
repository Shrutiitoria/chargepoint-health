"""Unit tests for the hygiene scoring rules (no database)."""

import pytest

from stations.services import (
    calculate_error_score,
    calculate_hygiene_score,
    calculate_latency_score,
    is_poor_hygiene,
)


@pytest.mark.parametrize(
    "latency_ms, expected",
    [
        (0, 100),
        (100, 100),
        (100.1, 80),
        (200, 80),
        (201, 50),
        (500, 50),
        (501, 20),
        (1000, 20),
        (1001, 0),
    ],
)
def test_latency_score_boundaries(latency_ms, expected):
    assert calculate_latency_score(latency_ms) == expected


@pytest.mark.parametrize(
    "error_count, expected",
    [
        (0, 100),
        (1, 80),
        (2, 80),
        (3, 50),
        (5, 50),
        (6, 20),
        (10, 20),
        (11, 0),
    ],
)
def test_error_score_boundaries(error_count, expected):
    assert calculate_error_score(error_count) == expected


def test_perfect_station_scores_100():
    assert calculate_hygiene_score("online", 50, 0) == 100.0


def test_offline_station_loses_connectivity_weight():
    # 0 * 0.4 + 100 * 0.3 + 100 * 0.3
    assert calculate_hygiene_score("offline", 50, 0) == 60.0


def test_worst_case_station_scores_0():
    assert calculate_hygiene_score("offline", 5000, 50) == 0.0


def test_mixed_station_score():
    # 100 * 0.4 + 50 * 0.3 + 50 * 0.3
    assert calculate_hygiene_score("online", 300, 4) == 70.0


@pytest.mark.parametrize(
    "score, threshold, expected",
    [
        (59.99, 60, True),
        (60, 60, False),
        (100, 60, False),
        (70, 80, True),
        (None, 60, False),
    ],
)
def test_is_poor_hygiene(score, threshold, expected):
    assert is_poor_hygiene(score, threshold) is expected


def test_offline_station_is_always_poor_hygiene():
    # Offline with perfect latency/errors scores exactly 60, which is not
    # below the threshold, but must still be flagged.
    score = calculate_hygiene_score("offline", 50, 0)

    assert score == 60.0
    assert is_poor_hygiene(score, 60, connectivity_status="offline") is True
    assert is_poor_hygiene(100, 0, connectivity_status="offline") is True


def test_online_station_uses_score_only():
    assert is_poor_hygiene(60, 60, connectivity_status="online") is False
    assert is_poor_hygiene(59, 60, connectivity_status="online") is True


def test_is_poor_hygiene_uses_settings_threshold(settings):
    settings.HYGIENE_SCORE_THRESHOLD = 90
    assert is_poor_hygiene(85) is True
