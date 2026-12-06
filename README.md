# CropSense
Helping farmers and maintaining sustainable development


CropSense is a lightweight agricultural monitoring dashboard that combines weather data, farm profile information, and crop decision logic into a simple farmer-friendly advisory system.

It is built with a React frontend and a FastAPI backend, and provides irrigation guidance, crop health insights, localized alerts, and weather-based recommendations for a farmer's saved farm profile.

## Overview

CropSense helps farmers quickly understand:

- current weather conditions
- rainfall and forecast risk
- soil moisture status
- crop health and stress level
- irrigation actions to take
- localized alerts and advisories in English and Hindi

## Architecture

### High-level flow

```text
React frontend (Vite + TypeScript)
        |
        v
FastAPI backend
        |
        +--> weather.py        -> Open-Meteo fetch + normalization + fallback handling
        +--> ml/serve.py       -> optional model correction for daily forecast values
        +--> predictions.py    -> irrigation logic, crop scoring, alerts, advisories
        +--> database.py       -> SQLite farmer and farm profile
        +--> data.py           -> estimated soil moisture fallback
```

### Frontend

Key frontend folders:

- `src/App.tsx` – app routing and layout
- `src/context/AppContext.tsx` – language/theme settings
- `src/services/` – API calls and data access layer
- `src/pages/` – dashboard, farm, weather, irrigation, alerts, and advisory pages

### Backend

Key backend modules:

- `backend/app/database.py` – SQLite persistence for farmer and farm profiles
- `backend/app/main.py` – FastAPI entry point and route definitions
- `backend/app/weather.py` – weather provider integration and fallback logic
- `backend/app/predictions.py` – irrigation and crop prediction rules
- `backend/app/database.py` – SQLite persistence for the farmer and farm profile
- `backend/app/data.py` – estimated soil moisture fallback

## Features

- Weather dashboard with 5-day forecast
- Crop health score and condition assessment
- Irrigation recommendation engine
- Alert generation for heat, rainfall, and crop stress
- Advisory cards with action suggestions
- English/Hindi language support
- Local theme and language preferences via browser storage
- First-run farmer and farm profile setup, with profile editing
- Fallback sample weather when external weather services fail

## Project status

This project is currently an MVP and uses:

- one farmer and farm profile stored in SQLite (`backend/cropsense.sqlite3` by default)
- live soil sensor ingestion, with an estimated fallback until sensor calibration is configured
- transparent rule-based crop advisories, separate from the optional weather correction model
- a weather correction model that is served only after passing the documented promotion gate; the current evaluation has not passed, so the API keeps raw forecasts

This keeps the system easy to inspect, test, and evolve.

## Arduino soil sensor

The backend accepts one soil sensor for the configured farm. Send an HTTP `POST`
to `http://<computer-LAN-IP>:8000/api/sensors/soil-moisture` with JSON such as:

```json
{"deviceId":"field-node","rawAdc":2310,"voltage":1.87}
```

The response includes the stored reading. The latest 500 readings are kept in
the same SQLite database as the farm profile. `GET /api/sensors/soil-moisture`
reports whether a reading arrived in the last 2 minutes. The dashboard shows the
sensor as disconnected after a backend restart until a new reading arrives, and
refreshes sensor and irrigation status every 2 seconds. Older readings are not
used in recommendations. An uncalibrated sensor is shown as connected, while its
moisture value remains the clearly labeled estimate until calibration is set.

ADC count and voltage are stored as raw device data. To use voltage in
irrigation and crop-health recommendations, first measure the voltage with the
probe in dry soil and in thoroughly wet soil, then set these backend environment
variables before starting it:

```powershell
$env:CROPSENSE_SENSOR_DRY_VOLTAGE = "<dry voltage>"
$env:CROPSENSE_SENSOR_WET_VOLTAGE = "<wet voltage>"
```

The backend then maps the dry reading to 0% and the wet reading to 100%, with a
linear estimate between them. This is a sensor calibration estimate, not a
laboratory soil-water measurement. Until calibrated, the backend records the
readings and continues to label and use the existing estimated fallback. The
device may instead send a calibrated `moisturePercent` from 0 to 100.

For an Arduino on the same Wi-Fi, start the backend so it listens on the LAN:

```powershell
python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

Use the computer's LAN IP in the Arduino URL. Keep the backend on a trusted
local network; this MVP sensor endpoint does not authenticate devices.

The first-run form asks for the farmer's name and contact details, farm location (latitude and longitude), area, crop and growth stage, soil type, and irrigation method. No demo profile is inserted. To store the database elsewhere, set `CROPSENSE_DB_PATH` before starting the backend. The current app stores one profile per installation; shared multi-user access needs authentication and is not enabled.

## Setup

### Prerequisites

- Python 3.10+
- Node.js 18+
- npm

### 1. Create and activate a Python environment

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend/requirements.txt
```

### 2. Install frontend dependencies

```powershell
npm install
```

### 3. Start the backend

```powershell
python -m uvicorn app.main:app --app-dir backend --reload
```

### 4. Start the frontend

```powershell
npm run dev
```

The frontend runs on:

```text
http://127.0.0.1:5173
```

The backend runs on:

```text
http://127.0.0.1:8000
```

### Optional API base configuration

The frontend uses `/api` by default and proxies to the local FastAPI app. If needed, you can override it with:

```powershell
$env:VITE_API_BASE_URL = "http://127.0.0.1:8000"
```

## Usage

After both services are running:

1. Open the frontend in the browser.
2. Enter farmer and farm details when the setup form appears.
3. Navigate through the Dashboard, Weather, Farm, Crop Health, Irrigation, Alerts, and Advisory pages.
4. Review live or fallback weather data.
5. Use recommendations to decide irrigation timing and crop action.
6. Switch language or theme from the settings area.

## Pipelines

### Weather pipeline

1. Backend reads the saved farm coordinates and requests weather data from Open-Meteo.
2. Data is normalized into consistent current and forecast fields.
3. If the source fails or returns incomplete data, it falls back to sample weather values.
4. If a validated model artifact is available, the backend optionally refines daily maximum/minimum temperatures and rain probability. Missing or failed model inference leaves weather unchanged; fallback weather is not refined.
5. Cached results are refreshed every 10 minutes.

### Prediction pipeline

1. Weather and soil conditions are passed into the prediction engine.
2. The engine evaluates rainfall, temperature, moisture, and humidity.
3. It computes irrigation status and crop health score.
4. Alerts and advisory objects are generated for the UI.

## API endpoints

All routes are under `/api` and accept an optional `language` query parameter, for example: `?language=hi`.

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/health` | Health check for the backend service |
| GET | `/api/profile` | Profile setup status and saved farmer/farm details |
| PUT | `/api/profile` | Create or update the farmer and farm profile |
| GET | `/api/farmer` | Farmer profile information |
| GET | `/api/farm` | Farm details and geographic metadata |
| GET | `/api/weather` | Current weather and 5-day forecast |
| GET | `/api/irrigation` | Irrigation recommendation |
| GET | `/api/crop-health` | Crop condition summary and score |
| GET | `/api/alerts` | Weather and crop alerts |
| GET | `/api/advisories` | Farmer guidance and next actions |

### Example response

#### Health check

```json
{
  "status": "ok",
  "service": "cropsense-api"
}
```

#### Weather

```json
{
  "current": {
    "temperature": 28.8,
    "weatherCondition": "Partly cloudy",
    "humidity": 62,
    "rainProbability": 20,
    "windSpeed": 10.1,
    "rainfall": 0.0,
    "feelsLike": 29.3,
    "icon": "CloudSun",
    "lastUpdated": "2026-10-11T12:34:56+00:00"
  },
  "forecast": [
    {
      "date": "2026-10-11",
      "dayName": "Today",
      "tempMax": 30.0,
      "tempMin": 21.0,
      "weatherCondition": "Partly cloudy",
      "rainProbability": 20,
      "expectedRainfall": 0.0,
      "icon": "CloudSun"
    }
  ],
  "dataSource": "Open-Meteo",
  "isFallback": false
}
```

## Validation

Run the project checks with:

```powershell
python -m unittest discover -s backend/tests
npm run build
npm run lint
```

## Repository structure

```text
CropSense/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── crop_config.py
│   │   ├── data.py
│   │   ├── main.py
│   │   ├── predictions.py
│   │   └── weather.py
│   ├── requirements.txt
│   ├── ml/
│   │   ├── __init__.py
│   │   ├── evaluate.py
│   │   ├── features.py
│   │   ├── README.md
│   │   ├── serve.py
│   │   └── train.py
│   └── tests/
│       ├── test_ml.py
│       └── test_predictions.py
├── public/
├── src/
│   ├── App.tsx
│   ├── components/
│   ├── context/
│   ├── data/
│   ├── pages/
│   ├── services/
│   ├── types/
│   ├── i18n.ts
│   ├── index.css
│   └── main.tsx
├── README.md
├── index.html
├── package.json
├── tsconfig.json
├── vite.config.ts
├── eslint.config.js
└── .gitignore
```

## Future scope

- connect to real farm sensor data
- improve and validate the optional weather correction model against proxy truth and, when available, local observations
- add authentication for shared multi-user deployments
- support historical analytics and multi-farm management
- expand irrigation automation and remote monitoring

## Summary

CropSense is a practical crop advisory and monitoring dashboard designed for clear, actionable agricultural guidance. It combines weather intelligence, crop logic, and a simple interface to support farm decision-making in an easy-to-extend MVP format.
