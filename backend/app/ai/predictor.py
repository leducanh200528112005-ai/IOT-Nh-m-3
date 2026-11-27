"""Past-only Two-Stage XGBoost inference on completed five-minute bins."""
import logging
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from math import cos, isfinite, pi, sin
from pathlib import Path
from statistics import mean, median, stdev
from typing import Iterable

import numpy as np

logger = logging.getLogger(__name__)
BIN = timedelta(minutes=5)
LOOKBACK = 7 * BIN
HORIZON = 2 * BIN
FLOOD_THRESHOLD_CM = 10.0
FEATURES = (
    "depth_lag_0_cm", "depth_lag_5_cm", "depth_lag_10_cm",
    "source_age_lag_0_seconds", "source_age_lag_5_seconds", "source_age_lag_10_seconds",
    "slope_5min_cm_per_min", "slope_10min_cm_per_min",
    "mean_three_bins_cm", "min_three_bins_cm", "max_three_bins_cm", "std_three_bins_cm",
    "accel_cm_per_min2", "range_three_bins_cm", "slope_30min_cm_per_min",
    "mean_six_bins_cm", "std_six_bins_cm",
)
TIDAL_FEATURES = FEATURES + ("tide_m2_sin", "tide_m2_cos", "tide_24h_sin", "tide_24h_cos")


def decision_time(now: datetime) -> datetime:
    now = now.astimezone(timezone.utc)
    return now.replace(minute=(now.minute // 5) * 5, second=0, microsecond=0)


def build_features(cutoff: datetime, observations: Iterable[tuple[datetime, float | None]]) -> tuple | None:
    # Keep the first row for a duplicate timestamp, as in training. Bins are (start, end].
    bins: list[dict[datetime, float | None]] = [{} for _ in range(7)]
    for timestamp, depth in observations:
        elapsed = cutoff - timestamp
        if timedelta(0) <= elapsed < LOOKBACK:
            bins[elapsed // BIN].setdefault(timestamp, depth if depth is not None and isfinite(depth) and depth >= 0 else None)

    def summarize(bucket):
        if not bucket:
            return None, None
        latest = max(bucket)
        if bucket[latest] is None:
            return None, None
        return median(d for d in bucket.values() if d is not None), latest

    summaries = [summarize(bucket) for bucket in bins]
    depths = [depth for depth, _ in summaries]
    d0, d5, d10 = depths[:3]
    d30 = depths[6]
    six = [d for d in depths[:6] if d is not None]
    if d0 is None or d5 is None or d10 is None or d30 is None or len(six) < 4:
        return None
    ages = [(cutoff - i * BIN - summaries[i][1]).total_seconds() for i in range(3)]
    three = [d0, d5, d10]
    slope5 = (d0 - d5) / 5
    values = (
        d0, d5, d10, *ages, slope5, (d0 - d10) / 10,
        mean(three), min(three), max(three), stdev(three),
        (slope5 - (d5 - d10) / 5) / 5, max(three) - min(three),
        (d0 - d30) / 30, mean(six), stdev(six),
    )
    # Frozen classifier was fit with pandas microsecond indexes divided by 1e9,
    # as confirmed by its tree split values. Changing to physical hours needs a refit.
    training_hours = cutoff.timestamp() / 1000 / 3600
    m2, daily = (2 * pi * training_hours / period for period in (12.4206, 24))
    return values + (sin(m2), cos(m2), sin(daily), cos(daily))


@lru_cache(maxsize=4)
def load_models(directory: Path):
    try:
        from xgboost import Booster, DMatrix
        from xgboost.core import XGBoostError
    except (ImportError, OSError):
        logger.exception("Two-Stage XGBoost runtime could not be imported")
        return None
    try:
        classifier = Booster(params={"nthread": 1}, model_file=directory / "flood_classifier_tidal.ubj")
        regressor = Booster(params={"nthread": 1}, model_file=directory / "depth_regressor_l1.ubj")
        if classifier.feature_names != list(TIDAL_FEATURES) or regressor.feature_names != list(FEATURES):
            raise ValueError("Feature names in Two-Stage artifacts do not match runtime")
    except (OSError, ValueError, XGBoostError):
        logger.exception("Could not load Two-Stage weights from %s", directory)
        return None

    def infer(features):
        def matrix(values, names):
            return DMatrix(np.asarray([values], dtype=np.float32), feature_names=list(names), nthread=1)

        try:
            probability = float(classifier.predict(matrix(features, TIDAL_FEATURES))[0])
            delta = float(regressor.predict(matrix(features[:len(FEATURES)], FEATURES))[0])
        except XGBoostError:
            logger.exception("Two-Stage inference failed")
            return None
        return probability, delta

    return infer


def predict_flood_risk(directory: Path | None, cutoff: datetime, observations) -> dict:
    features = build_features(cutoff, observations)
    if features is None:
        return {"status": "insufficient_history"}
    d0, d5, d10 = features[:3]
    if d0 > 200 or abs(d0 - d5) > 20 or (d0 >= FLOOD_THRESHOLD_CM and d0 == d5 == d10):
        return {"status": "sensor_fault"}
    infer = load_models(directory) if directory else None
    result = infer(features) if infer else None
    if result is None or not all(isfinite(value) for value in result):
        return {"status": "model_unavailable"}
    probability, delta = result
    depth = max(0, round(d0 + delta, 2))
    if probability >= 0.80 or depth >= FLOOD_THRESHOLD_CM:
        alert = "FLOOD_ALERT"
    elif probability >= 0.60:
        alert = "PRE_ALERT"
    else:
        alert = "NORMAL"
    return {
        "status": "ok",
        "decision_at": cutoff.isoformat(),
        "target_at": (cutoff + HORIZON).isoformat(),
        "predicted_depth_cm": depth,
        "flood_probability": probability,
        "flood_threshold_cm": FLOOD_THRESHOLD_CM,
        "alert_level": alert,
        "warning_message": (
            f"AI dự báo nguy cơ ngập sau 10 phút ({depth:g} cm, xác suất đạt "
            f"{FLOOD_THRESHOLD_CM:g} cm: {probability:.0%}). Khu vực được đưa vào vùng né."
            if alert == "FLOOD_ALERT" else None
        ),
    }


def demo_prediction(directory: Path | None, point, now: datetime) -> dict | None:
    rate = point.rise_rate_cm_min or 0.0
    if rate <= 0:
        return None
    cutoff = decision_time(now)
    samples = [(cutoff - index * BIN, max(0.0, point.water_depth_cm - rate * 5 * index)) for index in range(7)]
    return predict_flood_risk(directory, cutoff, samples)


def is_flood_alert(prediction: dict | None) -> bool:
    return bool(prediction and prediction.get("alert_level") == "FLOOD_ALERT")
