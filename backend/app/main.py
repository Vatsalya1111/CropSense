"""HTTP API for CropSense farm conditions and derived recommendations."""

from __future__ import annotations

import asyncio
import hmac
import os
from datetime import datetime, timedelta, timezone
from typing import Literal
from pydantic import BaseModel, Field, model_validator

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .data import FALLBACK_SOIL_MOISTURE
from .database import (
    check_database_connection,
    database_mode,
    get_latest_soil_sensor_reading,
    get_profile,
    get_sensor_calibration,
    get_soil_sensor_readings,
    save_profile,
    save_sensor_calibration,
    save_soil_sensor_reading,
)
from .predictions import build_advisories, build_alerts, predict
from .weather import get_weather

try:
    # Uvicorn loads this module as top-level ``app`` with ``--app-dir backend``.
    from ml.serve import refine_weather
except ImportError:
    # Tests and package imports may load it as ``backend.app.main`` instead.
    from ..ml.serve import refine_weather


def _allowed_origins() -> list[str]:
    origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
    for env_var in ("VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
        host = os.environ.get(env_var, "").strip()
        if host:
            origin = host if host.startswith("http") else f"https://{host}"
            if origin not in origins:
                origins.append(origin)
    extra = os.environ.get("CROPSENSE_CORS_ORIGINS", "")
    for item in extra.split(","):
        origin = item.strip().rstrip("/")
        if origin and origin not in origins:
            origins.append(origin)
    return origins


app = FastAPI(title="CropSense API", version="0.1.0")


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={"detail": f"{type(exc).__name__}: {exc}"},
    )
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins(),
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["*"],
)

_weather_cache: dict | None = None
_weather_cache_until: datetime | None = None
_weather_cache_key: tuple[float, float, float] | None = None
_weather_lock = asyncio.Lock()
# Stop treating the sensor as live shortly after its regular updates stop.
SOIL_SENSOR_MAX_AGE = timedelta(minutes=2)


def _sensor_max_age() -> timedelta:
    raw = os.environ.get("CROPSENSE_SENSOR_MAX_AGE_SECONDS")
    if raw:
        try:
            seconds = max(10, int(raw))
            return timedelta(seconds=seconds)
        except ValueError:
            pass
    return SOIL_SENSOR_MAX_AGE


class FarmerInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    phone: str = Field(pattern=r"^\+91 ?[6-9]\d{4} ?\d{5}$")
    village: str = Field(min_length=1, max_length=100)
    district: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)
    preferredLanguage: Literal["en", "hi"] = "en"


class FarmLocationInput(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    elevationM: float = Field(default=0, ge=-500, le=9000)
    village: str = Field(min_length=1, max_length=100)
    district: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)


class FarmInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    location: FarmLocationInput
    area: float = Field(gt=0, le=100000)
    areaUnit: Literal["acres", "hectares"]
    crop: str = Field(min_length=1, max_length=100)
    cropStage: str = Field(min_length=1, max_length=100)
    soilType: str = Field(min_length=1, max_length=100)
    irrigationType: str = Field(min_length=1, max_length=100)


class ProfileInput(BaseModel):
    farmer: FarmerInput
    farm: FarmInput


class SoilSensorInput(BaseModel):
    deviceId: str = Field(default="soil-sensor-1", min_length=1, max_length=100)
    rawAdc: int | None = Field(default=None, ge=0, le=65535)
    voltage: float | None = Field(default=None, ge=0, le=10)
    moisturePercent: float | None = Field(default=None, ge=0, le=100)

    @model_validator(mode="after")
    def has_reading(self) -> SoilSensorInput:
        if self.rawAdc is None and self.voltage is None and self.moisturePercent is None:
            raise ValueError("Provide rawAdc, voltage, or moisturePercent.")
        return self


class SensorCalibrationInput(BaseModel):
    deviceId: str = Field(default="soil-sensor-1", min_length=1, max_length=100)
    dryVoltage: float = Field(ge=0, le=10)
    wetVoltage: float = Field(ge=0, le=10)

    @model_validator(mode="after")
    def distinct_voltages(self) -> SensorCalibrationInput:
        if self.dryVoltage == self.wetVoltage:
            raise ValueError("dryVoltage and wetVoltage must be different.")
        return self


def required_profile() -> dict:
    profile = get_profile()
    if profile is None:
        raise HTTPException(status_code=409, detail="Add your farmer and farm details first.")
    return profile


async def current_weather(farm: dict) -> dict:
    global _weather_cache, _weather_cache_until, _weather_cache_key
    location = farm["location"]
    key = (location["lat"], location["lng"], location.get("elevationM", 0))
    now = datetime.now(timezone.utc)
    if _weather_cache is not None and _weather_cache_key == key and _weather_cache_until and now < _weather_cache_until:
        return _weather_cache
    async with _weather_lock:
        now = datetime.now(timezone.utc)
        if _weather_cache is None or _weather_cache_key != key or _weather_cache_until is None or now >= _weather_cache_until:
            raw_weather = await asyncio.to_thread(get_weather, farm)
            _weather_cache = refine_weather(raw_weather, farm)
            _weather_cache_key = key
            _weather_cache_until = now + timedelta(minutes=10)
    return _weather_cache


async def current_report(language: str = "en") -> dict:
    profile = required_profile()
    farm = profile["farm"]
    weather = await current_weather(farm)
    sensor_reading = current_soil_sensor_reading()
    soil_moisture = (
        sensor_reading["moisturePercent"]
        if sensor_reading and sensor_reading["moisturePercent"] is not None
        else FALLBACK_SOIL_MOISTURE
    )
    if sensor_reading and sensor_reading["moisturePercent"] is not None:
        soil_source = "sensor"
    elif sensor_reading:
        soil_source = "sensor uncalibrated"
    else:
        soil_source = "estimated fallback"
    prediction = predict(weather, soil_moisture, soil_source, farm, language)
    prediction["irrigation"]["sensorConnected"] = sensor_reading is not None
    prediction["irrigation"]["sensorReading"] = (
        {
            "deviceId": sensor_reading["deviceId"],
            "rawAdc": sensor_reading["rawAdc"],
            "voltage": sensor_reading["voltage"],
            "moisturePercent": sensor_reading["moisturePercent"],
            "receivedAt": sensor_reading["receivedAt"],
        }
        if sensor_reading
        else None
    )
    return {
        "weather": weather,
        **prediction,
        "alerts": build_alerts(weather, prediction, language),
        "advisories": build_advisories(weather, prediction, language),
    }


def active_calibration() -> dict | None:
    """Return active dry/wet voltage calibration from env vars or database."""
    dry_voltage = os.environ.get("CROPSENSE_SENSOR_DRY_VOLTAGE")
    wet_voltage = os.environ.get("CROPSENSE_SENSOR_WET_VOLTAGE")
    if dry_voltage is not None and wet_voltage is not None:
        try:
            dry = float(dry_voltage)
            wet = float(wet_voltage)
            if dry != wet:
                return {
                    "deviceId": "env",
                    "dryVoltage": dry,
                    "wetVoltage": wet,
                    "source": "environment",
                    "updatedAt": None,
                }
        except ValueError:
            pass
    stored = get_sensor_calibration()
    if stored and stored["dryVoltage"] != stored["wetVoltage"]:
        return {**stored, "source": "database"}
    return None


def calibrated_moisture(voltage: float | None) -> float | None:
    """Convert voltage to a linear 0–100% estimate only when field calibration exists."""
    if voltage is None:
        return None
    calibration = active_calibration()
    if calibration is None:
        return None
    dry = calibration["dryVoltage"]
    wet = calibration["wetVoltage"]
    return round(max(0.0, min(100.0, (dry - voltage) / (dry - wet) * 100)), 1)


def current_soil_sensor_reading() -> dict | None:
    """Return the latest reading from persistence if it arrived within the freshness window."""
    reading = get_latest_soil_sensor_reading()
    if reading is None:
        return None
    try:
        received_at = datetime.fromisoformat(reading["receivedAt"])
    except (TypeError, ValueError):
        return None
    if received_at.tzinfo is None:
        received_at = received_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - received_at > _sensor_max_age():
        return None
    return reading


def _verify_sensor_api_key(
    x_sensor_key: str | None,
    authorization: str | None,
    api_key: str | None,
) -> None:
    expected = os.environ.get("CROPSENSE_SENSOR_API_KEY", "").strip()
    if not expected:
        return
    provided = x_sensor_key or api_key
    if not provided and authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing sensor API key.")


def localized_weather(weather: dict, language: str) -> dict:
    if language != "hi":
        return weather
    from copy import deepcopy

    result = deepcopy(weather)
    conditions = {
        "Clear sky": "साफ़ आसमान",
        "Partly cloudy": "आंशिक बादल",
        "Overcast": "बादल छाए हुए",
        "Fog": "कोहरा",
        "Drizzle": "बूँदाबाँदी",
        "Rain showers": "बारिश की बौछारें",
        "Snow": "बर्फ़बारी",
        "Thunderstorm": "आँधी और गरज",
        "Variable conditions": "बदलता मौसम",
    }
    result["current"]["weatherCondition"] = conditions.get(result["current"]["weatherCondition"], result["current"]["weatherCondition"])
    for day in result["forecast"]:
        day["weatherCondition"] = conditions.get(day["weatherCondition"], day["weatherCondition"])
        day["dayName"] = {"Today": "आज", "Tomorrow": "कल"}.get(day["dayName"], day["dayName"])
    return result


@app.get("/api/health")
def health() -> dict:
    db_ok, db_error = check_database_connection()
    payload: dict = {
        "status": "ok" if db_ok else "degraded",
        "service": "cropsense-api",
        "database": database_mode(),
        "databaseOk": db_ok,
    }
    if db_error:
        payload["databaseError"] = db_error
    return payload


@app.post("/api/sensors/soil-moisture", status_code=201)
def ingest_soil_sensor(
    payload: SoilSensorInput,
    x_sensor_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    api_key: str | None = Query(default=None, alias="apiKey"),
) -> dict:
    _verify_sensor_api_key(x_sensor_key, authorization, api_key)
    moisture = payload.moisturePercent
    if moisture is None:
        moisture = calibrated_moisture(payload.voltage)
    reading = save_soil_sensor_reading(
        {
            **payload.model_dump(by_alias=True),
            "moisturePercent": moisture,
            "receivedAt": datetime.now(timezone.utc).isoformat(),
        }
    )
    return {"accepted": True, "reading": reading}


@app.get("/api/sensors/soil-moisture")
def soil_sensor_status() -> dict:
    reading = current_soil_sensor_reading()
    calibration = active_calibration()
    return {
        "connected": reading is not None,
        "calibrated": bool(reading and reading["moisturePercent"] is not None),
        "calibrationConfigured": calibration is not None,
        "requiresApiKey": bool(os.environ.get("CROPSENSE_SENSOR_API_KEY", "").strip()),
        "reading": reading,
        "maxAgeMinutes": round(_sensor_max_age().total_seconds() / 60, 1),
    }


@app.get("/api/sensors/soil-moisture/history")
def soil_sensor_history(limit: int = Query(default=24, ge=1, le=200)) -> dict:
    return {"readings": get_soil_sensor_readings(limit)}


@app.get("/api/sensors/calibration")
def sensor_calibration_status() -> dict:
    calibration = active_calibration()
    return {
        "configured": calibration is not None,
        "calibration": calibration,
    }


@app.put("/api/sensors/calibration")
def update_sensor_calibration(payload: SensorCalibrationInput) -> dict:
    saved = save_sensor_calibration(
        dry_voltage=payload.dryVoltage,
        wet_voltage=payload.wetVoltage,
        updated_at=datetime.now(timezone.utc).isoformat(),
        device_id=payload.deviceId,
    )
    return {
        "configured": True,
        "calibration": {**saved, "source": "database"},
    }


@app.get("/api/farmer")
def farmer() -> dict:
    return required_profile()["farmer"]


@app.get("/api/farm")
def farm() -> dict:
    return required_profile()["farm"]


@app.get("/api/profile")
def profile() -> dict:
    saved_profile = get_profile()
    if saved_profile is None:
        return {"configured": False, "farmer": None, "farm": None}
    return {"configured": True, **saved_profile}


@app.put("/api/profile")
def update_profile(payload: ProfileInput) -> dict:
    saved_profile = save_profile(
        payload.farmer.model_dump(),
        payload.farm.model_dump(by_alias=True),
    )
    return {"configured": True, **saved_profile}


@app.get("/api/weather")
async def weather(language: str = "en") -> dict:
    farm_data = required_profile()["farm"]
    return localized_weather(await current_weather(farm_data), language)


@app.get("/api/irrigation")
async def irrigation(language: str = "en") -> dict:
    return (await current_report(language))["irrigation"]


@app.get("/api/crop-health")
async def crop_health(language: str = "en") -> dict:
    return (await current_report(language))["cropHealth"]


@app.get("/api/alerts")
async def alerts(language: str = "en") -> list[dict]:
    return (await current_report(language))["alerts"]


@app.get("/api/advisories")
async def advisories(language: str = "en") -> list[dict]:
    return (await current_report(language))["advisories"]
