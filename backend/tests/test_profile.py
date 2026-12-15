import asyncio
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from pydantic import ValidationError

from backend.app import main
from backend.app.database import get_profile, save_profile
from backend.app.weather import fallback_weather


PROFILE = {
    "farmer": {
        "name": "Asha Rao",
        "phone": "+91 90000 11111",
        "village": "Keregodu",
        "district": "Mandya",
        "state": "Karnataka",
        "preferredLanguage": "en",
    },
    "farm": {
        "name": "North Field",
        "location": {
            "lat": 12.3,
            "lng": 76.6,
            "elevationM": 650,
            "village": "Keregodu",
            "district": "Mandya",
            "state": "Karnataka",
        },
        "area": 2.5,
        "areaUnit": "acres",
        "crop": "Ragi",
        "cropStage": "Vegetative",
        "soilType": "Sandy loam",
        "irrigationType": "Drip",
    },
}


class ProfilePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        env = patch.dict(os.environ, {"CROPSENSE_DB_PATH": os.path.join(self.temp_dir.name, "profile.sqlite3")})
        env.start()
        self.addCleanup(env.stop)

    def test_new_database_starts_without_a_demo_profile(self):
        self.assertIsNone(get_profile())
        self.assertEqual(main.profile(), {"configured": False, "farmer": None, "farm": None})
        with self.assertRaises(HTTPException) as error:
            main.farmer()
        self.assertEqual(error.exception.status_code, 409)

    def test_profile_can_be_created_and_updated(self):
        first = main.update_profile(main.ProfileInput(**PROFILE))
        self.assertTrue(first["configured"])
        self.assertEqual(first["farmer"]["name"], "Asha Rao")
        self.assertEqual(first["farm"]["location"]["lat"], 12.3)

        changed = {**PROFILE, "farmer": {**PROFILE["farmer"], "name": "Asha R."}}
        second = main.update_profile(main.ProfileInput(**changed))
        self.assertEqual(second["farmer"]["name"], "Asha R.")
        self.assertEqual(main.farm()["name"], "North Field")

    def test_invalid_coordinates_are_rejected(self):
        invalid = {**PROFILE, "farm": {**PROFILE["farm"], "location": {**PROFILE["farm"]["location"], "lat": 120}}}
        with self.assertRaises(ValidationError):
            main.ProfileInput(**invalid)
        self.assertIsNone(get_profile())

    def test_recommendation_routes_require_profile_setup(self):
        with self.assertRaises(HTTPException) as error:
            main.required_profile()
        self.assertEqual(error.exception.status_code, 409)

    def test_save_profile_round_trips_units_and_location(self):
        from backend.app.main import ProfileInput

        payload = ProfileInput(**PROFILE)
        saved = save_profile(payload.farmer.model_dump(), payload.farm.model_dump(by_alias=True))
        self.assertEqual(saved["farm"]["areaUnit"], "acres")
        self.assertEqual(saved["farm"]["location"]["lng"], 76.6)

    def test_sensor_reading_is_saved_and_used_when_calibrated(self):
        payload = main.SoilSensorInput(deviceId="field-node", rawAdc=2310, voltage=1.87)
        with patch.dict(os.environ, {"CROPSENSE_SENSOR_DRY_VOLTAGE": "3.0", "CROPSENSE_SENSOR_WET_VOLTAGE": "1.0"}):
            response = main.ingest_soil_sensor(payload)
        self.assertTrue(response["accepted"])
        self.assertEqual(response["reading"]["rawAdc"], 2310)
        self.assertEqual(response["reading"]["moisturePercent"], 56.5)
        status = main.soil_sensor_status()
        self.assertTrue(status["connected"])
        self.assertTrue(status["calibrated"])
        self.assertEqual(status["reading"]["deviceId"], "field-node")

    def test_sensor_voltage_is_stored_without_inventing_moisture(self):
        response = main.ingest_soil_sensor(main.SoilSensorInput(rawAdc=2200, voltage=1.8))
        self.assertIsNone(response["reading"]["moisturePercent"])
        status = main.soil_sensor_status()
        self.assertTrue(status["connected"])
        self.assertFalse(status["calibrated"])

    def test_live_sensor_reading_is_exposed_in_irrigation_report(self):
        main.ingest_soil_sensor(main.SoilSensorInput(rawAdc=2310, voltage=1.87, moisturePercent=47))
        with (
            patch.object(main, "required_profile", return_value=PROFILE),
            patch.object(main, "current_weather", new=AsyncMock(return_value=fallback_weather())),
        ):
            report = asyncio.run(main.current_report())
        self.assertTrue(report["irrigation"]["sensorConnected"])
        self.assertEqual(report["irrigation"]["soilMoisture"], 47)
        self.assertEqual(report["irrigation"]["soilMoistureSource"], "Live sensor reading")
        self.assertEqual(report["irrigation"]["sensorReading"]["rawAdc"], 2310)

    def test_persisted_recent_reading_stays_connected_across_instances(self):
        # Serverless deployments (e.g. Vercel) do not share in-memory state across requests.
        main.save_soil_sensor_reading(
            {
                "deviceId": "field-node",
                "rawAdc": 2200,
                "voltage": 1.8,
                "moisturePercent": 40,
                "receivedAt": datetime.now(timezone.utc).isoformat(),
            }
        )
        status = main.soil_sensor_status()
        self.assertTrue(status["connected"])
        self.assertEqual(status["reading"]["moisturePercent"], 40)

    def test_sensor_disconnects_after_two_minutes_without_a_response(self):
        main.save_soil_sensor_reading(
            {
                "deviceId": "field-node",
                "rawAdc": 2200,
                "voltage": 1.8,
                "moisturePercent": 42,
                "receivedAt": (datetime.now(timezone.utc) - timedelta(minutes=2, seconds=1)).isoformat(),
            }
        )
        self.assertFalse(main.soil_sensor_status()["connected"])

    def test_stale_sensor_reading_is_not_returned_as_current(self):
        main.save_soil_sensor_reading(
            {
                "deviceId": "field-node",
                "rawAdc": 2200,
                "voltage": 1.8,
                "moisturePercent": 40,
                "receivedAt": "2020-01-01T00:00:00+00:00",
            }
        )
        self.assertIsNone(main.current_soil_sensor_reading())

    def test_database_calibration_round_trip_and_voltage_conversion(self):
        cal_res = main.update_sensor_calibration(
            main.SensorCalibrationInput(deviceId="field-node", dryVoltage=3.0, wetVoltage=1.0)
        )
        self.assertTrue(cal_res["configured"])
        self.assertEqual(cal_res["calibration"]["source"], "database")

        response = main.ingest_soil_sensor(main.SoilSensorInput(deviceId="field-node", rawAdc=2310, voltage=1.87))
        self.assertEqual(response["reading"]["moisturePercent"], 56.5)
        self.assertTrue(main.soil_sensor_status()["calibrationConfigured"])

    def test_sensor_history_and_optional_api_key(self):
        with patch.dict(os.environ, {"CROPSENSE_SENSOR_API_KEY": "secret-key"}):
            with self.assertRaises(HTTPException) as err:
                main.ingest_soil_sensor(main.SoilSensorInput(moisturePercent=35), x_sensor_key="wrong")
            self.assertEqual(err.exception.status_code, 401)

            accepted = main.ingest_soil_sensor(main.SoilSensorInput(moisturePercent=35), x_sensor_key="secret-key")
            self.assertTrue(accepted["accepted"])

        history = main.soil_sensor_history(limit=5)
        self.assertEqual(len(history["readings"]), 1)
        self.assertEqual(history["readings"][0]["moisturePercent"], 35)

    def test_health_reports_database_mode(self):
        health = main.health()
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["database"], "sqlite")

    def test_postgres_url_strips_supabase_non_libpq_params(self):
        from backend.app.database import _postgres_url

        raw = "postgres://user:pass@host:6543/postgres?sslmode=require&supa=base-pooler.x&pgbouncer=true"
        with patch.dict(os.environ, {"POSTGRES_URL": raw}, clear=False):
            os.environ.pop("DATABASE_URL", None)
            self.assertEqual(
                _postgres_url(),
                "postgresql://user:pass@host:6543/postgres?sslmode=require",
            )


if __name__ == "__main__":
    unittest.main()
