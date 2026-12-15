"""Persistence layer for CropSense supporting PostgreSQL (Vercel/external) and SQLite (local)."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

DEFAULT_DATABASE_PATH = Path(__file__).resolve().parents[1] / "cropsense.sqlite3"
VERCEL_EPHEMERAL_DB_PATH = Path("/tmp/cropsense.sqlite3")
_LIBPQ_QUERY_PARAMS = {
    "sslmode",
    "sslrootcert",
    "sslcert",
    "sslkey",
    "connect_timeout",
    "application_name",
    "options",
    "target_session_attrs",
    "gssencmode",
    "channel_binding",
    "keepalives",
    "keepalives_idle",
    "keepalives_interval",
    "keepalives_count",
}

_initialized_targets: set[str] = set()


def _postgres_url() -> str | None:
    url = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
    if not url:
        return None
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    parsed = urlparse(url)
    if parsed.query:
        filtered_params = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=True)
            if k in _LIBPQ_QUERY_PARAMS
        ]
        url = urlunparse(parsed._replace(query=urlencode(filtered_params)))
    return url


def _database_path() -> Path:
    configured = os.environ.get("CROPSENSE_DB_PATH")
    if configured:
        return Path(configured)
    if os.environ.get("VERCEL"):
        return VERCEL_EPHEMERAL_DB_PATH
    return DEFAULT_DATABASE_PATH


def database_mode() -> str:
    """Return the active persistence mode for diagnostics and health checks."""
    if _postgres_url():
        return "postgres"
    if os.environ.get("VERCEL") and not os.environ.get("CROPSENSE_DB_PATH"):
        return "ephemeral-sqlite"
    return "sqlite"


def check_database_connection() -> tuple[bool, str | None]:
    """Verify database connectivity without exposing credentials."""
    try:
        initialize_database()
        with _connection() as connection:
            connection.execute("SELECT 1")
        return True, None
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _target_key() -> str:
    pg_url = _postgres_url()
    if pg_url:
        return f"postgres:{pg_url}"
    return f"sqlite:{_database_path()}"


def _is_postgres() -> bool:
    return _postgres_url() is not None


def _sql(query: str) -> str:
    """Convert SQLite `?` placeholders to PostgreSQL `%s` when using Postgres."""
    return query.replace("?", "%s") if _is_postgres() else query


@contextmanager
def _connection() -> Iterator[Any]:
    pg_url = _postgres_url()
    if pg_url:
        import psycopg
        from psycopg.rows import dict_row

        connection = psycopg.connect(
            pg_url,
            row_factory=dict_row,
            prepare_threshold=None,
            connect_timeout=10,
        )
        try:
            with connection:
                yield connection
        finally:
            connection.close()
        return

    path = _database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database() -> None:
    target = _target_key()
    if target in _initialized_targets:
        return

    is_pg = _is_postgres()
    id_column = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    float_type = "DOUBLE PRECISION" if is_pg else "REAL"

    statements = [
        """
        CREATE TABLE IF NOT EXISTS farmer (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            village TEXT NOT NULL,
            district TEXT NOT NULL,
            state TEXT NOT NULL,
            preferred_language TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS farm (
            id TEXT PRIMARY KEY,
            farmer_id TEXT NOT NULL REFERENCES farmer(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            latitude {float_type} NOT NULL,
            longitude {float_type} NOT NULL,
            elevation_m {float_type} NOT NULL DEFAULT 0,
            village TEXT NOT NULL,
            district TEXT NOT NULL,
            state TEXT NOT NULL,
            area {float_type} NOT NULL,
            area_unit TEXT NOT NULL,
            crop TEXT NOT NULL,
            crop_stage TEXT NOT NULL,
            soil_type TEXT NOT NULL,
            irrigation_type TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS soil_sensor_reading (
            id {id_column},
            device_id TEXT NOT NULL,
            raw_adc INTEGER,
            voltage {float_type},
            moisture_percent {float_type},
            received_at TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS sensor_calibration (
            id TEXT PRIMARY KEY,
            device_id TEXT NOT NULL,
            dry_voltage {float_type} NOT NULL,
            wet_voltage {float_type} NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
    ]

    with _connection() as connection:
        for statement in statements:
            connection.execute(statement)

    _initialized_targets.add(target)


def _row_to_reading(row: Any) -> dict:
    return {
        "id": row["id"],
        "deviceId": row["device_id"],
        "rawAdc": row["raw_adc"],
        "voltage": row["voltage"],
        "moisturePercent": row["moisture_percent"],
        "receivedAt": row["received_at"],
    }


def save_soil_sensor_reading(reading: dict) -> dict:
    """Persist the latest device reading; recommendations use calibrated moisture only."""
    initialize_database()
    is_pg = _is_postgres()
    with _connection() as connection:
        if is_pg:
            row = connection.execute(
                """INSERT INTO soil_sensor_reading
                   (device_id, raw_adc, voltage, moisture_percent, received_at)
                   VALUES (%s, %s, %s, %s, %s)
                   RETURNING id""",
                (
                    reading["deviceId"],
                    reading.get("rawAdc"),
                    reading.get("voltage"),
                    reading.get("moisturePercent"),
                    reading["receivedAt"],
                ),
            ).fetchone()
            reading_id = row["id"]
        else:
            cursor = connection.execute(
                """INSERT INTO soil_sensor_reading
                   (device_id, raw_adc, voltage, moisture_percent, received_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    reading["deviceId"],
                    reading.get("rawAdc"),
                    reading.get("voltage"),
                    reading.get("moisturePercent"),
                    reading["receivedAt"],
                ),
            )
            reading_id = cursor.lastrowid
        connection.execute(
            """DELETE FROM soil_sensor_reading WHERE id NOT IN
               (SELECT id FROM soil_sensor_reading ORDER BY id DESC LIMIT 500)"""
        )
    return {"id": reading_id, **reading}


def get_latest_soil_sensor_reading() -> dict | None:
    initialize_database()
    with _connection() as connection:
        row = connection.execute(
            "SELECT * FROM soil_sensor_reading ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if row is None:
        return None
    return _row_to_reading(row)


def get_soil_sensor_readings(limit: int = 24) -> list[dict]:
    """Return recent soil sensor readings ordered newest-first."""
    initialize_database()
    safe_limit = max(1, min(int(limit), 500))
    with _connection() as connection:
        rows = connection.execute(
            _sql("SELECT * FROM soil_sensor_reading ORDER BY id DESC LIMIT ?"),
            (safe_limit,),
        ).fetchall()
    return [_row_to_reading(row) for row in rows]


def get_sensor_calibration() -> dict | None:
    """Return stored sensor voltage calibration, if configured."""
    initialize_database()
    with _connection() as connection:
        row = connection.execute(
            "SELECT * FROM sensor_calibration WHERE id = 'default'"
        ).fetchone()
    if row is None:
        return None
    return {
        "deviceId": row["device_id"],
        "dryVoltage": row["dry_voltage"],
        "wetVoltage": row["wet_voltage"],
        "updatedAt": row["updated_at"],
    }


def save_sensor_calibration(
    dry_voltage: float,
    wet_voltage: float,
    updated_at: str,
    device_id: str = "soil-sensor-1",
) -> dict:
    """Persist sensor dry/wet voltage calibration."""
    initialize_database()
    with _connection() as connection:
        connection.execute(
            _sql(
                """INSERT INTO sensor_calibration (id, device_id, dry_voltage, wet_voltage, updated_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                     device_id=excluded.device_id,
                     dry_voltage=excluded.dry_voltage,
                     wet_voltage=excluded.wet_voltage,
                     updated_at=excluded.updated_at"""
            ),
            ("default", device_id, dry_voltage, wet_voltage, updated_at),
        )
    saved = get_sensor_calibration()
    assert saved is not None
    return saved


def get_profile() -> dict | None:
    initialize_database()
    with _connection() as connection:
        farmer = connection.execute("SELECT * FROM farmer LIMIT 1").fetchone()
        farm = connection.execute("SELECT * FROM farm LIMIT 1").fetchone()
    if farmer is None or farm is None:
        return None
    return {
        "farmer": {
            "id": farmer["id"],
            "name": farmer["name"],
            "phone": farmer["phone"],
            "village": farmer["village"],
            "district": farmer["district"],
            "state": farmer["state"],
            "preferredLanguage": farmer["preferred_language"],
        },
        "farm": {
            "id": farm["id"],
            "farmerId": farm["farmer_id"],
            "name": farm["name"],
            "location": {
                "lat": farm["latitude"],
                "lng": farm["longitude"],
                "elevationM": farm["elevation_m"],
                "village": farm["village"],
                "district": farm["district"],
                "state": farm["state"],
            },
            "area": farm["area"],
            "areaUnit": farm["area_unit"],
            "crop": farm["crop"],
            "cropStage": farm["crop_stage"],
            "soilType": farm["soil_type"],
            "irrigationType": farm["irrigation_type"],
        },
    }


def save_profile(farmer: dict, farm: dict) -> dict:
    initialize_database()
    farmer_id = "farmer_01"
    farm_id = "farm_01"
    location = farm["location"]
    with _connection() as connection:
        connection.execute(
            _sql(
                """INSERT INTO farmer (id, name, phone, village, district, state, preferred_language)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET name=excluded.name, phone=excluded.phone,
                     village=excluded.village, district=excluded.district, state=excluded.state,
                     preferred_language=excluded.preferred_language"""
            ),
            (
                farmer_id,
                farmer["name"],
                farmer["phone"],
                farmer["village"],
                farmer["district"],
                farmer["state"],
                farmer["preferredLanguage"],
            ),
        )
        connection.execute(
            _sql(
                """INSERT INTO farm (id, farmer_id, name, latitude, longitude, elevation_m,
                     village, district, state, area, area_unit, crop, crop_stage, soil_type, irrigation_type)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET name=excluded.name, latitude=excluded.latitude,
                     longitude=excluded.longitude, elevation_m=excluded.elevation_m,
                     village=excluded.village, district=excluded.district, state=excluded.state,
                     area=excluded.area, area_unit=excluded.area_unit, crop=excluded.crop,
                     crop_stage=excluded.crop_stage, soil_type=excluded.soil_type,
                     irrigation_type=excluded.irrigation_type"""
            ),
            (
                farm_id,
                farmer_id,
                farm["name"],
                location["lat"],
                location["lng"],
                location.get("elevationM", 0),
                location["village"],
                location["district"],
                location["state"],
                farm["area"],
                farm["areaUnit"],
                farm["crop"],
                farm["cropStage"],
                farm["soilType"],
                farm["irrigationType"],
            ),
        )
    saved = get_profile()
    assert saved is not None
    return saved
