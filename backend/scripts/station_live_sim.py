"""Simulate a live IoT flood station: ensure station exists, optionally seed 35m history, and publish continuous MQTT telemetry."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import logging
import math
from pathlib import Path
import random
import signal
import sys
import time
from uuid import uuid4

import paho.mqtt.client as mqtt
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings
from app.models import Measurement, Station
from app.telemetry import save_telemetry

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("station_live_sim")


def load_device_password() -> str:
    """Read MQTT_DEVICE_PASSWORD from infra/.env."""
    candidates = [
        BACKEND_DIR.parent / "infra" / ".env",
        BACKEND_DIR.parents[1] / "infra" / ".env",
    ]
    for env_path in candidates:
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("MQTT_DEVICE_PASSWORD="):
                    return line.split("=", 1)[1].strip()
    raise FileNotFoundError("Could not find MQTT_DEVICE_PASSWORD in infra/.env")


def ensure_station_and_history(
    settings: Settings,
    device_id: str,
    name: str,
    lat: float,
    lon: float,
    warning_cm: float,
    danger_cm: float,
    radius_m: float,
    seed_history: bool,
) -> None:
    """Create/activate the station in PostgreSQL and optionally seed 35 minutes of rising history."""
    engine = create_engine(settings.database_url)
    with engine.begin() as conn:
        stmt = (
            insert(Station)
            .values(
                id=device_id,
                name=name,
                latitude=lat,
                longitude=lon,
                warning_threshold_cm=warning_cm,
                danger_threshold_cm=danger_cm,
                exclusion_radius_m=radius_m,
                is_active=True,
            )
            .on_conflict_do_update(
                index_elements=["id"],
                set_={"is_active": True},
            )
        )
        conn.execute(stmt)

        if seed_history:
            now = datetime.now(timezone.utc)
            hist_boot = f"HIST-{uuid4().hex[:8].upper()}"
            tail_depths = [5.0, 5.8, 6.6, 7.4, 9.0, 9.8, 10.6, 11.4, 12.2, 13.0]
            depths = [round(1.0 + i * 0.14, 2) for i in range(26)] + tail_depths
            rows = []
            for i, depth in enumerate(depths):
                ts = now - timedelta(minutes=35 - i)
                rows.append({
                    "station_id": device_id,
                    "boot_id": hist_boot,
                    "seq": i + 1,
                    "measured_at": ts,
                    "received_at": ts,
                    "water_depth_cm": depth,
                    "sensor_ok": True,
                })
            conn.execute(insert(Measurement).values(rows))
            logger.info("Seeded %d historical measurements (35m) for %s", len(rows), device_id)

    engine.dispose()


def simulate_depth(step: int, base_depth: float) -> float:
    """Generate realistic water depth (cm) with slow tide/flood wave + sensor jitter."""
    wave = 4.5 * math.sin(step * 0.08)
    jitter = random.uniform(-0.15, 0.15)
    return round(max(0.0, base_depth + wave + jitter), 2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Continuous real-station MQTT telemetry simulator")
    parser.add_argument("--device-id", default="station-02")
    parser.add_argument("--name", default="Trạm 2 (Triều Khúc - Thanh Xuân)")
    parser.add_argument("--lat", type=float, default=20.9802)
    parser.add_argument("--lon", type=float, default=105.8019)
    parser.add_argument("--warning-cm", type=float, default=10.0)
    parser.add_argument("--danger-cm", type=float, default=20.0)
    parser.add_argument("--radius-m", type=float, default=40.0)
    parser.add_argument("--base-depth", type=float, default=13.0)
    parser.add_argument("--interval", type=float, default=5.0, help="Publish interval in seconds")
    parser.add_argument("--seed-history", action="store_true", help="Seed 35 minutes of history on startup")
    parser.add_argument("--transport", choices=("db", "mqtt", "both"), default="db", help="How to ingest telemetry")
    args = parser.parse_args()

    settings = Settings()

    ensure_station_and_history(
        settings=settings,
        device_id=args.device_id,
        name=args.name,
        lat=args.lat,
        lon=args.lon,
        warning_cm=args.warning_cm,
        danger_cm=args.danger_cm,
        radius_m=args.radius_m,
        seed_history=args.seed_history,
    )

    boot_id = f"ESP32-{uuid4().hex[:8].upper()}"
    topic = f"flood/{args.device_id}/telemetry"
    running = True

    def handle_signal(signum, frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    engine = create_engine(settings.database_url) if args.transport in ("db", "both") else None
    sessions = sessionmaker(engine) if engine is not None else None

    client = None
    if args.transport in ("mqtt", "both"):
        device_password = load_device_password()
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sim-{args.device_id}-{boot_id}")
        client.username_pw_set("station", device_password)
        client.reconnect_delay_set(min_delay=1, max_delay=15)
        client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=30)
        client.loop_start()

    seq = 1
    logger.info(
        "Started live telemetry for %s (boot_id=%s, interval=%.1fs, transport=%s)",
        args.device_id, boot_id, args.interval, args.transport,
    )
    try:
        while running:
            depth = simulate_depth(seq - 1, args.base_depth)
            payload = {
                "device_id": args.device_id,
                "boot_id": boot_id,
                "seq": seq,
                "measured_at": datetime.now(timezone.utc).isoformat(),
                "water_depth_cm": depth,
                "sensor_ok": True,
            }
            encoded = json.dumps(payload).encode("utf-8")
            if sessions is not None:
                with sessions() as session:
                    save_telemetry(session, topic, encoded)
            if client is not None:
                info = client.publish(topic, encoded, qos=1)
                info.wait_for_publish(timeout=5.0)
            logger.info("[%s] seq=%d depth=%.2f cm", args.device_id, seq, depth)
            seq += 1
            time.sleep(args.interval)
    finally:
        if client is not None:
            client.loop_stop()
            client.disconnect()
        if engine is not None:
            engine.dispose()
        logger.info("Stopped live telemetry for %s", args.device_id)


if __name__ == "__main__":
    main()
