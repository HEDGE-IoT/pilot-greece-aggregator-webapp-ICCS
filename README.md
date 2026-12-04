# Aggregator Platform

[![Python](https://img.shields.io/badge/python-3.9-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688.svg)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-18+-61DAFB.svg)](https://react.dev/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED.svg)](https://docs.docker.com/compose/)

**Forecasting, Monitoring and Demand-Response Optimization for Energy Aggregators**

> **Live Demo**: [https://aggregator.hedgeiot.epu.ntua.gr/](https://aggregator.hedgeiot.epu.ntua.gr/)

This repository contains two integrated tools for energy aggregation:

1. **Aggregator Backend** – A FastAPI service providing consumption and PV forecasting, market data, analytics, and day-ahead flexibility optimization
2. **Aggregator Dashboard** – A React web application that visualizes monitoring data, forecasts and flexibility plans, secured through Keycloak

The tools enable aggregators to forecast portfolio and household demand, monitor it in real time, and generate optimized market bids and customer incentive offers.

---

## Table of Contents

- [Live Demo](#live-demo)
- [Features](#features)
- [Architecture](#architecture)
- [Quick Start](#quick-start)
- [Installation](#installation)
- [Usage](#usage)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [Documentation](#documentation)
- [Troubleshooting](#troubleshooting)
- [Contact](#contact)

---

## Live Demo

- **Aggregator Dashboard**: [https://aggregator.hedgeiot.epu.ntua.gr/](https://aggregator.hedgeiot.epu.ntua.gr/)

The hosted version runs on the project infrastructure. For private use or customization, deploy your own instance using the instructions below.

---

## Features

### Aggregator Backend

- **Aggregated Forecasting**: Recursive hourly 24-hour forecasts (GRU/LSTM) for the monitored portfolio
- **Global Household Forecasting**: One shared model with household embeddings, per-household lags, calendar features and weather
- **Individual Forecasting**: Household short-term (15') forecasts and 24-hour weather-aware forecasts
- **PV Forecasting**: Recursive PV production forecasting
- **Market Data**: Greek day-ahead market clearing prices (MCP), day-ahead load and daily energy balance
- **Flexibility Optimization**: Thompson Sampling contextual bandits for customer incentives and CVaR-based day-ahead bid curves
- **Analytics**: Consumption, peak demand, load profile, power quality, anomalies, demand-response potential, peak-shaving and carbon footprint
- **Model Management**: Versioned models and optimization artifacts stored in MinIO

### Aggregator Dashboard

- **Overview**: Portfolio-level summary
- **Real-Time Monitoring**: Live aggregated consumption and production
- **Historical Statistics**: Hourly consumption and production history
- **Forecasts**: Aggregated and household forecasts
- **Flexibility**: Day plan, dispatch plan, customer offers and forecast data tabs
- **Flexibility Scenarios**: Scenario exploration for the optimization results
- **Authentication**: Keycloak single sign-on

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     Browser (user)                          │
└──────────────┬──────────────────────────────┬───────────────┘
               │ :3000                        │ login
               ▼                              ▼
┌──────────────────────────┐        ┌──────────────────────┐
│   Aggregator Dashboard   │        │      Keycloak        │
│   React (served build)   │        │  (external, realm    │
│                          │        │   "Aggregator")      │
└──────────────┬───────────┘        └──────────────────────┘
               │ REST (axios) :8000
               ▼
┌──────────────────────────────────────────────────────────────┐
│                  Aggregator Backend (FastAPI)                │
│  ┌──────────────┐  ┌───────────────┐  ┌──────────────────┐   │
│  │ Forecasting  │  │ Optimization  │  │ Market data &    │   │
│  │ GRU / LSTM   │  │ Bandits, CVaR │  │ analytics        │   │
│  └──────────────┘  └───────────────┘  └──────────────────┘   │
└────────┬───────────────────┬──────────────────┬──────────────┘
         ▼                   ▼                  ▼
  ┌─────────────┐     ┌────────────┐    ┌───────────────┐
  │ EHS         │     │ MinIO      │    │ External APIs │
  │ PostgreSQL  │     │ models &   │    │ ENEX,         │
  │ (readings)  │     │ artifacts  │    │ Open-Meteo    │
  └─────────────┘     └────────────┘    └───────────────┘
                      + local PostgreSQL (forecasts)
```

**Key Components:**

- **Dashboard**: React + MUI + Highcharts, built for production and served with `serve` on port 3000
- **Backend**: FastAPI on port 8000 (`ROOT_PATH` supports hosting behind a reverse proxy prefix such as `/api`)
- **Storage**: MinIO for models, local PostgreSQL for forecasts, remote EHS PostgreSQL for device readings
- **Deployment**: One root `docker-compose.yml` runs both tools

---

## Quick Start

### Option 1: Use Hosted Version (No Installation)

Visit [https://aggregator.hedgeiot.epu.ntua.gr/](https://aggregator.hedgeiot.epu.ntua.gr/) and log in with your Keycloak account.

### Option 2: Local Installation with Docker

#### Prerequisites

- Docker (≥20.10) with Docker Compose v2 (the root file uses `include`, which needs Compose ≥2.20)
- 4GB RAM minimum (the API image includes TensorFlow)
- Ports 3000, 8000, 9001 and 5432 available
- Credentials for the EHS database (`DB_*` variables)

#### Launch Both Tools

```bash
git clone <repository-url>
cd "Aggregator Platform"

# Create the backend configuration (see Installation below)
nano aggregator-backend-main/.env

docker compose up -d --build
```

**Access the tools:**

- Dashboard: [http://localhost:3000](http://localhost:3000)
- Backend API docs: [http://localhost:8000/docs](http://localhost:8000/docs)
- MinIO S3 API: `http://localhost:9001` (host port, mapped to container port 9000)
- Local PostgreSQL: `localhost:5432`

---

## Installation

### 1. Environment Configuration

Create `aggregator-backend-main/.env`:

```env
# EHS PostgreSQL - source of quarterly_data / device readings
DB_HOST=<ehs-host>
DB_PORT=<ehs-port>
DB_NAME=ehs
DB_USER=<user>
DB_PASSWORD=<password>

# MinIO object storage (use the S3 API port 9000, not the web console)
# Use s3:9000 for the MinIO container started by this compose file.
MINIO_URL=s3:9000
MINIO_ACCESS_KEY=<access-key>
MINIO_SECRET_KEY=<secret-key>
MINIO_BUCKET=mlflow-bucket

# Reverse-proxy prefix, leave empty when served from the domain root
ROOT_PATH=

# Local PostgreSQL (forecasts)
POSTGRES_USER=postgres
POSTGRES_PASSWORD=<password>
POSTGRES_DB=forecasts
```

> **Warning**: If `MINIO_URL` points to a remote/production MinIO, the `/train/*` and `/models/upload` endpoints write to it.

### 2. Dashboard Build Options

The dashboard URLs are compiled into the JavaScript bundle at build time. Override them with environment variables when running Compose:

| Variable | Default | Purpose |
|----------|---------|---------|
| `DASHBOARD_API_URL` | `http://localhost:8000` | Backend URL, **as reachable from your browser** |
| `DASHBOARD_KEYCLOAK_CLIENT_ID` | `aggregator_dev` | Keycloak client used for login |

```bash
DASHBOARD_API_URL=https://my-host/api docker compose up -d --build dashboard
```

When built outside this compose file, the dashboard falls back to the production API URL and the `aggregator` Keycloak client.

### 3. Useful Commands

```bash
docker compose ps                       # service status
docker compose logs -f api              # backend logs
docker compose up -d --build dashboard  # rebuild only the dashboard
docker compose down                     # stop (volumes are kept)
```

### Manual Installation (Development)

<details>
<summary>Click to expand manual setup instructions</summary>

#### Backend

```bash
cd aggregator-backend-main/fast_api
python3.9 -m venv venv
source venv/bin/activate
pip install -r requirements_api.txt

# Export the variables from the .env file, then:
uvicorn apisrc.service:app --host 0.0.0.0 --port 8000 --reload
```

The container copies `apisrc` to `/app/src` and runs `src.service:app`; from `fast_api/` the equivalent module path is `apisrc.service:app`.

#### Dashboard

```bash
cd aggregator_dash-main
npm install
REACT_APP_API_URL=http://localhost:8000 npm start
```

</details>

---

## Usage

### Workflow Overview

1. **Monitor**: Follow real-time consumption and production in the dashboard
2. **Forecast**: Train models (`/train/*`) and view forecasts in the Forecasts page
3. **Optimize**: Retrain the bandit model and generate a day-ahead run
4. **Review**: Inspect the day plan, dispatch plan and customer offers in the Flexibility page
5. **Settle**: Settle completed runs so the model learns from realized customer behavior

### Main Backend Endpoints

| Area | Endpoint |
|------|----------|
| Aggregated forecast | `GET /forecast/next-24-hours-recursive`, `GET /forecast/today-recursive` |
| Global household model | `POST /train/household-global/24h-recursive-weather`, `GET /forecast/household-global/{device_id}/24h-recursive-weather` |
| PV | `POST /pv/train`, `GET /pv/forecast` |
| Market data | `GET /mcp/{date}`, `GET /day_ahead_load/{date}`, `GET /daily_energy_balance/{date}` |
| Optimization | `POST /optimization/retrain`, `POST /optimization/run`, `GET /optimization/runs/{run_id}/day-plan`, `.../dispatch-plan`, `.../customer-offers`, `POST .../settlement` |
| Analytics | `GET /analytics/...`, `GET /real-time/...`, `GET /historical-statistics/...` |

The complete, interactive list is available at [http://localhost:8000/docs](http://localhost:8000/docs).

---

## Technology Stack

| Component | Technology |
|-----------|-----------|
| **Backend** | |
| Framework | FastAPI, Uvicorn |
| Machine Learning | TensorFlow / Keras 2.14, scikit-learn |
| Data | pandas, NumPy, SQLAlchemy, psycopg2 / asyncpg |
| Object Storage | MinIO |
| Database | PostgreSQL |
| **Dashboard** | |
| Framework | React 18 (Create React App) |
| UI Components | MUI |
| Visualization | Highcharts |
| HTTP Client | Axios |
| Authentication | Keycloak (keycloak-js) |
| **Deployment** | |
| Containerization | Docker |
| Orchestration | Docker Compose |

---

## Project Structure

```
Aggregator Platform/
├── README.md                          # This file
├── docker-compose.yml                 # Runs both tools
│
├── aggregator-backend-main/           # Backend service
│   ├── docker-compose.yml             # api + MinIO + PostgreSQL
│   ├── .env                           # Backend configuration (not committed)
│   ├── fast_api/
│   │   ├── Dockerfile                 # API container definition
│   │   ├── requirements_api.txt       # Python dependencies
│   │   └── apisrc/
│   │       ├── service.py             # FastAPI app: forecasting, market data, analytics
│   │       └── optimization_service.py# Flexibility optimization endpoints
│   └── mlflow-minio/                  # Optional MLflow + MinIO stack
│
└── aggregator_dash-main/              # Dashboard
    ├── Dockerfile.kub                 # Production build, served on port 3000
    ├── docker-compose.yml             # Standalone dashboard + Nginx Proxy Manager
    ├── package.json
    ├── config/my-env                  # Dev environment variables
    └── src/
        ├── App.js                     # Routes and axios base URL
        ├── Keycloak.js                # Keycloak configuration
        ├── Layout/                    # Application shell and menus
        ├── components/                # Shared components
        └── pages/                     # Overview, Monitoring, Historical, Forecasts, Flexibility
```

---

## Documentation

- [Backend README](aggregator-backend-main/README.md) – models, optimizer parameters and configuration
- [Dashboard README](aggregator_dash-main/README.md) – standalone deployment with Nginx Proxy Manager and Keycloak notes
- **API Documentation**: [http://localhost:8000/docs](http://localhost:8000/docs), [https://aggregator.hedgeiot.epu.ntua.gr/api/docs#/] (FastAPI Swagger UI)


---

## Troubleshooting

- **Keycloak "Invalid parameter: redirect_uri"**: the Keycloak client does not allow `http://localhost:3000`. Ask the Keycloak administrator to add `http://localhost:3000/*` as a valid redirect URI and web origin, or choose another client with `DASHBOARD_KEYCLOAK_CLIENT_ID`.
- **Container name conflict (`/aggregator-minio` already in use)**: the root compose file uses the project name `aggregator-backend`, shared with the standalone backend stack. Run `docker compose` from the same project, or remove the old containers with `docker rm -f <name>`.
- **Dashboard cannot reach the API**: `DASHBOARD_API_URL` is used by the browser, not by Docker. Rebuild the dashboard after changing it.
- **Apple Silicon**: the dashboard image is pinned to `linux/amd64` and runs under emulation, so its first build is slow.

---

## Contact

**Corresponding Author**: Nickie Gkolia
**Email**: [ngkolia@epu.ntua.gr](mailto:ngkolia@epu.ntua.gr)  
**Institution**: National Technical University of Athens, Greece  
**Laboratory**: [Decision Support Systems Laboratory](https://www.epu.ntua.gr)

---

## Known Limitations

- The dashboard requires an external Keycloak server and an allowed redirect URI for the host it runs on
- Forecasts depend on data in the remote EHS database and on external services (ENEX, Open-Meteo)
- Models must be trained (`/train/*`) before the matching forecast endpoints return results
