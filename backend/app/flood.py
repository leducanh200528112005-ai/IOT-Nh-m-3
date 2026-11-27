from datetime import datetime, timezone

from pyproj import CRS, Transformer
from shapely.geometry import Point, mapping
from shapely import transform
from sqlalchemy import func, select

from app.ai.predictor import LOOKBACK, decision_time, is_flood_alert, predict_flood_risk
from app.models import Measurement, Station


def classify(depth: float, warning: float, danger: float) -> str:
    if depth >= danger:
        return "danger"
    return "warning" if depth >= warning else "normal"


def circle(station) -> dict:
    local = CRS.from_proj4(
        f"+proj=aeqd +lat_0={station.latitude} +lon_0={station.longitude} +datum=WGS84 +units=m"
    )
    to_geo = Transformer.from_crs(local, "EPSG:4326", always_xy=True)
    return mapping(transform(Point(0, 0).buffer(station.exclusion_radius_m), to_geo.transform, interleaved=False))


def warning_zone(point, source: str, depth_cm: float) -> dict:
    return {"type": "Feature", "geometry": circle(point), "properties": {
        "station_id": point.id, "name": point.name, "source": source,
        "radius_m": point.exclusion_radius_m, "water_depth_cm": depth_cm,
    }}


def measurement_order():
    return func.coalesce(Measurement.measured_at, Measurement.received_at).desc(), Measurement.id.desc()


def latest_measurement(session, station_id):
    # Unsynchronized messages use received_at for ordering, but cannot establish freshness.
    return session.scalar(
        select(Measurement).where(Measurement.station_id == station_id)
        .order_by(*measurement_order()).limit(1)
    )


def measurement_quality(latest, now, stale_seconds: int) -> str:
    if latest is None:
        return "missing"
    if not latest.sensor_ok:
        return "invalid"
    if latest.measured_at is None or (now - latest.measured_at).total_seconds() > stale_seconds:
        return "stale"
    return "fresh"


def station_prediction(session, station_id, now, model_dir) -> dict | None:
    if model_dir is None:
        return None
    cutoff = decision_time(now)
    rows = session.execute(
        select(Measurement.measured_at, Measurement.water_depth_cm)
        .where(Measurement.station_id == station_id,
               Measurement.measured_at > cutoff - LOOKBACK, Measurement.measured_at <= cutoff)
        .order_by(Measurement.measured_at, Measurement.id)
    )
    return predict_flood_risk(model_dir, cutoff, rows)


def snapshot(session, stale_seconds: int, model_dir=None) -> dict:
    now = datetime.now(timezone.utc)
    stations, features, warnings = [], [], []
    for station in session.scalars(select(Station).where(Station.is_active).order_by(Station.id)):
        latest = latest_measurement(session, station.id)
        quality, hazard = measurement_quality(latest, now, stale_seconds), "unknown"
        ai_info = None
        if quality == "fresh":
            hazard = classify(latest.water_depth_cm, station.warning_threshold_cm, station.danger_threshold_cm)
            ai_info = station_prediction(session, station.id, now, model_dir)
            if hazard != "danger" and is_flood_alert(ai_info):
                hazard = "predicted_danger"
        # Keep the last confirmed danger zone if the latest data becomes unusable.
        last_valid = session.scalar(
            select(Measurement).where(Measurement.station_id == station.id, Measurement.sensor_ok.is_(True))
            .order_by(*measurement_order()).limit(1)
        )
        retained = quality != "fresh" and last_valid is not None and last_valid.water_depth_cm >= station.danger_threshold_cm
        if hazard in ("danger", "predicted_danger") or retained:
            is_predicted = (hazard == "predicted_danger")
            features.append({"type": "Feature", "geometry": circle(station), "properties": {
                "station_id": station.id, "radius_m": station.exclusion_radius_m, "retained_due_to_uncertainty": retained, "source": "real",
                "is_predicted": is_predicted,
                "warning_message": ai_info["warning_message"] if is_predicted and ai_info else None,
                "predicted_depth_cm": ai_info["predicted_depth_cm"] if is_predicted else None,
            }})
        elif hazard == "warning":
            warnings.append(warning_zone(station, "real", latest.water_depth_cm))
        stations.append({
            "id": station.id, "name": station.name, "source": "real",
            "latitude": station.latitude, "longitude": station.longitude,
            "water_depth_cm": latest.water_depth_cm if latest else None,
            "measured_at": latest.measured_at if latest else None,
            "received_at": latest.received_at if latest else None,
            "hazard_state": hazard, "data_quality": quality,
            "warning_threshold_cm": station.warning_threshold_cm, "danger_threshold_cm": station.danger_threshold_cm,
            "exclusion_radius_m": station.exclusion_radius_m,
            "ai_prediction": ai_info if latest and quality == "fresh" else None,
        })
    return {"generated_at": now, "stations": stations,
             "flood_zones": {"type": "FeatureCollection", "features": features},
             "warning_zones": {"type": "FeatureCollection", "features": warnings},
            "routing_data_sufficient": bool(stations) and all(s["data_quality"] == "fresh" for s in stations)}
