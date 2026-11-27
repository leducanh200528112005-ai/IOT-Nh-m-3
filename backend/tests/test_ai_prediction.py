from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from shapely.geometry import Point

from app import flood
from app.ai import predictor
from app.config import Settings
from app.flood import snapshot
from app.routing import zones_from

CUTOFF = datetime(2026, 11, 21, 1, 0, tzinfo=timezone.utc)


def samples(cutoff=CUTOFF):
    return [(cutoff - i * predictor.BIN, 9.0 - i) for i in range(7)]


def test_features_use_completed_bins_real_ages_and_30_minute_history():
    rows = samples()
    rows[0] = (CUTOFF - timedelta(seconds=10), 9)
    rows.append((CUTOFF - timedelta(seconds=70), 11))
    rows.append((CUTOFF + timedelta(seconds=1), 100))
    values = dict(zip(predictor.TIDAL_FEATURES, predictor.build_features(CUTOFF, rows)))
    assert values["depth_lag_0_cm"] == 10
    assert values["source_age_lag_0_seconds"] == 10
    assert values["slope_30min_cm_per_min"] == pytest.approx((10 - 3) / 30)
    assert values["mean_six_bins_cm"] == pytest.approx((10 + 8 + 7 + 6 + 5 + 4) / 6)
    assert values["std_three_bins_cm"] == pytest.approx(1.527525)
    assert predictor.build_features(CUTOFF, rows)[-4:] == pytest.approx(
        (0.8048069333, 0.5935366881, -0.9845184799, 0.1752808113)
    )
    assert predictor.build_features(CUTOFF, rows[0:6] + rows[7:]) is None
    assert predictor.build_features(CUTOFF, rows + [(CUTOFF, None)]) is None


@pytest.mark.parametrize("probability, delta, level", [
    (0.59, 0, "NORMAL"), (0.60, 0, "PRE_ALERT"),
    (0.80, 0, "FLOOD_ALERT"), (0.20, 1, "FLOOD_ALERT"),
])
def test_two_stage_alert_boundaries(monkeypatch, tmp_path, probability, delta, level):
    monkeypatch.setattr(predictor, "load_models", lambda _: lambda features: (probability, delta))
    result = predictor.predict_flood_risk(tmp_path, CUTOFF, samples())
    assert result["alert_level"] == level
    assert result["target_at"] == (CUTOFF + timedelta(minutes=10)).isoformat()


def test_missing_weights_or_sensor_fault_do_not_produce_an_alert(tmp_path):
    assert predictor.predict_flood_risk(tmp_path, CUTOFF, samples()) == {"status": "model_unavailable"}
    stuck = [(timestamp, 11) for timestamp, _ in samples()]
    assert predictor.predict_flood_risk(tmp_path, CUTOFF, stuck) == {"status": "sensor_fault"}


@pytest.mark.parametrize("probability, age, current, expected, kind", [
    (0.80, 0, 9, "predicted_danger", "ai"),
    (0.60, 0, 9, "normal", None),
    (0.80, 0, 35, "danger", "measured"),
    (0.80, 180, 9, "unknown", None),
    (None, 0, 9, "normal", None),
    (None, 0, 35, "danger", "measured"),
])
def test_live_snapshot_passes_only_alerts_and_measured_danger_to_routing(
    monkeypatch, tmp_path, probability, age, current, expected, kind,
):
    station = SimpleNamespace(
        id="station-01", name="Test", latitude=20.98, longitude=105.77,
        warning_threshold_cm=10, danger_threshold_cm=30, exclusion_radius_m=40,
    )
    now = CUTOFF + timedelta(seconds=30)
    monkeypatch.setattr(flood, "datetime", Mock(now=Mock(return_value=now)))
    timestamp = now - timedelta(seconds=age)
    latest = SimpleNamespace(sensor_ok=True, water_depth_cm=current, measured_at=timestamp, received_at=timestamp)
    session = Mock()
    session.scalars.return_value = [station]
    session.scalar.return_value = latest
    session.execute.return_value = samples(predictor.decision_time(now))
    monkeypatch.setattr(predictor, "load_models", lambda _: None if probability is None else lambda features: (probability, 0))

    data = snapshot(session, 120, tmp_path)
    assert data["stations"][0]["hazard_state"] == expected
    zones = zones_from(data)
    if kind:
        assert zones.covers(Point(station.longitude, station.latitude))
        props = data["flood_zones"]["features"][0]["properties"]
        assert props["is_predicted"] == (kind == "ai")
    else:
        assert zones.is_empty


def test_local_artifacts_can_produce_a_forecast():
    directory = Settings.model_fields["ai_model_dir"].default
    if not directory.exists():
        pytest.skip("Local FloodNet weights are not in Git")
    result = predictor.predict_flood_risk(directory, CUTOFF, samples())
    assert result["status"] == "ok"
    assert 0 <= result["flood_probability"] <= 1
