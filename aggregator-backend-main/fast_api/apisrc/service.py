from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Date, Numeric, UniqueConstraint, text, func
from sqlalchemy.ext.automap import automap_base
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session, Mapped
from sqlalchemy.dialects.postgresql import insert as pg_insert
from fastapi.middleware.cors import CORSMiddleware
from fastapi import Depends, FastAPI, HTTPException, UploadFile, File, Path, Query
from sqlalchemy import Column, Integer, String, Float, Index, DateTime
from sqlalchemy.exc import SQLAlchemyError
from typing import List, Optional, Dict, Any, Tuple
from pydantic import BaseModel, Field, validator
from datetime import datetime, timezone, timedelta, date
from functools import lru_cache
from urllib.parse import urlencode
from urllib.request import urlopen
import numpy as np
import joblib
import io
import csv
import logging
import pandas as pd
from sklearn.preprocessing import MinMaxScaler, LabelEncoder
from tensorflow.keras.layers import LSTM, Dense, Dropout, GRU, Bidirectional, Input, Embedding, Flatten, Concatenate
from tensorflow.keras.models import Sequential, load_model, Model
from tensorflow.keras.callbacks import EarlyStopping
import matplotlib.pyplot as plt
import os
from minio import Minio
from minio.error import S3Error
from datetime import timedelta
import seaborn as sns
import matplotlib.pyplot as plt
from fastapi.responses import StreamingResponse
import asyncpg
from tensorflow.keras.optimizers.schedules import ExponentialDecay
from tensorflow.keras.optimizers import Adam
from tensorflow.keras.callbacks import EarlyStopping
from sklearn.preprocessing import MinMaxScaler
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score, mean_absolute_percentage_error
import os
import joblib
import uvicorn
from tempfile import NamedTemporaryFile
import h5py
from io import BytesIO
import tempfile
import httpx
from fastapi.middleware.cors import CORSMiddleware
from zoneinfo import ZoneInfo 
import plotly.graph_objects as go
import json
# Optimization-specific imports
import math
import random
import uuid
from dataclasses import dataclass
import openpyxl
import requests
from bs4 import BeautifulSoup
import pickle

# MinIO configuration
MINIO_URL = os.getenv("MINIO_URL", "localhost:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "access")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "secret")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "mlflow-bucket")

_minio_secure_from_scheme = None
if "://" in MINIO_URL:
    _scheme, MINIO_URL = MINIO_URL.split("://", 1)
    _minio_secure_from_scheme = _scheme.lower() == "https"
MINIO_URL = MINIO_URL.rstrip("/")

MINIO_SECURE = os.getenv(
    "MINIO_SECURE",
    "true" if _minio_secure_from_scheme else "false",
).lower() == "true"

minio_client = Minio(
    MINIO_URL,
    access_key=MINIO_ACCESS_KEY,
    secret_key=MINIO_SECRET_KEY,
    secure=MINIO_SECURE
)

# Replace the existing upload_file_to_minio with these functions:
async def put_object_to_minio(bucket_name: str, object_name: str, data):
    """Store data in MinIO without local files"""
    try:
        if not minio_client.bucket_exists(bucket_name):
            minio_client.make_bucket(bucket_name)
        
        buffer = io.BytesIO()
        
        if isinstance(data, str):
            buffer.write(data.encode('utf-8'))
        elif isinstance(data, bytes):
            buffer.write(data)
        elif object_name.endswith('.h5') or object_name.endswith('.keras'):
            # Handle Keras models
            with h5py.File(buffer, 'w') as f:
                data.save(f)
        else:
            joblib.dump(data, buffer)
        
        buffer.seek(0, 2)  
        size = buffer.tell()
        buffer.seek(0)
        
        minio_client.put_object(
            bucket_name,
            object_name,
            buffer,
            length=size
        )
        logging.info(f"Uploaded {object_name} to bucket {bucket_name}")
        return True
        
    except Exception as err:
        logging.error(f"Error while uploading {object_name}: {str(err)}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to upload {object_name}: {str(err)}"
        )
    finally:
        if 'buffer' in locals():
            buffer.close()

async def get_object_from_minio(bucket_name: str, object_name: str):
    """Retrieve data from MinIO and return the correct object type"""
    response = None
    try:
        response = minio_client.get_object(bucket_name, object_name)
        data = response.read()

        if object_name.endswith(".h5") or object_name.endswith(".keras"):
            with NamedTemporaryFile(suffix=".h5", delete=True) as tmp:
                tmp.write(data)
                tmp.flush()
                return load_model(tmp.name)

        elif object_name.endswith(".pkl"):
            return joblib.load(io.BytesIO(data))

        return data

    except S3Error as err:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to retrieve {object_name} from MinIO: {err}"
        )
    except Exception as err:
        raise HTTPException(
            status_code=500,
            detail=f"Error loading {object_name}: {err}"
        )
    finally:
        if response:
            response.close()
            response.release_conn()


# -----------------------------
# Adjust MinIO Functions
# -----------------------------
async def create_user_bucket(user_id: str, pilot: str, domain: str) -> str:
    user_bucket = f"{user_id}-{pilot}-{domain}".lower().replace("_", "-")
    user_bucket = ''.join(c for c in user_bucket if c.isalnum() or c == '-')
    
    try:
        if not minio_client.bucket_exists(user_bucket):
            minio_client.make_bucket(user_bucket)
            logging.info(f"Bucket {user_bucket} created successfully.")
        else:
            logging.info(f"Bucket {user_bucket} already exists.")
    except S3Error as err:
        logging.error(f"Failed to create or verify bucket {user_bucket}: {err}")
        raise HTTPException(status_code=500, detail=f"MinIO error: {err}")
    
    return user_bucket

app = FastAPI(
    title="Aggregator Tool API",
    description="Energy aggregation and forecasting API for household consumption, weather-aware global models, PV production, market data, analytics, and flexibility optimization.",
    version="1.0.0",
    root_path=os.getenv("ROOT_PATH", "").rstrip("/"),
    license_info={
        "name": "MIT",
        "url": "https://opensource.org/licenses/MIT",
    },
    openapi_tags=[
        {
            "name": "Market Data",
            "description": "Access Greek energy market data: MCP prices from ENEX, day-ahead load forecasts from ADMIE, and daily energy balance analysis."
        },
        {
            "name": "Analytics and Reporting",
            "description": "Analyze historical aggregated energy usage, peak demand, load profiles, and power quality metrics across all monitored meters."
        },
        {
            "name": "Real-Time Monitoring",
            "description": "Monitor the latest aggregated quarter-hour consumption across all monitored meters."
        },
        {
            "name": "Historical Statistics",
            "description": "Retrieve rolling hourly consumption statistics for the monitored portfolio."
        },
        {
            "name": "Aggregated Forecast Next 24 Hours",
            "description": "Train models and generate hourly energy consumption forecasts for the next 24 hours based on aggregated data from multiple meters."
        },
        {
            "name": "Individual Short-Term Forecast (15')",
            "description": "Forecast 15-minute interval energy usage for individual devices or households, supporting granular-level short-term prediction."
        },
        {
            "name": "Individual 24h Forecast with Weather",
            "description": "Forecast 24-hour energy usage for individual devices or households, incorporating weather data to improve prediction accuracy."
        },
        {
            "name": "Global Household Forecast (24h + Weather)",
            "description": "A single model trained across all households, using a household embedding plus per-household lag/rolling features, weather, and calendar features. Evaluated per-household to catch households the aggregate metrics might hide."
        },
        {
            "name": "PV Production Forecasting",
            "description": "Forecast photovoltaic (PV) energy generation for individual installations, helping to optimize energy management and planning."
        },
        {
            "name": "Flexibility Optimization",
            "description": "Optimize energy usage flexibility by analyzing historical data, peak demand, forecasts, load profiles, and power quality metrics across all monitored meters."
        }

    ]
)

# PostgreSQL Database Connection Settings
DB_SETTINGS = {
    "host": os.getenv("DB_HOST"),
    "port": int(os.getenv("DB_PORT", "5432")),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
    "database": os.getenv("DB_NAME"),
}

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

LOOK_BACK = 48  
FORECAST_HORIZON = 24  

# Model registry structure in MinIO
# models/{model_type}/versions/{timestamp}_{model_type}.{ext}
# models/{model_type}/active.txt (contains active version timestamp)

MODEL_TYPES = {
    "next_24h": "gru_energy_forecast",
    "short_term": "gru_energy_forecast_short", 
    "recursive_24h": "gru_recursive_24h",
    "recursive_short": "gru_recursive_short",
    "recursive_weather": "gru_recursive_weather",
    "pv_forecast": "pv_forecast",
    "house_short_term": "house_gru_recursive_short",
    "house_24h": "house_gru_recursive_24h_weather",
    "household_global_24h": "global_household_gru_24h_weather"
}

# Legacy paths for backward compatibility
MODEL_PATH = "gru_energy_forecast.h5" 
SCALER_TARGET_PATH = "scaler_target.pkl"  
SCALER_FEATURES_PATH = "scaler_features.pkl"  
FEATURE_NAMES_PATH = "feature_columns.pkl"  

# recursive_24h has its own model file, but previously shared next_24h's scaler/feature
# paths above (bug: training either endpoint silently overwrote the other's normalization).
SCALER_TARGET_RECURSIVE_24H = "scaler_target_recursive_24h.pkl"
SCALER_FEATURES_RECURSIVE_24H = "scaler_features_recursive_24h.pkl"
FEATURE_NAMES_RECURSIVE_24H = "feature_columns_recursive_24h.pkl"

LOOK_BACK_SHORT = 16  # 4 hours (16 x 15 min intervals)
SCALER_SHORT_TARGET = "scaler_target_short.pkl" 
SCALER_SHORT_FEATURES = "scaler_features_short.pkl"  
FEATURE_NAMES_SHORT = "feature_columns_short.pkl"

# Global household model: shares one model/embedding across all households, so look-back needs
# to cover the longest lag feature (t-168h) plus the sequence window itself.
HOUSEHOLD_GLOBAL_LOOK_BACK = 48  # hours
HOUSEHOLD_EMBEDDING_DIM = 8

# Initialize Scalers
target_scaler = MinMaxScaler() # for 1 hour data
feature_scaler = MinMaxScaler() # for 1 hour data

target_scaler_short = MinMaxScaler() # for 15 minute data
feature_scaler_short = MinMaxScaler() # for 15 minute data

# === MODEL VERSIONING HELPERS ===
def get_version_timestamp():
    """Generate version timestamp in format YYYYMMDD_HHMMSS"""
    from datetime import datetime
    return datetime.now().strftime("%Y%m%d_%H%M%S")

async def save_model_version(model_type: str, version: str, model_data, metadata: dict = None):
    """
    Save a versioned model with all artifacts to MinIO
    
    Args:
        model_type: Type from MODEL_TYPES keys
        version: Version timestamp
        model_data: Dict with keys: model, scaler_target, scaler_features, feature_columns, mae (optional)
        metadata: Additional training metadata (mse, mae, r2, etc.)
    """
    base_path = f"models/{model_type}/versions/{version}"
    
    # Save model
    await put_object_to_minio(MINIO_BUCKET, f"{base_path}_model.h5", model_data["model"])
    
    # Save scalers
    await put_object_to_minio(MINIO_BUCKET, f"{base_path}_scaler_target.pkl", model_data["scaler_target"])
    await put_object_to_minio(MINIO_BUCKET, f"{base_path}_scaler_features.pkl", model_data["scaler_features"])
    
    # Save feature columns
    await put_object_to_minio(MINIO_BUCKET, f"{base_path}_feature_columns.pkl", model_data["feature_columns"])
    
    # Save MAE if provided
    if "mae" in model_data:
        mae_buffer = io.BytesIO()
        joblib.dump(model_data["mae"], mae_buffer)
        mae_buffer.seek(0)
        await put_object_to_minio(MINIO_BUCKET, f"{base_path}_mae.pkl", mae_buffer.read())
    
    # Save metadata as JSON
    if metadata:
        metadata_json = json.dumps(metadata, indent=2)
        await put_object_to_minio(MINIO_BUCKET, f"{base_path}_metadata.json", metadata_json.encode('utf-8'))
    
    logging.info(f"Saved model version {version} for {model_type}")

async def set_active_model_version(model_type: str, version: str):
    """Set the active version for a model type"""
    active_path = f"models/{model_type}/active.txt"
    await put_object_to_minio(MINIO_BUCKET, active_path, version.encode('utf-8'))
    logging.info(f"Set active version for {model_type}: {version}")

async def get_active_model_version(model_type: str) -> str:
    """Get the active version for a model type, fallback to legacy if not found"""
    try:
        active_path = f"models/{model_type}/active.txt"
        data = await get_object_from_minio(MINIO_BUCKET, active_path)
        return data.decode('utf-8').strip() if isinstance(data, bytes) else str(data).strip()
    except:
        # No active version set, return None to use legacy paths
        return None

async def list_model_versions(model_type: str):
    """List all versions for a model type"""
    try:
        prefix = f"models/{model_type}/versions/"
        objects = minio_client.list_objects(MINIO_BUCKET, prefix=prefix, recursive=True)
        
        versions = {}
        for obj in objects:
            # Extract version from path: models/type/versions/20260619_123456_model.h5
            parts = obj.object_name.replace(prefix, "").split("_")
            if len(parts) >= 2:
                version = f"{parts[0]}_{parts[1]}"  # YYYYMMDD_HHMMSS
                if version not in versions:
                    versions[version] = {
                        "version": version,
                        "created": obj.last_modified,
                        "artifacts": []
                    }
                artifact_type = "_".join(parts[2:]).replace(".h5", "").replace(".pkl", "").replace(".json", "")
                versions[version]["artifacts"].append(artifact_type)
        
        return sorted(versions.values(), key=lambda x: x["version"], reverse=True)
    except Exception as e:
        logging.error(f"Error listing versions for {model_type}: {e}")
        return []

# === FETCH 1-HOUR DATA ===
async def fetch_hourly_data():
    query = """
    SELECT hour, SUM(energy_usage)/1000 AS energy_usage
    FROM hourly_data
    WHERE relay = 0
      AND (device_id IN ('daf0e971-f919-4de0-9dd8-53abc323b945', 'epu-03', 'hedge-iot-19', 'hedge-iot-01',
                            'hedge-iot-04', 'hedge-iot-xx2', 'hedge-iot-17', 'hedge-iot-athens1', 'hedge-iot-home1',
                            'epu-05', 'hedge-iot-bellos', 'hedge-iot-test', '23ba21ae-7a5f-483e-8fae-c6e10578b31a',
                            'metabuild-01', 'metabuild-03', 'metabuild-05', 'metabuild-07', 'metabuild-09', 
                            'epu-01', 'epu-02', '10d1b9b8-2150-4a69-a41c-7b6be97ee223', 'metabuild-11', 'epu-04',
                            'epu-07', 'epu-09', 'epu-8', 'epu-10', '6dd0a020-18ea-4179-9aa3-15126cef63b2',
                            '4e642813-49ad-48ee-8621-2bf16eb62a58', '5733e4e4-66d5-4ef6-b045-da54bb8e897c',
                            'ffb85c1e-67c6-44e0-a2cf-6739d2723c95', '33a119a0-b27f-4844-8bfc-b06f30bdf66e',
                            '84e316bd-57b7-4f6d-97d9-c5a4cd318d47', 'f67fec2d-2282-4d9e-b1b5-28e546f0b455',
                            '4e01a0d1-0e8f-483c-a044-56a234804503', '364614de-5d29-458e-92bf-01a74cfb7635',
                            '72400516-d0f1-4057-8e9d-9ecca246d3e2', '5ca921db-4092-4deb-964c-72382630ad8e',
                            '60103080-72bf-4579-a196-1acb188dec98', '9d75dec4-7ba0-44e9-9f12-4ad533c18747',
                            '70bf2fdc-1f77-4859-8e8f-58fcf6fa26b6', '70b02558-3a2c-4ac8-90b4-10967a1ec24e',
                            '6f056ef8-5d81-40e1-8588-2f8257ceb6b3', '0312a2f6-ac0b-40ec-9251-f711fb2c3e59',
                            '7529f67b-c58f-4f79-ab81-f29f25767809', '60494cd3-c6ff-471c-a3a5-511c82298afe',
                            'ed4d840a-526e-469b-b5c7-cad20c397bc8', '8001acdd-fd7c-4eb9-a2b2-e51a28d17bdb',
                            '9e8f2433-c8c1-45c3-9899-e4f1ba3f6ce2', 'f2ba050e-4c8a-4ec9-8ae0-248ee33c1666',
                            '6efae96d-bab6-41b9-a45c-a9a3cff64cb0', '73f22e74-9351-4722-8967-5796fb741b69',
                            'df5904db-96e9-4a1f-8a58-7acca91069c7', '1262edd4-111b-4229-9dc8-40cef94a9014',
                            'ea5e28e4-11e3-4ebe-b222-4e7188fcd3ef', '6db3fb5f-4342-4953-b30a-ef985a04b59d',
                            '0fe85b86-bd46-42ee-b483-6a6dbae80058', '18c22f48-6148-444b-a835-5c36253b2ac0',
                            'bc13d010-179e-4d44-89e3-fcc498302099', 'e489b1cb-cb6a-4987-a715-44327cfd70f5',
                            'ef04d7e2-52fa-4516-8bb9-cfbc47387e71', '2c2194cd-fffa-47eb-a695-7f34123ffbce',
                            'f5f1b0f3-6ebb-435f-9d3b-9b3e2dce61b1', 'f62f804c-fae8-4008-a700-8e47fab54a15',
                            '03d79442-5d7c-43f3-ad41-7da89d68d2f6', 'f1d79e70-ae5f-46ff-b49f-5e6bbce17466',
                            '8d5e0c37-7824-49df-87d7-b34ebe104487', 'ed97ab9c-04d0-4ac3-8b05-3c615bfe85c7',
                            '55058e11-c5b5-4ae0-ae55-0017db629817', 'c44186a3-de35-40d5-beeb-dbf2a672599a',
                            '61607de8-0053-49ba-9dc0-2efc78d57a3f', '7eb8ddd6-ed28-4af0-bc5d-41f2c1028d3c',
                            'd04f0ad0-1958-4e5c-90cb-234c32792d38', 'f0334755-91e3-4d0c-aa4b-22dd182690c3',
                            'd7b489d9-e4ef-46e7-889e-f31749b09d9e', '58b3309d-f8b4-44ae-b700-1e7dea8280b2',
                            '01f0d07f-bffa-44c8-a60f-cc27b16356bb', 'c76faf7f-53f1-45d1-abf0-abe5d16156b4',
                            'f2092c96-0282-48a4-a816-f98d72d86c8a', 'c94540e8-c848-4c1d-8040-d80452e17aba',
                            '5382470f-c1fa-4be4-a758-105e650daa21', '02b6844e-64b5-4642-90ad-646023b63802',
                            '110fff8b-77a3-4dbe-b61f-9a47bdffea6c', '2b2ee410-d1f0-4df7-97c3-def0ba6e1b31',
                            'a2d93fbe-f3b0-4bc5-ad01-2f4a31beef7e', '2b876836-88ad-4487-b3eb-b147e29b829b',
                            '32e43b8c-268e-4782-b4aa-cccc26dca11c', 'f4ab6b94-fadf-4b76-8b27-f3722e20dd60',
                            '58e3c0f4-a6e9-4264-83dc-69f13be1a4e7', '55921430-ba5f-4c8c-a763-79abef01ab76',
                            '1f1f97d2-f327-4f0f-9847-32f8d2c0b692', '4af15e7d-091d-461c-b183-0f39abcf7f15',
                            '2769189f-7570-4851-a8cd-ffd7c9eb3fde', '8b62236d-b68c-4e4a-962d-cb2cc6ec5e74'))
    GROUP BY hour
    ORDER BY hour;
    """
    
    conn = await asyncpg.connect(**DB_SETTINGS)
    rows = await conn.fetch(query)
    await conn.close()
    
    return pd.DataFrame(rows, columns=["hour", "energy_usage"])

async def fetch_quarterly_data():
    query = """
    SELECT quarter, SUM(energy_usage)/1000 AS energy_usage
    FROM quarterly_data
    WHERE relay = 0
      AND (device_id IN ('daf0e971-f919-4de0-9dd8-53abc323b945', 'epu-03', 'hedge-iot-19', 'hedge-iot-01',
                            'hedge-iot-04', 'hedge-iot-xx2', 'hedge-iot-17', 'hedge-iot-athens1', 'hedge-iot-home1',
                            'epu-05', 'hedge-iot-bellos', 'hedge-iot-test', '23ba21ae-7a5f-483e-8fae-c6e10578b31a',
                            'metabuild-01', 'metabuild-03', 'metabuild-05', 'metabuild-07', 'metabuild-09', 
                            'epu-01', 'epu-02', '10d1b9b8-2150-4a69-a41c-7b6be97ee223', 'metabuild-11', 'epu-04',
                            'epu-07', 'epu-09', 'epu-8', 'epu-10', '6dd0a020-18ea-4179-9aa3-15126cef63b2',
                            '4e642813-49ad-48ee-8621-2bf16eb62a58', '5733e4e4-66d5-4ef6-b045-da54bb8e897c',
                            'ffb85c1e-67c6-44e0-a2cf-6739d2723c95', '33a119a0-b27f-4844-8bfc-b06f30bdf66e',
                            '84e316bd-57b7-4f6d-97d9-c5a4cd318d47', 'f67fec2d-2282-4d9e-b1b5-28e546f0b455',
                            '4e01a0d1-0e8f-483c-a044-56a234804503', '364614de-5d29-458e-92bf-01a74cfb7635',
                            '72400516-d0f1-4057-8e9d-9ecca246d3e2', '5ca921db-4092-4deb-964c-72382630ad8e',
                            '60103080-72bf-4579-a196-1acb188dec98', '9d75dec4-7ba0-44e9-9f12-4ad533c18747',
                            '70bf2fdc-1f77-4859-8e8f-58fcf6fa26b6', '70b02558-3a2c-4ac8-90b4-10967a1ec24e',
                            '6f056ef8-5d81-40e1-8588-2f8257ceb6b3', '0312a2f6-ac0b-40ec-9251-f711fb2c3e59',
                            '7529f67b-c58f-4f79-ab81-f29f25767809', '60494cd3-c6ff-471c-a3a5-511c82298afe',
                            'ed4d840a-526e-469b-b5c7-cad20c397bc8', '8001acdd-fd7c-4eb9-a2b2-e51a28d17bdb',
                            '9e8f2433-c8c1-45c3-9899-e4f1ba3f6ce2', 'f2ba050e-4c8a-4ec9-8ae0-248ee33c1666',
                            '6efae96d-bab6-41b9-a45c-a9a3cff64cb0', '73f22e74-9351-4722-8967-5796fb741b69',
                            'df5904db-96e9-4a1f-8a58-7acca91069c7', '1262edd4-111b-4229-9dc8-40cef94a9014',
                            'ea5e28e4-11e3-4ebe-b222-4e7188fcd3ef', '6db3fb5f-4342-4953-b30a-ef985a04b59d',
                            '0fe85b86-bd46-42ee-b483-6a6dbae80058', '18c22f48-6148-444b-a835-5c36253b2ac0',
                            'bc13d010-179e-4d44-89e3-fcc498302099', 'e489b1cb-cb6a-4987-a715-44327cfd70f5',
                            'ef04d7e2-52fa-4516-8bb9-cfbc47387e71', '2c2194cd-fffa-47eb-a695-7f34123ffbce',
                            'f5f1b0f3-6ebb-435f-9d3b-9b3e2dce61b1', 'f62f804c-fae8-4008-a700-8e47fab54a15',
                            '03d79442-5d7c-43f3-ad41-7da89d68d2f6', 'f1d79e70-ae5f-46ff-b49f-5e6bbce17466',
                            '8d5e0c37-7824-49df-87d7-b34ebe104487', 'ed97ab9c-04d0-4ac3-8b05-3c615bfe85c7',
                            '55058e11-c5b5-4ae0-ae55-0017db629817', 'c44186a3-de35-40d5-beeb-dbf2a672599a',
                            '61607de8-0053-49ba-9dc0-2efc78d57a3f', '7eb8ddd6-ed28-4af0-bc5d-41f2c1028d3c',
                            'd04f0ad0-1958-4e5c-90cb-234c32792d38', 'f0334755-91e3-4d0c-aa4b-22dd182690c3',
                            'd7b489d9-e4ef-46e7-889e-f31749b09d9e', '58b3309d-f8b4-44ae-b700-1e7dea8280b2',
                            '01f0d07f-bffa-44c8-a60f-cc27b16356bb', 'c76faf7f-53f1-45d1-abf0-abe5d16156b4',
                            'f2092c96-0282-48a4-a816-f98d72d86c8a', 'c94540e8-c848-4c1d-8040-d80452e17aba',
                            '5382470f-c1fa-4be4-a758-105e650daa21', '02b6844e-64b5-4642-90ad-646023b63802',
                            '110fff8b-77a3-4dbe-b61f-9a47bdffea6c', '2b2ee410-d1f0-4df7-97c3-def0ba6e1b31',
                            'a2d93fbe-f3b0-4bc5-ad01-2f4a31beef7e', '2b876836-88ad-4487-b3eb-b147e29b829b',
                            '32e43b8c-268e-4782-b4aa-cccc26dca11c', 'f4ab6b94-fadf-4b76-8b27-f3722e20dd60',
                            '58e3c0f4-a6e9-4264-83dc-69f13be1a4e7', '55921430-ba5f-4c8c-a763-79abef01ab76',
                            '1f1f97d2-f327-4f0f-9847-32f8d2c0b692', '4af15e7d-091d-461c-b183-0f39abcf7f15',
                            '2769189f-7570-4851-a8cd-ffd7c9eb3fde', '8b62236d-b68c-4e4a-962d-cb2cc6ec5e74'))
    GROUP BY quarter
    ORDER BY quarter;
    """
    
    conn = await asyncpg.connect(**DB_SETTINGS)
    rows = await conn.fetch(query)
    await conn.close()
    
    return pd.DataFrame(rows, columns=["quarter", "energy_usage"])

def create_features(df):
    print("Columns at the start of create_features:", df.columns)  # Debugging

    df["rolling_mean_6h"] = df["energy_usage"].rolling(window=6, min_periods=1).mean()
    df["rolling_std_6h"] = df["energy_usage"].rolling(window=6, min_periods=1).std()
    df["lag_1h"] = df["energy_usage"].shift(1)
    df["lag_3h"] = df["energy_usage"].shift(3)
    df["lag_6h"] = df["energy_usage"].shift(6)

    df["h"] = df.index.hour
    df["day_of_week"] = df.index.dayofweek
    df["month"] = df.index.month
    df["day"] = df.index.day
    df["is_weekend"] = df["day_of_week"].apply(lambda x: 1 if x >= 5 else 0)

    print("Columns at the end of create_features:", df.columns)  # Debugging

    df.dropna(inplace=True)

# === PREPROCESS 15-MIN DATA ===
async def preprocess_quarterly_data(df, fit_scalers=True, persist_to_minio=True, target_scaler=None, feature_scaler=None):
    df["quarter"] = pd.to_datetime(df["quarter"])
    df.set_index("quarter", inplace=True)
    df = df.sort_values("quarter")
    df["energy_usage"] = pd.to_numeric(df["energy_usage"], errors="coerce")
    df = df.fillna(method="ffill")

    df["rolling_mean_1h"] = df["energy_usage"].rolling(window=4, min_periods=1).mean()
    df["rolling_std_1h"] = df["energy_usage"].rolling(window=4, min_periods=1).std()
    df["lag_15m"] = df["energy_usage"].shift(1)
    df["lag_30m"] = df["energy_usage"].shift(2)
    df["lag_1h"] = df["energy_usage"].shift(4)
    df["lag_3h"] = df["energy_usage"].shift(12)
    df["lag_6h"] = df["energy_usage"].shift(24)

    df["minute"] = df.index.minute
    df["hour"] = df.index.hour
    df["day_of_week"] = df.index.dayofweek
    df["month"] = df.index.month
    df["day"] = df.index.day
    df["is_weekend"] = df["day_of_week"].apply(lambda x: 1 if x >= 5 else 0)

    df.dropna(inplace=True)

    feature_columns = ["energy_usage"] + [col for col in df.columns if col != "energy_usage"]

    if fit_scalers:
        df[["energy_usage"]] = target_scaler_short.fit_transform(df[["energy_usage"]])
        df[feature_columns[1:]] = feature_scaler_short.fit_transform(df[feature_columns[1:]])

        # Callers that persist their own (e.g. per-device) scaler copies afterward should pass
        # persist_to_minio=False to avoid clobbering the shared aggregate short-term scalers.
        if persist_to_minio:
            await put_object_to_minio(MINIO_BUCKET, FEATURE_NAMES_SHORT, feature_columns)
            await put_object_to_minio(MINIO_BUCKET, SCALER_SHORT_TARGET, target_scaler_short)
            await put_object_to_minio(MINIO_BUCKET, SCALER_SHORT_FEATURES, feature_scaler_short)
    else:
        # Allow callers (e.g. per-device endpoints) to supply their own already-loaded
        # scalers instead of silently falling back to the shared aggregate ones.
        target_scaler_short_data = target_scaler if target_scaler is not None else await get_object_from_minio(MINIO_BUCKET, SCALER_SHORT_TARGET)
        feature_scaler_short_data = feature_scaler if feature_scaler is not None else await get_object_from_minio(MINIO_BUCKET, SCALER_SHORT_FEATURES)
        
        df[["energy_usage"]] = target_scaler_short_data.transform(df[["energy_usage"]])
        df[feature_columns[1:]] = feature_scaler_short_data.transform(df[feature_columns[1:]])

    return df, feature_columns

# =============================================================================
# OPTIMIZATION SERVICE INTEGRATION
# =============================================================================

# --- MCP Database Models ---
Base_MCP = declarative_base()

class McpPrice(Base_MCP):
    __tablename__ = "mcp_prices"

    id = Column(Integer, primary_key=True, autoincrement=True)
    trade_date = Column(Date, nullable=False, index=True)
    sort = Column(Integer, nullable=False)
    delivery_mtu = Column(DateTime, nullable=False)
    mcp = Column(Numeric(10, 4))
    periods_per_day = Column(Integer, nullable=False)
    delivery_duration_minutes = Column(Integer)
    source = Column(String(20), nullable=False, default="live")
    inserted_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("trade_date", "sort", name="uq_mcp_trade_date_sort"),
    )

# Create MCP database engine - local henex database for MCP storage
MCP_DATABASE_URL = os.getenv(
    "MCP_DATABASE_URL",
    "postgresql://henex:henex@localhost:5432/henex"
)

# Lazy initialization - only create when needed
engine_mcp = None
SessionLocal_MCP = None

def init_mcp_db():
    """Initialize MCP database tables (lazy, optional)"""
    global engine_mcp, SessionLocal_MCP
    
    if engine_mcp is not None:
        return  # Already initialized
    
    try:
        engine_mcp = create_engine(MCP_DATABASE_URL, pool_pre_ping=True)
        SessionLocal_MCP = sessionmaker(bind=engine_mcp)
        Base_MCP.metadata.create_all(engine_mcp)
        logging.info("MCP database initialized successfully")
    except Exception as e:
        logging.warning(f"MCP database not available (optimization features will be limited): {e}")
        engine_mcp = None
        SessionLocal_MCP = None

def upsert_mcp_day(trade_date: date, parsed: dict, source: str = "live") -> int:
    """Upsert all MTU rows for a single trade day"""
    if SessionLocal_MCP is None:
        raise RuntimeError("MCP database not initialized. Call init_mcp_db() first.")
    
    rows = [
        {
            "trade_date": trade_date,
            "sort": item["sort"],
            "delivery_mtu": datetime.fromisoformat(str(item["delivery_mtu"])),
            "mcp": item["mcp"],
            "periods_per_day": parsed["periods_per_day"],
            "delivery_duration_minutes": parsed.get("delivery_duration_minutes"),
            "source": source,
            "inserted_at": datetime.now(timezone.utc),
        }
        for item in parsed["mcp_data"]
    ]

    stmt = pg_insert(McpPrice).values(rows)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_mcp_trade_date_sort",
        set_={
            "delivery_mtu": stmt.excluded.delivery_mtu,
            "mcp": stmt.excluded.mcp,
            "periods_per_day": stmt.excluded.periods_per_day,
            "delivery_duration_minutes": stmt.excluded.delivery_duration_minutes,
            "source": stmt.excluded.source,
        },
    )

    with SessionLocal_MCP() as session:
        result = session.execute(stmt)
        session.commit()
        return result.rowcount

# --- Optimization Pydantic Schemas ---
class CustomerForecast(BaseModel):
    customer_id: str = Field(..., description="Customer/household identifier")
    load_forecast_kwh: List[float] = Field(..., description="96 forecasted load values in kWh")

    @validator("load_forecast_kwh")
    def validate_load_forecast(cls, v: List[float]) -> List[float]:
        if len(v) != 96:
            raise ValueError("load_forecast_kwh must contain exactly 96 values")
        if any((x is None) or (not np.isfinite(x)) or (x < 0) for x in v):
            raise ValueError("load_forecast_kwh must contain finite non-negative values")
        return v

class ForecastPayload(BaseModel):
    price_forecast_eur_kwh: List[float] = Field(..., description="96 forecasted price values in €/kWh")
    temperature_forecast_c: List[float] = Field(..., description="96 forecasted temperature values in °C")
    customers: List[CustomerForecast] = Field(..., description="Customer-level load forecasts")

    @validator("price_forecast_eur_kwh", "temperature_forecast_c")
    def validate_96_values(cls, v: List[float]) -> List[float]:
        if len(v) != 96:
            raise ValueError("forecast arrays must contain exactly 96 values")
        if any((x is None) or (not np.isfinite(x)) for x in v):
            raise ValueError("forecast arrays must contain finite values")
        return v

class RetrainRequest(BaseModel):
    training_start: str = Field(..., description="Training start date, YYYY-MM-DD")
    training_end: str = Field(..., description="Training end date, YYYY-MM-DD")
    device_ids: Optional[List[str]] = Field(None, description="Optional list of device IDs to include")
    seed: int = Field(13, description="Random seed for reproducible training")
    notes: Optional[str] = Field(None, description="Free text notes for model registry metadata")

    @validator("training_start", "training_end")
    def validate_dates(cls, v: str) -> str:
        try:
            datetime.strptime(v, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("dates must be in YYYY-MM-DD format") from exc
        return v

# --- Optimization Configuration and Classes ---
@dataclass
class OptimizerConfig:
    n_peak: int = 16
    n_low: int = 16
    incentives: Tuple[float, ...] = (0.00, 0.03, 0.06, 0.09, 0.12, 0.15, 0.18)
    agg_targets: Tuple[float, ...] = (0.45, 0.55, 0.65)
    max_steps_per_day: int = 6
    fallback_q_frac: float = 0.50
    fallback_bid_q: float = 0.50
    alpha_cvar: float = 0.20
    steps_per_curve: int = 5
    mc_samples: int = 400
    max_downshift_frac_per_mtu: float = 0.30
    min_load_mtu: float = 0.0
    eps0: float = 0.15
    eps_min: float = 0.02
    eps_tau: float = 60.0
    low_spread_stop: float = 0.04
    penalty_under: float = 0.02
    max_offers_per_day_per_customer: int = 8
    warmup_days: int = 21
    warmup_p_force_nonzero: float = 0.60
    warmup_min_nonzero_arm: int = 1
    d_feat: int = 8

class DataDrivenCustomer:
    def __init__(self, flex_day: float, sensitivity: float, curvature: float, 
                 eve_bias: float, weekend_mult: float, noise_rel: float):
        self.flex_day = float(flex_day)
        self.sensitivity = float(sensitivity)
        self.curvature = float(curvature)
        self.eve_bias = float(eve_bias)
        self.weekend_mult = float(weekend_mult)
        self.noise_rel = float(noise_rel)

    def ctx_scale(self, hour_peak: float, dow: int) -> float:
        s = math.sin(2 * math.pi * hour_peak / 24.0)
        scale = 1.0 + max(0.0, self.eve_bias * s)
        if dow in (5, 6):
            scale *= self.weekend_mult
        return scale

    def exp_shift(self, incentive: float, hour_peak: float, dow: int) -> float:
        if incentive <= 1e-12:
            return 0.0
        base = self.flex_day * self.ctx_scale(hour_peak, dow)
        resp = base * (1 - math.exp(-self.sensitivity * incentive)) ** self.curvature
        return float(min(resp, 0.35 * self.flex_day))

class LinTS:
    def __init__(self, actions: Tuple[float, ...], d: int, v: float = 0.4, l2: float = 1.0):
        self.actions = list(actions)
        self.K = len(self.actions)
        self.d = d
        self.v = v
        self.A = [np.eye(d) * l2 for _ in range(self.K)]
        self.b = [np.zeros((d,)) for _ in range(self.K)]

    def update(self, k: int, x: np.ndarray, r: float) -> None:
        x = x.reshape(-1,)
        self.A[k] += np.outer(x, x)
        self.b[k] += r * x

class OnlineVar:
    def __init__(self):
        self.n = 0
        self.mean = 0.0
        self.M2 = 0.0

    def update(self, x: float) -> None:
        self.n += 1
        dx = x - self.mean
        self.mean += dx / self.n
        self.M2 += dx * (x - self.mean)

    def var(self) -> float:
        return (self.M2 / (self.n - 1)) if self.n > 1 else 0.0

    def std(self, floor: float = 0.005) -> float:
        return max(floor, math.sqrt(self.var()))

# --- Optimization In-Memory Stores ---
RUN_STORE: Dict[str, Dict[str, Any]] = {}
MODEL_STORE: Dict[str, Dict[str, Any]] = {}
ACTIVE_MODEL_ID: Optional[str] = None

# --- Forecast Model Cache (to avoid reloading from MinIO) ---
FORECAST_MODEL_CACHE: Dict[str, Dict[str, Any]] = {}

# --- Weather Forecast Cache (to avoid hitting Open-Meteo API repeatedly) ---
WEATHER_FORECAST_CACHE: Dict[str, pd.DataFrame] = {}
WEATHER_CACHE_TIMESTAMP: Dict[str, datetime] = {}

# --- Helper Functions ---
def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()

def parse_date(date_str: str):
    try:
        return pd.to_datetime(date_str).date()
    except Exception as exc:
        raise ValueError("date must be in YYYY-MM-DD format") from exc

def iqr(a: np.ndarray, axis: int = 0) -> np.ndarray:
    q75 = np.nanquantile(a, 0.75, axis=axis)
    q25 = np.nanquantile(a, 0.25, axis=axis)
    return q75 - q25

def cyc_feat(x: float, period: float) -> Tuple[float, float]:
    return (math.sin(2 * math.pi * x / period), math.cos(2 * math.pi * x / period))

def gini(x: np.ndarray) -> float:
    x = np.asarray(x, dtype=float)
    if np.allclose(x.sum(), 0.0):
        return 0.0
    x = np.sort(x)
    n = x.size
    cumx = np.cumsum(x)
    return float((n + 1 - 2 * np.sum(cumx) / cumx[-1]) / n)

def cvar_of_profits(samples: np.ndarray, alpha: float) -> float:
    s = np.sort(samples)
    idx = max(1, int(math.ceil(alpha * len(s))))
    tail = s[:idx]
    return float(tail.mean()) if len(tail) > 0 else 0.0

# --- Data Loading Functions (from data_loading.py) ---
async def fetch_available_devices(conn: asyncpg.Connection, start: str, end: str, relay: int = 0) -> List[str]:
    """Return distinct device_id from quarterly_data for the given time window"""
    query = """
        SELECT DISTINCT device_id
        FROM quarterly_data
        WHERE relay = $1
          AND quarter >= $2
          AND quarter <= $3
        ORDER BY device_id;
    """
    start_dt = pd.to_datetime(start).to_pydatetime()
    end_dt = pd.to_datetime(end).to_pydatetime()
    rows = await conn.fetch(query, relay, start_dt, end_dt)
    return [r["device_id"] for r in rows]

async def fetch_quarterly_energy_for_opt(conn: asyncpg.Connection, devices: List[str], 
                                         start: str, end: str, relay: int = 0) -> pd.DataFrame:
    """Fetch energy data in long format: datetime | device_id | value"""
    query = """
        SELECT
            quarter AS datetime,
            device_id,
            SUM(energy_usage)/1000.0 AS value
        FROM quarterly_data
        WHERE relay = $1
          AND quarter >= $2
          AND quarter <= $3
          AND device_id = ANY($4::text[])
        GROUP BY quarter, device_id
        ORDER BY quarter, device_id;
    """
    start_dt = pd.to_datetime(start).to_pydatetime()
    end_dt = pd.to_datetime(end).to_pydatetime()
    rows = await conn.fetch(query, relay, start_dt, end_dt, devices)
    
    if not rows:
        return pd.DataFrame(columns=["datetime", "device_id", "value"])
    
    df = pd.DataFrame([dict(r) for r in rows])
    df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce").dt.tz_localize(None)
    df = df.dropna(subset=["datetime"])
    return df

def pivot_devices_for_opt(df_long: pd.DataFrame, freq: str = "15min") -> pd.DataFrame:
    """Convert long format to wide format with datetime index"""
    if df_long.empty:
        empty_df = pd.DataFrame()
        empty_df.index = pd.DatetimeIndex([], name="datetime")
        return empty_df
    
    wide = (
        df_long.pivot_table(
            index="datetime",
            columns="device_id",
            values="value",
            aggfunc="sum",
        )
        .sort_index()
        .resample(freq)
        .sum(min_count=1)
    )
    wide = wide[~wide.index.duplicated(keep="first")]
    wide.index = pd.to_datetime(wide.index).tz_localize(None)
    wide.index.name = "datetime"  # Preserve index name
    wide.columns.name = None
    return wide

async def fetch_temp_c_open_meteo_for_opt(start: str, end: str, freq: str = "15min") -> pd.DataFrame:
    """Fetch temperature data from Open-Meteo and resample to desired frequency"""
    start_date = pd.to_datetime(start).date().isoformat()
    end_date = pd.to_datetime(end).date().isoformat()
    
    lat, lon = 37.9838, 23.7275  # Athens
    url = (
        "https://archive-api.open-meteo.com/v1/archive"
        f"?latitude={lat}&longitude={lon}"
        f"&start_date={start_date}&end_date={end_date}"
        "&hourly=temperature_2m"
        "&timezone=Europe%2FAthens"
    )
    
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.get(url)
        r.raise_for_status()
        data = r.json()
    
    times = data["hourly"]["time"]
    temps = data["hourly"]["temperature_2m"]
    
    dt_raw = pd.to_datetime(times, errors="coerce")
    temps_s = pd.Series(temps)
    
    mask_valid = ~dt_raw.isna()
    dt_raw = dt_raw[mask_valid]
    temps_s = temps_s[mask_valid].reset_index(drop=True)
    
    dt_loc = pd.DatetimeIndex(dt_raw).tz_localize(
        "Europe/Athens",
        ambiguous="NaT",
        nonexistent="shift_forward"
    )
    
    mask_not_nat = ~pd.isna(dt_loc)
    dt_loc = dt_loc[mask_not_nat]
    temps_s = temps_s[mask_not_nat].reset_index(drop=True)
    
    dt_utc_naive = dt_loc.tz_convert("UTC").tz_localize(None)
    
    df = pd.DataFrame(
        {"temp_c": temps_s.to_list()},
        index=pd.DatetimeIndex(dt_utc_naive, name="datetime"),
    ).sort_index()
    
    if df.index.has_duplicates:
        df = df.groupby(level=0).mean()
        df.index.name = "datetime"  # Preserve after groupby
    
    df = df.resample(freq).interpolate(method="time")
    df.index.name = "datetime"  # Preserve after resample
    return df

async def fetch_mcp_price_http_for_opt(start: str, end: str, freq: str = "15min") -> pd.DataFrame:
    """Fetch MCP prices using the existing /mcp/{date_str} endpoint logic"""
    start_date = pd.to_datetime(start).date()
    end_date = pd.to_datetime(end).date()
    
    records = []
    current = start_date
    while current <= end_date:
        date_str = current.strftime("%Y-%m-%d")
        
        # Try DB first
        result = _load_mcp_from_db(current)
        
        # If not in DB, fetch from ENEX
        if not result:
            file_date_str = current.strftime("%Y%m%d")
            result = await fetch_mcp_data(file_date_str)
            
            # Store in DB if successful and DB is available
            if "error" not in result and SessionLocal_MCP is not None:
                upsert_mcp_day(current, result, source="live")
        
        # Extract MCP data
        if result and "error" not in result:
            mcp_data = result.get("mcp_data", [])
            for entry in mcp_data:
                records.append({
                    "datetime": entry.get("delivery_mtu"),
                    "mcp_price": (entry.get("mcp", 0.0) / 1000.0) if entry.get("mcp") else 0.0,
                })
        
        current += pd.Timedelta(days=1)
    
    if not records:
        # Return empty dataframe with proper datetime index
        empty_df = pd.DataFrame(columns=["mcp_price"])
        empty_df.index = pd.DatetimeIndex([], name="datetime")
        print(f"===== MCP FETCH: NO RECORDS for {start} to {end}")
        return empty_df
    
    print(f"===== MCP FETCH: {len(records)} records, sample prices: {[r['mcp_price'] for r in records[:5]]}")
    
    df = pd.DataFrame(records)
    df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
    df = df.dropna(subset=["datetime"]).sort_values("datetime")
    df = df.set_index("datetime")
    df.index = pd.to_datetime(df.index).tz_localize(None)
    df.index.name = "datetime"  # Preserve index name after tz_localize
    
    if df.index.has_duplicates:
        df = df.groupby(level=0).mean()
        df.index.name = "datetime"  # Preserve after groupby
    
    df = df.resample(freq).ffill()
    df.index.name = "datetime"  # Preserve after resample
    return df[["mcp_price"]]

def impute_missing_for_opt(df_in: pd.DataFrame, freq: str = "15min", seed: int = 13) -> pd.DataFrame:
    """Impute missing values in dataframe"""
    rng = np.random.default_rng(seed)
    df = df_in.copy()
    df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
    df = df.dropna(subset=["datetime"]).sort_values("datetime").reset_index(drop=True)
    
    reserved = {"datetime", "date", "slot", "temp_c", "mcp_price"}
    device_cols = [c for c in df.columns if c not in reserved]
    df[device_cols] = df[device_cols].apply(pd.to_numeric, errors="coerce")
    
    full_index = pd.date_range(df["datetime"].min(), df["datetime"].max(), freq=freq)
    df = df.set_index("datetime").reindex(full_index).rename_axis("datetime").reset_index()
    
    df["date"] = df["datetime"].dt.date
    df["slot"] = df["datetime"].dt.hour * 4 + (df["datetime"].dt.minute // 15)
    df = df[(df["slot"] >= 0) & (df["slot"] <= 95)].copy()
    
    all_dates = pd.Index(sorted(df["date"].unique()))
    
    for c in device_cols:
        nnz = df.groupby("date")[c].apply(lambda x: int(x.notna().sum()))
        donor_days = nnz[nnz == 96].index.to_numpy()
        missing_days = nnz[nnz == 0].index.to_numpy()
        
        if len(missing_days) > 0 and len(donor_days) > 0:
            for d in missing_days:
                donor = rng.choice(donor_days)
                miss = df[df["date"] == d][["slot"]].copy()
                miss_idx = miss.index
                donor_vals = df[df["date"] == donor].drop_duplicates("slot").set_index("slot")[c]
                df.loc[miss_idx, c] = miss["slot"].map(donor_vals).to_numpy()
        
        nnz_after = df.groupby("date")[c].apply(lambda x: int(x.notna().sum()))
        full_days_after = nnz_after[nnz_after == 96].index.to_numpy()
        base = df[df["date"].isin(full_days_after)] if len(full_days_after) > 0 else df
        slot_median = base.groupby("slot")[c].median()
        global_slot_median = df.groupby("slot")[c].median()
        slot_median = slot_median.fillna(global_slot_median).fillna(0.0)
        
        mask_nan = df[c].isna()
        if mask_nan.any():
            df.loc[mask_nan, c] = df.loc[mask_nan, "slot"].map(slot_median).to_numpy()
    
    df[device_cols] = df[device_cols].fillna(0.0)
    
    # Also impute temp_c and mcp_price if they have NaN values
    if "temp_c" in df.columns:
        if df["temp_c"].isna().any():
            # Forward fill, then backward fill, then use global median
            df["temp_c"] = df["temp_c"].fillna(method="ffill").fillna(method="bfill")
            if df["temp_c"].isna().any():
                df["temp_c"] = df["temp_c"].fillna(df["temp_c"].median()).fillna(15.0)  # Default 15°C
    
    if "mcp_price" in df.columns:
        if df["mcp_price"].isna().any():
            # Forward fill, then backward fill, then use global median
            df["mcp_price"] = df["mcp_price"].fillna(method="ffill").fillna(method="bfill")
            if df["mcp_price"].isna().any():
                df["mcp_price"] = df["mcp_price"].fillna(df["mcp_price"].median()).fillna(50.0)  # Default 50 €/MWh
    
    return df

# --- Optimization Core Functions ---

def prepare_service_df(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normalizes any source into optimizer-compatible dataframe format:
        datetime | customer columns | temp_c | ... | mcp_price
    """
    for col in ["datetime", "mcp_price", "temp_c"]:
        if col not in df.columns:
            raise ValueError(f"Missing required column: {col}")

    df = df.copy()
    df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
    df = df.dropna(subset=["datetime"]).sort_values("datetime").reset_index(drop=True)

    cols = list(df.columns)
    i_dt = cols.index("datetime")
    i_temp = cols.index("temp_c")
    if i_temp <= i_dt + 1:
        raise ValueError("No customer/load columns found between datetime and temp_c")

    cust_cols = cols[i_dt + 1:i_temp]
    for col in cust_cols + ["mcp_price", "temp_c"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Check for NaN values and provide detailed error message
    nan_check = df[cust_cols + ["mcp_price", "temp_c"]].isna()
    if nan_check.any().any():
        nan_cols = nan_check.any()
        nan_cols_list = nan_cols[nan_cols].index.tolist()
        nan_counts = {col: int(nan_check[col].sum()) for col in nan_cols_list}
        logging.error(f"NaN values found after imputation: {nan_counts}")
        logging.error(f"Date range: {df['datetime'].min()} to {df['datetime'].max()}")
        logging.error(f"Total rows: {len(df)}")
        # Instead of failing, let's fill remaining NaN with 0 for now
        df[cust_cols + ["mcp_price", "temp_c"]] = df[cust_cols + ["mcp_price", "temp_c"]].fillna(0.0)
        logging.warning(f"Filled {nan_counts} NaN values with 0.0")

    df["date"] = df["datetime"].dt.date
    counts = df.groupby("date").size()
    good_days = counts[counts == 96].index
    
    total_days = len(counts)
    filtered_days = len(good_days)
    logging.info(f"Date filtering: {total_days} unique dates found, {filtered_days} have complete 96 slots")
    
    if filtered_days == 0:
        logging.error(f"No complete days found! Slot counts per day: {counts.to_dict()}")
        raise ValueError(f"No complete 96-slot days found in training data. Days found: {total_days}, but none have 96 slots.")
    
    df = df[df["date"].isin(good_days)].sort_values("datetime").reset_index(drop=True)
    df["slot"] = df.groupby("date").cumcount().astype(int)
    return df

def get_customer_columns(df: pd.DataFrame) -> List[str]:
    cols = list(df.columns)
    i_dt = cols.index("datetime")
    i_temp = cols.index("temp_c")
    return cols[i_dt + 1:i_temp]

def parse_bid_steps(steps: str) -> List[Dict[str, float]]:
    if not steps:
        return []
    out: List[Dict[str, float]] = []
    for item in str(steps).split(";"):
        if not item.strip():
            continue
        q_str, p_str = item.split("@")
        out.append({"quantity_kwh": float(q_str), "price_eur_kwh": float(p_str)})
    return out

def build_day_plan(df_oper: pd.DataFrame, pairs_df: pd.DataFrame, target_date_str: str) -> pd.DataFrame:
    target_date = parse_date(target_date_str)
    day_df = df_oper.copy()
    if "date" not in day_df.columns:
        day_df["date"] = day_df["datetime"].dt.date
    if "slot" not in day_df.columns:
        day_df["slot"] = day_df.groupby("date").cumcount().astype(int)

    day_df = day_df[day_df["date"] == target_date].copy().sort_values("datetime")
    if len(day_df) != 96:
        raise ValueError(f"Target day {target_date_str} not available as complete day. Found {len(day_df)} rows.")

    plan = day_df[["datetime", "slot", "mcp_price", "temp_c"]].copy()
    plan["bids_steps"] = ""
    plan["bid_Q_total"] = 0.0
    plan["incentive_avg_pred"] = 0.0
    plan["offers_sent"] = 0
    plan["pct_zero_incentive"] = 0.0
    plan["target_clear"] = 0.0
    plan["t_low"] = -1

    pday = pairs_df[pairs_df["date"] == str(target_date)].copy()
    for _, row in pday.iterrows():
        tp = int(row["t_peak"])
        tl = int(row["t_low"])
        steps = str(row.get("bid_steps", "") or "")

        plan.loc[plan["slot"] == tp, "bids_steps"] = steps
        plan.loc[plan["slot"] == tp, "t_low"] = tl
        plan.loc[plan["slot"] == tp, "incentive_avg_pred"] = float(row.get("incentive_avg_pred", 0.0))
        plan.loc[plan["slot"] == tp, "offers_sent"] = int(row.get("offers_sent", 0))
        plan.loc[plan["slot"] == tp, "pct_zero_incentive"] = float(row.get("pct_zero_incentive", 0.0))
        plan.loc[plan["slot"] == tp, "target_clear"] = float(row.get("target_clear", 0.0))

        if steps.strip():
            qtot = 0.0
            for item in steps.split(";"):
                q_str, _ = item.split("@")
                qtot += float(q_str)
            plan.loc[plan["slot"] == tp, "bid_Q_total"] = qtot

    return plan

def train_model_artifact(
    df_train: pd.DataFrame,
    training_start: str,
    training_end: str,
    seed: int = 13,
    config: Optional[OptimizerConfig] = None,
) -> Dict[str, Any]:
    """
    Trains the learning brain once and returns a reusable model artifact.
    
    Calculates:
    - customer flexibility parameters from historical load
    - trained customer incentive bandits
    - trained aggregator target-clearing bandit
    - customer shift-noise estimators
    - historical price buffer
    """
    cfg = config or OptimizerConfig()
    rng = np.random.default_rng(seed)
    random.seed(seed)

    df_train = prepare_service_df(df_train)
    cust_cols = get_customer_columns(df_train)
    n_cust = len(cust_cols)

    train_days = list(sorted(df_train["date"].unique()))
    if not train_days:
        raise ValueError("No complete training days available")

    n_days = len(train_days)
    logging.info(f"Training model: {n_days} training days found from {train_days[0]} to {train_days[-1]}")
    
    Y = df_train[cust_cols].to_numpy(dtype=float).reshape(n_days, 96, n_cust)
    Y = np.where(np.isfinite(Y), Y, np.nan)
    Y = np.where(Y < 0, 0.0, Y)
    
    # Diagnostic logging for data quality
    y_stats = {
        "min": float(np.nanmin(Y)),
        "max": float(np.nanmax(Y)),
        "mean": float(np.nanmean(Y)),
        "median": float(np.nanmedian(Y)),
        "nan_pct": float(100 * np.isnan(Y).sum() / Y.size)
    }
    logging.info(f"Training data stats: {y_stats}")
    
    if y_stats["max"] < 0.001:
        logging.error("Training data appears to be all zeros or near-zero!")
    if y_stats["nan_pct"] > 50:
        logging.warning(f"Training data has {y_stats['nan_pct']:.1f}% NaN values")

    # Customer parameter estimation
    eve_idx = np.arange(17 * 4, 23 * 4)
    daily_total = np.nansum(Y, axis=1)
    eve_total = np.nansum(Y[:, eve_idx, :], axis=1)

    dows = np.array([pd.Timestamp(d).weekday() for d in train_days])
    is_weekend = np.isin(dows, [5, 6])

    eve_slot_iqr = iqr(Y[:, eve_idx, :], axis=0)
    eve_slot_med = np.nanmedian(Y[:, eve_idx, :], axis=0)
    var_proxy = np.nanmedian(eve_slot_iqr / (eve_slot_med + 1e-6), axis=0)
    var_proxy = np.clip(var_proxy, 0.0, 3.0)
    var01 = var_proxy / (var_proxy + 1.0)

    eve_share = np.nanmedian(eve_total / (daily_total + 1e-9), axis=0)
    eve_share = np.clip(eve_share, 0.0, 1.0)

    wk_eve = np.nanmedian(eve_total[is_weekend, :], axis=0) if np.any(is_weekend) else np.nanmedian(eve_total, axis=0)
    wd_eve = np.nanmedian(eve_total[~is_weekend, :], axis=0) if np.any(~is_weekend) else np.nanmedian(eve_total, axis=0)
    weekend_mult = np.clip((wk_eve + 1e-6) / (wd_eve + 1e-6), 1.0, 1.35)

    base_daily = np.nanmedian(daily_total, axis=0)
    finite_base = base_daily[np.isfinite(base_daily)]
    fallback_base = np.nanmedian(finite_base) if len(finite_base) else 1.0
    base_daily = np.where(np.isfinite(base_daily), base_daily, fallback_base)

    flex_day = 0.25 * base_daily * (0.6 + 1.4 * eve_share) * (0.4 + 1.2 * var01)
    flex_day = np.clip(flex_day, 0.15, 0.20 * base_daily)

    sensitivity = np.clip(0.6 + 2.0 * (0.55 * var01 + 0.45 * eve_share), 0.5, 3.0)
    curvature = np.clip(0.9 - 0.35 * var01, 0.45, 1.0)
    eve_bias = np.clip(0.05 + 0.30 * np.clip((eve_share - 0.15) / 0.45, 0.0, 1.0), 0.05, 0.35)

    eve_slot_std = np.nanmedian(np.nanstd(Y[:, eve_idx, :], axis=0), axis=0)
    noise_rel = np.clip((eve_slot_std / (np.nanmedian(Y[:, eve_idx, :], axis=(0, 1)) + 1e-6)), 0.10, 0.60)

    customers = [
        DataDrivenCustomer(flex_day[i], sensitivity[i], curvature[i], eve_bias[i], weekend_mult[i], noise_rel[i])
        for i in range(n_cust)
    ]
    
    # Log customer parameter stats
    flex_stats = {
        "min": float(np.min(flex_day)),
        "max": float(np.max(flex_day)),
        "mean": float(np.mean(flex_day)),
        "median": float(np.median(flex_day))
    }
    logging.info(f"Customer flexibility (flex_day) stats: {flex_stats}")
    
    if flex_stats["max"] < 0.01:
        logging.warning("All customers have very low flexibility (<0.01 kWh) - may indicate data issues")

    # Model state
    cust_bandits = [LinTS(cfg.incentives, d=cfg.d_feat, v=0.4, l2=1.0) for _ in range(n_cust)]
    agg_bandit = LinTS(cfg.agg_targets, d=cfg.d_feat, v=0.5, l2=1.0)
    cust_shift_noise = [[OnlineVar() for _ in range(len(cfg.incentives))] for _ in range(n_cust)]

    day_to_idx = {d: i for i, d in enumerate(train_days)}

    def eps_schedule(day_index: int) -> float:
        return max(cfg.eps_min, cfg.eps0 * math.exp(-day_index / cfg.eps_tau))

    def mtu_cap_hist(day, tp: int, ci: int) -> float:
        day_idx = day_to_idx.get(day)
        if day_idx is None:
            return 0.0
        load = float(Y[day_idx, tp, ci])
        if (not np.isfinite(load)) or (load < cfg.min_load_mtu):
            return 0.0
        return cfg.max_downshift_frac_per_mtu * load

    def build_forecast_quantiles(past_actual_prices: List[np.ndarray], base_sigma: float = 0.006, K: int = 7):
        if len(past_actual_prices) == 0:
            # Initialize with slot-wise means from training data
            if "mcp_price" in df_train.columns and "slot" in df_train.columns:
                mu = df_train.groupby("slot")["mcp_price"].mean().reindex(range(96), fill_value=df_train["mcp_price"].mean()).values
                sigma = df_train.groupby("slot")["mcp_price"].std().reindex(range(96), fill_value=base_sigma).fillna(base_sigma).values
                sigma = np.maximum(sigma, base_sigma)
            else:
                mu = np.ones(96) * df_train["mcp_price"].mean()
                sigma = np.ones(96) * 0.01
        else:
            last_K = past_actual_prices[-min(K, len(past_actual_prices)):]
            stack = np.vstack(last_K)
            mu = np.nanmean(stack, axis=0)
            sigma = np.nanstd(stack, axis=0)
            sigma = np.maximum(sigma, base_sigma)
        qdict = {}
        zgrid = np.random.normal(0, 1, 20000)
        for q in [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9]:
            z = float(np.quantile(zgrid, q))
            qdict[q] = mu + z * sigma
        return mu, qdict, sigma

    def expected_shift(ci: int, a_idx: int, x: np.ndarray) -> float:
        Ainv = np.linalg.inv(cust_bandits[ci].A[a_idx])
        mu = Ainv @ cust_bandits[ci].b[a_idx]
        m = max(0.0, float(mu @ x))
        return min(m, customers[ci].flex_day)

    def ts_sample_shift(bandit: LinTS, a_idx: int, x: np.ndarray) -> float:
        Ainv = np.linalg.inv(bandit.A[a_idx])
        mu = Ainv @ bandit.b[a_idx]
        theta = rng.multivariate_normal(mu, (bandit.v ** 2) * Ainv)
        return max(0.0, float(theta @ x))

    def select_target_clear(x: np.ndarray, eps: float) -> Tuple[float, int]:
        if rng.random() < eps:
            k = int(rng.integers(0, len(cfg.agg_targets)))
            return cfg.agg_targets[k], k
        scores = []
        for k in range(len(cfg.agg_targets)):
            Ainv = np.linalg.inv(agg_bandit.A[k])
            mu = Ainv @ agg_bandit.b[k]
            theta = rng.multivariate_normal(mu, (agg_bandit.v ** 2) * Ainv)
            scores.append(theta @ x)
        k = int(np.argmax(scores))
        return cfg.agg_targets[k], k

    def select_incentive(ci: int, x: np.ndarray, spread_fore: float, p_clear_hat: float, eps: float) -> Tuple[float, int]:
        if rng.random() < eps:
            a_idx = int(rng.integers(0, len(cfg.incentives)))
            return cfg.incentives[a_idx], a_idx
        best_score = -1e18
        best_a_idx = 0
        for a_idx, a in enumerate(cfg.incentives):
            s_hat = ts_sample_shift(cust_bandits[ci], a_idx, x)
            s_hat = min(s_hat, customers[ci].flex_day)
            unit_margin = spread_fore * p_clear_hat - a
            score = s_hat * unit_margin
            if score > best_score:
                best_score = score
                best_a_idx = a_idx
        return cfg.incentives[best_a_idx], best_a_idx

    def sample_delivered_Q(assignments, x, day, tp):
        Q = 0.0
        for _, lst in assignments.items():
            for (ci, a_idx) in lst:
                m = expected_shift(ci, a_idx, x)
                s = cust_shift_noise[ci][a_idx].std(floor=0.005)
                q = max(0.0, rng.normal(m, s))
                q = min(q, customers[ci].flex_day)
                q = min(q, mtu_cap_hist(day, tp, ci))
                Q += q
        return Q

    def choose_steps_cvar_joint(q_peak, q_low, Q_total_pred, incentive_avg, assignments, x, day, tp, spread_z, target_clear):
        if cfg.steps_per_curve <= 0 or Q_total_pred <= 1e-6:
            return []
        if spread_z < 0.30:
            max_steps = 1
        elif spread_z < 0.80:
            max_steps = 2
        elif spread_z < 1.50:
            max_steps = 3
        else:
            max_steps = cfg.steps_per_curve

        mu_p, mu_l = q_peak[0.5], q_low[0.5]
        sig_p = max(0.003, (q_peak[0.9] - q_peak[0.1]) / (2 * 1.2816))
        sig_l = max(0.003, (q_low[0.9] - q_low[0.1]) / (2 * 1.2816))
        zgrid = np.random.normal(0, 1, 100000)

        def ppf(p):
            return float(np.quantile(zgrid, p))

        p_targets = np.array([target_clear + 0.15, target_clear + 0.05, target_clear - 0.05, target_clear - 0.15, target_clear - 0.25])
        p_targets = np.clip(p_targets, 0.15, 0.90)[:max_steps]
        cand_bids = [mu_p + sig_p * ppf(1.0 - p) for p in p_targets]

        p_peak_s = rng.normal(mu_p, sig_p, size=cfg.mc_samples)
        p_low_s = rng.normal(mu_l, sig_l, size=cfg.mc_samples)
        spread_s = np.maximum(0.0, p_peak_s - p_low_s)
        Q_deliv_s = np.array([sample_delivered_Q(assignments, x, day, tp) for _ in range(cfg.mc_samples)])

        best_cvar = -1e18
        best_n = 0
        for n in range(1, max_steps + 1):
            q_chunk = Q_total_pred / n
            Q_cleared = np.zeros(cfg.mc_samples)
            for i in range(n):
                Q_cleared += q_chunk * (p_peak_s > cand_bids[i])
            Q_exec = np.minimum(Q_deliv_s, Q_cleared)
            under = np.maximum(0.0, Q_cleared - Q_deliv_s)
            profit_s = (spread_s - incentive_avg) * Q_exec - cfg.penalty_under * under
            cvar = cvar_of_profits(profit_s, cfg.alpha_cvar)
            if cvar > best_cvar:
                best_cvar = cvar
                best_n = n
        if best_n > 0:
            q_chunk = Q_total_pred / best_n
            return [(q_chunk, cand_bids[i]) for i in range(best_n)]
        return []

    # Historical training loop
    past_actual_prices: List[np.ndarray] = []
    train_metrics: List[Dict[str, Any]] = []

    for di, day in enumerate(train_days):
        day_df = df_train[df_train["date"] == day].copy()
        actual = day_df["mcp_price"].to_numpy(float)
        temp = day_df["temp_c"].to_numpy(float)
        if np.isnan(temp).any():
            fill_val = np.nanmean(temp) if np.isfinite(temp).any() else 15.0
            temp = np.where(np.isfinite(temp), temp, fill_val)

        mu, qfore, _ = build_forecast_quantiles(past_actual_prices, base_sigma=0.006, K=7)
        peak_idx = list(np.argsort(mu)[-cfg.n_peak:])
        low_idx = list(np.argsort(mu)[:cfg.n_low])
        peak_idx.sort()
        low_idx.sort()

        pairs_scored = []
        for tp, tl in zip(reversed(peak_idx), low_idx):
            spread_fore_med = float(qfore[0.5][tp] - qfore[0.5][tl])
            pairs_scored.append((tp, tl, spread_fore_med))
        pairs_scored.sort(key=lambda t: t[2], reverse=True)
        pairs_scored = pairs_scored[: min(cfg.max_steps_per_day, len(pairs_scored))]

        eps_base = eps_schedule(di)
        offers_today = np.zeros(n_cust, dtype=int)
        daily_profit = 0.0
        daily_Q_pred = 0.0

        hist_spreads = [mu[tp] - mu[tl] for tp, tl, _ in pairs_scored]
        m_spread = float(np.mean(hist_spreads)) if hist_spreads else 0.0
        s_spread = float(np.std(hist_spreads)) + 1e-6
        m_temp = float(np.mean(temp))
        s_temp = float(np.std(temp)) + 1e-6
        
        if di == 0:
            print(f"===== DAY 0 DEBUG: {len(pairs_scored)} pairs, hist_spreads sample: {hist_spreads[:3] if len(hist_spreads) > 0 else 'EMPTY'}")

        for tp, tl, _ in pairs_scored:
            dow = pd.Timestamp(day).weekday()
            hour_peak = (tp * 15) / 60.0
            spread_mu = mu[tp] - mu[tl]
            z = (spread_mu - m_spread) / s_spread
            hs, hc = cyc_feat(hour_peak, 24.0)
            ds, dc = cyc_feat(dow, 7.0)
            zt = (temp[tp] - m_temp) / s_temp
            x = np.array([1.0, z, z * z, hs, hc, ds, dc, zt], float)

            eps_target = max(cfg.eps_min, eps_base * 0.5)
            eps_incent = max(cfg.eps_min, eps_base * (0.5 if z > 1.0 else 1.0))
            target_clear, target_idx = select_target_clear(x, eps=eps_target)
            p_clear_hat = float(target_clear)
            spread_fore = max(0.0, float(qfore[0.5][tp] - qfore[0.5][tl]))

            assignments: Dict[float, List[Tuple[int, int]]] = {}
            if spread_fore < cfg.low_spread_stop:
                a0_idx = list(cfg.incentives).index(0.00)
                for ci in range(n_cust):
                    assignments.setdefault(0.00, []).append((ci, a0_idx))
                if di == 0:
                    logging.info(f"Day 0: ALL customers assigned €0.00 incentive because spread_fore ({spread_fore:.4f}) < low_spread_stop ({cfg.low_spread_stop:.4f})")
            else:
                for ci in range(n_cust):
                    if offers_today[ci] >= cfg.max_offers_per_day_per_customer:
                        a, a_idx = 0.00, list(cfg.incentives).index(0.00)
                    else:
                        a, a_idx = select_incentive(ci, x, spread_fore, p_clear_hat, eps_incent)
                        if di < cfg.warmup_days:
                            if rng.random() < cfg.warmup_p_force_nonzero and a <= 1e-12:
                                a_idx = cfg.warmup_min_nonzero_arm
                                a = cfg.incentives[a_idx]
                            # During warmup, allow exploration even if unprofitable
                        else:
                            s_mean = min(expected_shift(ci, a_idx, x), mtu_cap_hist(day, tp, ci))
                            if s_mean * (spread_fore * p_clear_hat - a) <= 0.0:
                                a, a_idx = 0.00, list(cfg.incentives).index(0.00)
                    assignments.setdefault(a, []).append((ci, a_idx))
                    if a > 1e-12:
                        offers_today[ci] += 1

            Q_total_pred = 0.0
            cost_total_pred = 0.0
            for a, lst in assignments.items():
                for (ci, a_idx) in lst:
                    s = min(expected_shift(ci, a_idx, x), mtu_cap_hist(day, tp, ci))
                    Q_total_pred += s
                    cost_total_pred += a * s
            incentive_avg = (cost_total_pred / Q_total_pred) if Q_total_pred > 1e-9 else 0.0

            q_peak = {q: float(qfore[q][tp]) for q in [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9]}
            q_low = {q: float(qfore[q][tl]) for q in [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9]}
            steps = choose_steps_cvar_joint(q_peak, q_low, Q_total_pred, incentive_avg, assignments, x, day, tp, z, target_clear)
            if not steps and spread_fore >= cfg.low_spread_stop and Q_total_pred > 1e-9:
                steps = [(float(max(0.0, cfg.fallback_q_frac * Q_total_pred)), float(q_peak[cfg.fallback_bid_q]))]

            realized_shifts = np.zeros(n_cust, float)
            inc_cost_total = 0.0
            total_updates = 0
            sample_updates = []
            for a, lst in assignments.items():
                for (ci, a_idx) in lst:
                    shift_i = customers[ci].exp_shift(a, hour_peak, dow) * (0.8 + 0.4 * rng.random())
                    shift_i = min(shift_i, mtu_cap_hist(day, tp, ci))
                    realized_shifts[ci] += shift_i
                    
                    # Log first few updates
                    if di == 0 and len(sample_updates) < 3:
                        sample_updates.append((ci, a_idx, shift_i, np.linalg.norm(x)))
                    
                    cust_bandits[ci].update(a_idx, x, shift_i)
                    pred_mean = expected_shift(ci, a_idx, x)
                    cust_shift_noise[ci][a_idx].update(shift_i - pred_mean)
                    inc_cost_total += a * shift_i
                    if shift_i > 0.001:
                        total_updates += 1
            
            # Log first day's activity
            if di == 0:
                print(f"===== DAY 0 SHIFTS: Q_realized={realized_shifts.sum():.4f}, non-zero shifts={total_updates}, inc_cost={inc_cost_total:.4f}")
                if sample_updates:
                    print(f"===== SAMPLE UPDATES: {[(f'ci={ci}, a_idx={a_idx}, shift={s:.4f}, x_norm={xn:.4f}') for ci, a_idx, s, xn in sample_updates]}")
                    # Check if bandits were updated
                    bandit_norms_after = [np.linalg.norm(cust_bandits[ci].b[a_idx]) for ci, a_idx, _, _ in sample_updates]
                    print(f"===== BANDIT b NORMS AFTER UPDATE: {bandit_norms_after}")
                logging.info(f"Day 0 sample: Q_realized={realized_shifts.sum():.4f}, non-zero shifts={total_updates}, incentive_avg={incentive_avg:.4f}")

            Q_realized = float(realized_shifts.sum())
            p_peak = float(actual[tp])
            p_low = float(actual[tl])
            spread_real = max(0.0, p_peak - p_low)
            Q_cleared = 0.0
            steps_sorted = sorted(steps, key=lambda t: t[1]) if steps else []
            for qk, bk in steps_sorted:
                if p_peak >= bk:
                    Q_cleared += float(qk)
            Q_exec = min(Q_realized, Q_cleared)
            exec_frac = (Q_exec / Q_realized) if Q_realized > 1e-9 else 0.0
            revenue = spread_real * Q_exec
            inc_cost_exec = inc_cost_total * exec_frac
            under_delivery = max(0.0, Q_cleared - Q_realized)
            penalty = cfg.penalty_under * under_delivery
            profit_pair = revenue - inc_cost_exec - penalty
            agg_bandit.update(target_idx, x, profit_pair)
            daily_profit += profit_pair
            daily_Q_pred += Q_total_pred

        past_actual_prices.append(actual)
        for b in cust_bandits:
            b.v = max(0.25, b.v * 0.995)
        agg_bandit.v = max(0.25, agg_bandit.v * 0.997)
        train_metrics.append({"date": str(day), "profit": float(daily_profit), "Q_pred_sum": float(daily_Q_pred)})

    # Log training completion stats
    total_bandit_norm = sum(sum(np.linalg.norm(bandit.b[k]) for k in range(bandit.K)) for bandit in cust_bandits)
    avg_daily_profit = np.mean([m["profit"] for m in train_metrics])
    avg_daily_Q = np.mean([m["Q_pred_sum"] for m in train_metrics])
    
    print(f"===== TRAINING COMPLETE: total_bandit_norm={total_bandit_norm:.4f}, avg_Q={avg_daily_Q:.4f}, avg_profit={avg_daily_profit:.2f}")
    print(f"===== BANDIT SAMPLE: b norms for first customer across all actions: {[np.linalg.norm(cust_bandits[0].b[k]) for k in range(cust_bandits[0].K)]}") 
    
    logging.info(f"Training completed: {n_days} days processed, {len(train_metrics)} metrics recorded")
    logging.info(f"Average daily profit: {avg_daily_profit:.2f}, Average daily Q: {avg_daily_Q:.4f}")
    logging.info(f"Bandit training indicator (sum of b[0] norms): {total_bandit_norm:.4f}")
    
    if total_bandit_norm < 0.1:
        logging.error(f"Bandits are UNTRAINED! Total b norm: {total_bandit_norm:.4f}")
        logging.error(f"This usually means: (1) Customer flexibility is too low, (2) No price spreads to exploit, (3) Data is all zeros")
        logging.error(f"Check: avg_daily_Q={avg_daily_Q:.4f}, flex_day stats={flex_stats}")
    
    model_artifact = {
        "model_id": f"model-{uuid.uuid4().hex[:8]}",
        "created_at": utc_now(),
        "training_start": training_start,
        "training_end": training_end,
        "seed": seed,
        "customer_cols": cust_cols,
        "n_customers": n_cust,
        "config": cfg,
        "customers": customers,
        "cust_bandits": cust_bandits,
        "agg_bandit": agg_bandit,
        "cust_shift_noise": cust_shift_noise,
        "past_actual_prices": past_actual_prices,
        "train_metrics_df": pd.DataFrame(train_metrics),
    }
    return model_artifact

def run_operational_optimization(
    df_oper: pd.DataFrame,
    model: Dict[str, Any],
    target_date_str: str,
    seed: int = 13,
) -> Dict[str, Any]:
    """
    Uses an already-trained model to produce operational outputs for one target day.
    
    Calculates:
    - day-level bid plan
    - pair log with bid steps
    - customer-level dispatch plan
    - customer offers
    - operational metrics
    """
    print(f"===== RUN_OPERATIONAL_OPTIMIZATION START: date={target_date_str}, df_shape={df_oper.shape}")
    rng = np.random.default_rng(seed)
    cfg: OptimizerConfig = model["config"]
    customers: List[DataDrivenCustomer] = model["customers"]
    cust_bandits: List[LinTS] = model["cust_bandits"]
    agg_bandit: LinTS = model["agg_bandit"]
    cust_shift_noise: List[List[OnlineVar]] = model["cust_shift_noise"]
    past_actual_prices: List[np.ndarray] = model["past_actual_prices"]
    cust_cols: List[str] = model["customer_cols"]
    
    # Check if bandits have been trained (b vectors should be non-zero after training)
    total_updates = sum(sum(np.linalg.norm(bandit.b[k]) for k in range(bandit.K)) for bandit in cust_bandits)
    print(f"===== BANDIT CHECK: total_updates={total_updates:.4f}, num_bandits={len(cust_bandits)}")
    
    if total_updates < 1e-6:
        logging.warning("Bandits appear UNTRAINED! All b vectors are near zero. Model may need retraining with historical data.")

    df_oper = prepare_service_df(df_oper)
    if get_customer_columns(df_oper) != cust_cols:
        raise ValueError("Operational dataframe customer columns do not match active model")

    target_date = parse_date(target_date_str)
    day_df = df_oper[df_oper["date"] == target_date].copy().sort_values("datetime")
    if len(day_df) != 96:
        raise ValueError("Operational dataframe must contain exactly one complete 96-slot target day")

    load_forecast_day = day_df[cust_cols].to_numpy(dtype=float)
    price_forecast_day = day_df["mcp_price"].to_numpy(dtype=float)
    temp = day_df["temp_c"].to_numpy(dtype=float)
    n_cust = len(cust_cols)

    def mtu_cap_oper(tp: int, ci: int) -> float:
        load = float(load_forecast_day[tp, ci])
        if (not np.isfinite(load)) or (load < cfg.min_load_mtu):
            return 0.0
        return cfg.max_downshift_frac_per_mtu * load

    def expected_shift(ci: int, a_idx: int, x: np.ndarray) -> float:
        Ainv = np.linalg.inv(cust_bandits[ci].A[a_idx])
        mu = Ainv @ cust_bandits[ci].b[a_idx]
        m = max(0.0, float(mu @ x))
        return min(m, customers[ci].flex_day)

    def ts_sample_shift(bandit: LinTS, a_idx: int, x: np.ndarray) -> float:
        Ainv = np.linalg.inv(bandit.A[a_idx])
        mu = Ainv @ bandit.b[a_idx]
        theta = rng.multivariate_normal(mu, (bandit.v ** 2) * Ainv)
        return max(0.0, float(theta @ x))

    def select_target_clear(x: np.ndarray) -> Tuple[float, int]:
        scores = []
        for k in range(len(cfg.agg_targets)):
            Ainv = np.linalg.inv(agg_bandit.A[k])
            mu = Ainv @ agg_bandit.b[k]
            theta = rng.multivariate_normal(mu, (agg_bandit.v ** 2) * Ainv)
            scores.append(theta @ x)
        k = int(np.argmax(scores))
        return cfg.agg_targets[k], k

    def select_incentive(ci: int, x: np.ndarray, spread_fore: float, p_clear_hat: float) -> Tuple[float, int]:
        best_score = -1e18
        best_a_idx = 0
        for a_idx, a in enumerate(cfg.incentives):
            s_hat = ts_sample_shift(cust_bandits[ci], a_idx, x)
            s_hat = min(s_hat, customers[ci].flex_day)
            unit_margin = spread_fore * p_clear_hat - a
            score = s_hat * unit_margin
            if score > best_score:
                best_score = score
                best_a_idx = a_idx
        return cfg.incentives[best_a_idx], best_a_idx

    def build_forecast_quantiles_around_operational_price():
        if len(past_actual_prices) == 0:
            sigma = np.ones(96) * 0.01
        else:
            stack = np.vstack(past_actual_prices[-min(7, len(past_actual_prices)):])
            sigma = np.maximum(np.nanstd(stack, axis=0), 0.006)
        qdict = {}
        zgrid = np.random.normal(0, 1, 20000)
        for q in [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9]:
            z = float(np.quantile(zgrid, q))
            qdict[q] = price_forecast_day + z * sigma
        return price_forecast_day, qdict

    def sample_delivered_Q(assignments, x, tp):
        Q = 0.0
        for _, lst in assignments.items():
            for (ci, a_idx) in lst:
                m = expected_shift(ci, a_idx, x)
                s = cust_shift_noise[ci][a_idx].std(floor=0.005)
                q = max(0.0, rng.normal(m, s))
                q = min(q, customers[ci].flex_day)
                q = min(q, mtu_cap_oper(tp, ci))
                Q += q
        return Q

    def choose_steps_cvar_joint(q_peak, q_low, Q_total_pred, incentive_avg, assignments, x, tp, spread_z, target_clear):
        if cfg.steps_per_curve <= 0 or Q_total_pred <= 1e-6:
            return []
        if spread_z < 0.30:
            max_steps = 1
        elif spread_z < 0.80:
            max_steps = 2
        elif spread_z < 1.50:
            max_steps = 3
        else:
            max_steps = cfg.steps_per_curve

        mu_p, mu_l = q_peak[0.5], q_low[0.5]
        sig_p = max(0.003, (q_peak[0.9] - q_peak[0.1]) / (2 * 1.2816))
        sig_l = max(0.003, (q_low[0.9] - q_low[0.1]) / (2 * 1.2816))
        zgrid = np.random.normal(0, 1, 100000)

        def ppf(p):
            return float(np.quantile(zgrid, p))

        p_targets = np.array([target_clear + 0.15, target_clear + 0.05, target_clear - 0.05, target_clear - 0.15, target_clear - 0.25])
        p_targets = np.clip(p_targets, 0.15, 0.90)[:max_steps]
        cand_bids = [mu_p + sig_p * ppf(1.0 - p) for p in p_targets]
        p_peak_s = rng.normal(mu_p, sig_p, size=cfg.mc_samples)
        p_low_s = rng.normal(mu_l, sig_l, size=cfg.mc_samples)
        spread_s = np.maximum(0.0, p_peak_s - p_low_s)
        Q_deliv_s = np.array([sample_delivered_Q(assignments, x, tp) for _ in range(cfg.mc_samples)])

        best_cvar = -1e18
        best_n = 0
        for n in range(1, max_steps + 1):
            q_chunk = Q_total_pred / n
            Q_cleared = np.zeros(cfg.mc_samples)
            for i in range(n):
                Q_cleared += q_chunk * (p_peak_s > cand_bids[i])
            Q_exec = np.minimum(Q_deliv_s, Q_cleared)
            under = np.maximum(0.0, Q_cleared - Q_deliv_s)
            profit_s = (spread_s - incentive_avg) * Q_exec - cfg.penalty_under * under
            cvar = cvar_of_profits(profit_s, cfg.alpha_cvar)
            if cvar > best_cvar:
                best_cvar = cvar
                best_n = n
        if best_n > 0:
            q_chunk = Q_total_pred / best_n
            return [(q_chunk, cand_bids[i]) for i in range(best_n)]
        return []

    mu, qfore = build_forecast_quantiles_around_operational_price()
    peak_idx = list(np.argsort(mu)[-cfg.n_peak:])
    low_idx = list(np.argsort(mu)[:cfg.n_low])
    peak_idx.sort()
    low_idx.sort()

    pairs_scored = []
    for tp, tl in zip(reversed(peak_idx), low_idx):
        spread_fore = float(qfore[0.5][tp] - qfore[0.5][tl])
        pairs_scored.append((tp, tl, spread_fore))
    pairs_scored.sort(key=lambda t: t[2], reverse=True)
    pairs_scored = pairs_scored[: min(cfg.max_steps_per_day, len(pairs_scored))]

    print(f"===== PAIRS FOUND: {len(pairs_scored)} pairs, max_steps_per_day={cfg.max_steps_per_day}")
    if pairs_scored:
        print(f"===== PAIR SAMPLES: {pairs_scored[:3]}")
    
    offers_today = np.zeros(n_cust, dtype=int)
    pair_log: List[Dict[str, Any]] = []
    dispatch_log: List[Dict[str, Any]] = []
    offer_log: List[Dict[str, Any]] = []

    hist_spreads = [mu[tp] - mu[tl] for tp, tl, _ in pairs_scored]
    m_spread = float(np.mean(hist_spreads)) if hist_spreads else 0.0
    s_spread = float(np.std(hist_spreads)) + 1e-6
    m_temp = float(np.mean(temp))
    s_temp = float(np.std(temp)) + 1e-6

    daily_Q_pred = 0.0
    mean_incent = []

    for tp, tl, _ in pairs_scored:
        dow = pd.Timestamp(target_date).weekday()
        hour_peak = (tp * 15) / 60.0
        spread_mu = mu[tp] - mu[tl]
        z = (spread_mu - m_spread) / s_spread
        hs, hc = cyc_feat(hour_peak, 24.0)
        ds, dc = cyc_feat(dow, 7.0)
        zt = (temp[tp] - m_temp) / s_temp
        x = np.array([1.0, z, z * z, hs, hc, ds, dc, zt], float)

        target_clear, _ = select_target_clear(x)
        p_clear_hat = float(target_clear)
        spread_fore = max(0.0, float(qfore[0.5][tp] - qfore[0.5][tl]))

        assignments: Dict[float, List[Tuple[int, int]]] = {}
        chosen_incentives: List[float] = []

        if spread_fore < cfg.low_spread_stop:
            a0_idx = list(cfg.incentives).index(0.00)
            for ci in range(n_cust):
                assignments.setdefault(0.00, []).append((ci, a0_idx))
                chosen_incentives.append(0.00)
        else:
            for ci in range(n_cust):
                if offers_today[ci] >= cfg.max_offers_per_day_per_customer:
                    a, a_idx = 0.00, list(cfg.incentives).index(0.00)
                else:
                    a, a_idx = select_incentive(ci, x, spread_fore, p_clear_hat)
                    if min(expected_shift(ci, a_idx, x), mtu_cap_oper(tp, ci)) <= 1e-9:
                        a, a_idx = 0.00, list(cfg.incentives).index(0.00)
                # Trust Thompson Sampling - it already optimizes profit via unit_margin
                assignments.setdefault(a, []).append((ci, a_idx))
                chosen_incentives.append(a)
                offer_log.append({"date": str(target_date), "t_peak": int(tp), "customer": cust_cols[ci], "incentive": float(a)})
                if a > 1e-12:
                    offers_today[ci] += 1

        mean_incent.append(float(np.mean(chosen_incentives)) if chosen_incentives else 0.0)

        Q_total_pred = 0.0
        cost_total_pred = 0.0
        for a, lst in assignments.items():
            for (ci, a_idx) in lst:
                s = min(expected_shift(ci, a_idx, x), mtu_cap_oper(tp, ci))
                Q_total_pred += s
                cost_total_pred += a * s
                dispatch_log.append({
                    "date": str(target_date),
                    "customer": cust_cols[ci],
                    "t_low": int(tl),
                    "t_peak": int(tp),
                    "from_slot": int(tl),
                    "to_slot": int(tp),
                    "incentive": float(a),
                    "pred_shift_kwh": float(s),
                })

        incentive_avg = (cost_total_pred / Q_total_pred) if Q_total_pred > 1e-9 else 0.0
        q_peak = {q: float(qfore[q][tp]) for q in [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9]}
        q_low = {q: float(qfore[q][tl]) for q in [0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9]}
        
        print(f"===== PAIR tp={tp}, tl={tl}: spread={spread_fore:.4f}, Q_pred={Q_total_pred:.6f}, incentive_avg={incentive_avg:.4f}")
        
        steps = choose_steps_cvar_joint(q_peak, q_low, Q_total_pred, incentive_avg, assignments, x, tp, z, target_clear)
        if not steps and spread_fore >= cfg.low_spread_stop and Q_total_pred > 1e-9:
            steps = [(float(max(0.0, cfg.fallback_q_frac * Q_total_pred)), float(q_peak[cfg.fallback_bid_q]))]
            logging.info(f"Using fallback bid: {steps}")
        elif not steps:
            logging.info(f"No bids generated: spread_fore={spread_fore:.4f} < {cfg.low_spread_stop} or Q_total_pred={Q_total_pred:.6f} <= 1e-9")
        
        steps_sorted = sorted(steps, key=lambda t: t[1]) if steps else []
        daily_Q_pred += Q_total_pred
        steps_txt = ";".join([f"{float(qk):.6f}@{float(bk):.6f}" for qk, bk in steps_sorted]) if steps_sorted else ""

        pair_log.append({
            "date": str(target_date),
            "t_peak": int(tp),
            "t_low": int(tl),
            "hour_peak": float(hour_peak),
            "dow": int(dow),
            "spread_fore_med": float(spread_fore),
            "target_clear": float(target_clear),
            "incentive_avg_pred": float(incentive_avg),
            "offers_sent": int(sum(1 for a in chosen_incentives if a > 1e-12)),
            "pct_zero_incentive": float(np.mean([1.0 if a <= 1e-12 else 0.0 for a in chosen_incentives])),
            "Q_pred": float(Q_total_pred),
            "n_steps": int(len(steps_sorted)),
            "bid_steps": steps_txt,
        })

    pairs_df = pd.DataFrame(pair_log)
    dispatch_df = pd.DataFrame(dispatch_log)
    offers_df = pd.DataFrame(offer_log)
    plan_df = build_day_plan(day_df, pairs_df, target_date_str)

    return {
        "pairs_df": pairs_df,
        "dispatch_df": dispatch_df,
        "offers_df": offers_df,
        "plan_df": plan_df,
    }

# =============================================================================
# MARKET DATA ENDPOINTS (MCP, Load Forecast, Energy Balance)
# =============================================================================

# --- MCP (Market Clearing Price) Endpoints ---

def _load_mcp_from_db(trade_date: date) -> Optional[dict]:
    """Return stored MCP data for a date, or None if not in DB."""
    if SessionLocal_MCP is None:
        return None
    
    with SessionLocal_MCP() as session:
        rows = session.execute(
            text(
                "SELECT sort, delivery_mtu, mcp, periods_per_day, delivery_duration_minutes "
                "FROM mcp_prices WHERE trade_date = :d ORDER BY sort"
            ),
            {"d": trade_date},
        ).fetchall()

    if not rows:
        return None

    return {
        "periods_per_day": rows[0].periods_per_day,
        "delivery_duration_minutes": rows[0].delivery_duration_minutes,
        "source": "db",
        "mcp_data": [
            {
                "sort": r.sort,
                "delivery_mtu": r.delivery_mtu.isoformat(),
                "mcp": float(r.mcp) if r.mcp is not None else None,
            }
            for r in rows
        ],
    }

MCP_BASE_URL = "https://www.enexgroup.gr/documents/20126/200106/"

def _choose_results_sheet(xls: pd.ExcelFile) -> str:
    if "EL-DAM_Results" in xls.sheet_names:
        return "EL-DAM_Results"
    for name in xls.sheet_names:
        if "results" in name.lower():
            return name
    return xls.sheet_names[0]

def _infer_periods_per_day(df: pd.DataFrame) -> Tuple[int, Optional[int]]:
    """Returns: (periods_per_day, delivery_duration_minutes_or_None)"""
    duration = None
    if "DELIVERY_DURATION" in df.columns:
        dur_series = pd.to_numeric(df["DELIVERY_DURATION"], errors="coerce").dropna()
        if not dur_series.empty:
            duration = int(dur_series.mode().iloc[0])

    if duration and duration > 0 and (24 * 60) % duration == 0:
        return (int((24 * 60) // duration), duration)

    max_sort = pd.to_numeric(df.get("SORT"), errors="coerce").dropna().max()
    if pd.isna(max_sort):
        return (24, duration)
    return (int(max_sort), duration)

def parse_mcp_excel(excel_bytes: bytes, file_date_str: str) -> dict:
    """Parse MCP data from raw Excel bytes."""
    try:
        xls = pd.ExcelFile(io.BytesIO(excel_bytes))
        sheet = _choose_results_sheet(xls)
        df = pd.read_excel(xls, sheet_name=sheet)

        required = {"SORT", "MCP", "DELIVERY_MTU"}
        missing = required - set(df.columns)
        if missing:
            return {"error": f"Missing columns {sorted(missing)} in {sheet} for {file_date_str}."}

        periods_per_day, duration = _infer_periods_per_day(df)

        df = df.copy()
        df["SORT"] = pd.to_numeric(df["SORT"], errors="coerce")
        df_filtered = df[df["SORT"].between(1, periods_per_day)]

        df_filtered = (
            df_filtered.sort_values("SORT")
            .groupby("SORT", as_index=False)
            .first()
        )

        if df_filtered.shape[0] != periods_per_day:
            found = int(df_filtered.shape[0])
            return {
                "error": (
                    f"File for {file_date_str} expected {periods_per_day} periods "
                    f"but found {found} unique SORTs in 1..{periods_per_day}."
                )
            }

        mcp_data = []
        for _, row in df_filtered.iterrows():
            delivery_mtu = row["DELIVERY_MTU"]
            if hasattr(delivery_mtu, "isoformat"):
                delivery_mtu = delivery_mtu.isoformat()

            mcp_data.append(
                {
                    "sort": int(row["SORT"]),
                    "delivery_mtu": delivery_mtu,
                    "mcp": float(row["MCP"]) if pd.notna(row["MCP"]) else None,
                }
            )

        return {
            "date": file_date_str,
            "periods_per_day": periods_per_day,
            "delivery_duration_minutes": duration,
            "mcp_data": mcp_data,
            "sheet": sheet,
        }

    except Exception as e:
        return {"error": f"Failed to process Excel file for {file_date_str}: {e}"}

async def fetch_mcp_data(file_date_str: str) -> dict:
    """Fetch MCP data for a given date in YYYYMMDD format."""
    async with httpx.AsyncClient(timeout=30) as client:
        for version in range(1, 5):
            file_url = f"{MCP_BASE_URL}{file_date_str}_EL-DAM_Results_EN_v0{version}.xlsx"
            resp = await client.get(file_url)

            if resp.status_code != 200:
                continue

            result = parse_mcp_excel(resp.content, file_date_str)
            if "error" not in result:
                result["source_version"] = version
            return result

    return {"error": f"No valid file found for {file_date_str}"}

@app.get("/mcp/from/{start_date}", tags=["Market Data"])
async def get_mcp_data_from_date_to_current(start_date: str):
    """
    Returns MCP data from the given date through today (inclusive).
    Days without available ENEX data are returned in the errors list.
    """
    try:
        start_date_obj = datetime.strptime(start_date, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Invalid date format. Use YYYY-MM-DD."
        )

    end_date_obj = date.today()
    if start_date_obj > end_date_obj:
        raise HTTPException(
            status_code=400, detail="start_date cannot be after today."
        )

    data = []
    errors = []
    current_date = start_date_obj

    while current_date <= end_date_obj:
        current_date_str = current_date.isoformat()
        result = _load_mcp_from_db(current_date)

        if result:
            result["date"] = current_date_str
        else:
            result = await fetch_mcp_data(current_date.strftime("%Y%m%d"))
            if "error" in result:
                errors.append({"date": current_date_str, "error": result["error"]})
                current_date += timedelta(days=1)
                continue

            if SessionLocal_MCP is not None:
                upsert_mcp_day(current_date, result, source="live")

            result["date"] = current_date_str
            result["source"] = "live"

        data.append(result)
        current_date += timedelta(days=1)

    return {
        "start_date": start_date,
        "end_date": end_date_obj.isoformat(),
        "data": data,
        "errors": errors,
    }

@app.get("/mcp/{date_str}", tags=["Market Data"])
async def get_mcp_data(date_str: str):
    """
    Returns MCP (Market Clearing Price) data for a given date (YYYY-MM-DD).
    Checks the DB first; falls back to live ENEX fetch and stores the result.
    Supports both hourly (24 periods) and quarter-hourly (96 periods) data.
    """
    try:
        date_obj = datetime.strptime(date_str, "%Y-%m-%d").date()
        file_date_str = date_obj.strftime("%Y%m%d")
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Invalid date format. Use YYYY-MM-DD."
        )

    # 1. DB hit
    result = _load_mcp_from_db(date_obj)
    if result:
        result["date"] = date_str
        return result

    # 2. Live fetch
    result = await fetch_mcp_data(file_date_str)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])

    # 3. Store for next time (if DB is available)
    if SessionLocal_MCP is not None:
        upsert_mcp_day(date_obj, result, source="live")

    result["date"] = date_str
    result["source"] = "live"
    return result

# --- Day-Ahead Load Forecast Endpoints ---

FORECAST_BASE_URL = "https://www.admie.gr/sites/default/files/attached-files/type-file/"
ADMIE_FILE_TYPE_URL = "https://www.admie.gr/file-type/{slug}"
# ADMIE returns 404 for direct file requests lacking browser-like headers.
ADMIE_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "el-GR,el;q=0.9,en-US;q=0.8,en;q=0.7",
}

async def find_admie_file_url(
    client: httpx.AsyncClient,
    slug: str,
    file_date_str: str,
    filename_prefix: str,
    max_pages: int = 3,
) -> Optional[str]:
    """Scrape the ADMIE file-type listing page for the direct href matching a date."""
    target_prefix = f"{file_date_str}_{filename_prefix}"
    matches: List[str] = []

    for page in range(max_pages):
        list_url = f"{ADMIE_FILE_TYPE_URL.format(slug=slug)}?page={page}"
        response = await client.get(list_url, headers=ADMIE_BROWSER_HEADERS)
        if response.status_code != 200:
            break

        soup = BeautifulSoup(response.text, "html.parser")
        for link in soup.find_all("a", href=True):
            href = link["href"]
            if target_prefix in href and href.endswith(".xlsx"):
                matches.append(href if href.startswith("http") else f"https://www.admie.gr{href}")

        if matches:
            break

    if not matches:
        return None

    # Prefer the highest version suffix (e.g. _02 over _01)
    matches.sort(key=lambda url: url.rsplit("_", 1)[-1], reverse=True)
    return matches[0]

def get_forecast_directory(date_obj: datetime):
    """Returns (year, month_str) for the forecast file directory."""
    if date_obj.day == 1:
        prev_day = date_obj - timedelta(days=1)
        return prev_day.year, f"{prev_day.month:02d}"
    else:
        return date_obj.year, f"{date_obj.month:02d}"

def process_forecast_cell(cell):
    """If the cell value contains 'JS:', split it and return the numeric part."""
    if isinstance(cell, str) and "JS:" in cell:
        return cell.split("JS:")[0].strip()
    return cell

def extract_forecast_data(file_like, file_name: str) -> dict:
    """Reads the ADMIE day-ahead load forecast Excel file and extracts quarter-hourly (96) values from row 2."""
    try:
        wb = openpyxl.load_workbook(file_like, data_only=True)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error loading workbook: {e}")

    sheet = wb.active
    try:
        row_2 = list(
            sheet.iter_rows(min_row=2, max_row=2, min_col=5, max_col=110, values_only=True)
        )[0]
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error extracting forecast values: {e}"
        )

    forecast_values_raw = [
        v for v in row_2 if v is not None and str(v).strip() != ""
    ]
    if len(forecast_values_raw) != 96:
        logging.warning(
            f"Expected 96 forecast values after filtering, got {len(forecast_values_raw)}."
        )

    try:
        forecast_values = [float(process_forecast_cell(v)) for v in forecast_values_raw]
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error converting forecast values to float: {e}"
        )

    # Generate quarter-hour intervals from 00:00, one per extracted value
    times = []
    current_time = datetime.strptime("00:00", "%H:%M")
    for _ in range(len(forecast_values)):
        times.append(current_time.strftime("%H:%M"))
        current_time += timedelta(minutes=15)

    forecast_list = [{"time": t, "value": v} for t, v in zip(times, forecast_values)]

    # Extract date from filename
    try:
        date_str = file_name[:8]
        file_date = datetime.strptime(date_str, "%Y%m%d").strftime("%Y-%m-%d")
    except Exception as e:
        file_date = "Unknown"
        logging.error(f"Error parsing date from filename: {e}")

    return {"date": file_date, "load_forecast": forecast_list}

async def fetch_day_ahead_load_forecast(client: httpx.AsyncClient, date_obj: datetime) -> dict:
    """Fetch a single day's ADMIE day-ahead load forecast; raises ValueError if unavailable."""
    date_str = date_obj.strftime("%Y-%m-%d")
    file_date_str = date_obj.strftime("%Y%m%d")
    dir_year, dir_month = get_forecast_directory(date_obj)

    file_content = None
    file_url = None
    version_used = None

    # 1. Fast path: guess the direct URL (works when ADMIE serves it without a browser session)
    for version in ["02", "01"]:
        candidate_url = f"{FORECAST_BASE_URL}{dir_year}/{dir_month}/{file_date_str}_ISP1DayAheadLoadForecast_{version}.xlsx"
        response = await client.get(candidate_url, headers=ADMIE_BROWSER_HEADERS)
        if response.status_code == 200:
            file_content = response.content
            file_url = candidate_url
            version_used = version
            break

    # 2. Fallback: scrape the ADMIE file-type listing page for the real href
    if file_content is None:
        scraped_url = await find_admie_file_url(
            client,
            slug="isp1dayaheadloadforecast",
            file_date_str=file_date_str,
            filename_prefix="ISP1DayAheadLoadForecast",
        )
        if scraped_url:
            response = await client.get(scraped_url, headers=ADMIE_BROWSER_HEADERS)
            if response.status_code == 200:
                file_content = response.content
                file_url = scraped_url
                version_used = scraped_url.rsplit("_", 1)[-1].replace(".xlsx", "")

    if file_content is None:
        raise ValueError(
            f"Forecast file not found for date {date_str}. Last searched URL: {file_url}"
        )

    file_like = io.BytesIO(file_content)
    return extract_forecast_data(
        file_like, f"{file_date_str}_ISP1DayAheadLoadForecast_{version_used}.xlsx"
    )

@app.get("/day_ahead_load/from/{start_date}", tags=["Market Data"])
async def get_load_forecast_from_date_to_current(start_date: str):
    """
    Returns day-ahead load forecasts from the given date through today (inclusive).
    Days without an available ADMIE file are returned in the errors list.
    """
    try:
        start_date_obj = datetime.strptime(start_date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Invalid date format. Use YYYY-MM-DD."
        )

    end_date_obj = datetime.combine(date.today(), datetime.min.time())
    if start_date_obj.date() > end_date_obj.date():
        raise HTTPException(
            status_code=400, detail="start_date cannot be after today."
        )

    data = []
    errors = []
    current_date = start_date_obj

    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        while current_date.date() <= end_date_obj.date():
            current_date_str = current_date.strftime("%Y-%m-%d")
            try:
                data.append(await fetch_day_ahead_load_forecast(client, current_date))
            except ValueError as exc:
                errors.append({"date": current_date_str, "error": str(exc)})
            current_date += timedelta(days=1)

    return {
        "start_date": start_date,
        "end_date": end_date_obj.strftime("%Y-%m-%d"),
        "data": data,
        "errors": errors,
    }

@app.get("/day_ahead_load/{date_str}", tags=["Market Data"])
async def get_load_forecast(date_str: str):
    """
    GET /day_ahead_load/{date_str}
    
    Expects a date in YYYY-MM-DD format.
    Returns day-ahead load forecast from ADMIE (Greek transmission system operator).
    Provides 96 quarter-hourly forecasts (00:00-23:45) in MW.
    """
    try:
        date_obj = datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Invalid date format. Use YYYY-MM-DD."
        )

    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        try:
            return await fetch_day_ahead_load_forecast(client, date_obj)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

# --- Daily Energy Balance Endpoints ---

ENERGY_BASE_URL = "https://www.admie.gr/sites/default/files/attached-files/type-file/"

def fetch_energy_file(date_str: str):
    """Fetch daily energy balance Excel file from ADMIE."""
    try:
        date_obj = datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Invalid date format. Use YYYY-MM-DD."
        )

    year = date_obj.strftime("%Y")
    month = date_obj.strftime("%m")
    day = date_obj.strftime("%d")
    base_url = (
        f"{ENERGY_BASE_URL}{year}/{month}/{year}{month}{day}_DailyEnergyBalanceAnalysis_"
    )
    file_url = None
    for suffix in ["01", "02", "03", "04"]:
        file_url = f"{base_url}{suffix}.xlsx"
        response = requests.get(file_url, timeout=30)
        if response.status_code == 200:
            return io.BytesIO(response.content), file_url
    raise HTTPException(
        status_code=404,
        detail=f"Could not retrieve file for the provided date. Attempted URL: {file_url}",
    )

def extract_energy_data(file_like, provided_date: str) -> dict:
    """Extract energy mix breakdown from Excel file."""
    try:
        xls = pd.ExcelFile(file_like)
    except Exception:
        raise HTTPException(status_code=500, detail="Error reading Excel file.")

    try:
        df_sheet1 = pd.read_excel(xls, sheet_name="Sheet1")
    except Exception:
        raise HTTPException(
            status_code=500, detail="Error reading Sheet1 from the Excel file."
        )

    df_clean = df_sheet1.dropna(how="all").reset_index(drop=True)
    file_date = provided_date

    def get_energy_value(source_name: str):
        row = df_clean[df_clean["Unnamed: 2"] == source_name]
        if not row.empty:
            value = row.iloc[0]["Unnamed: 4"]
            percentage = (
                row.iloc[0]["Unnamed: 5"]
                if "Unnamed: 5" in row.columns
                and not pd.isna(row.iloc[0]["Unnamed: 5"])
                else None
            )
            return value, percentage
        return None, None

    lignite_val, lignite_pct = get_energy_value("ΛΙΓΝΙΤΗΣ")
    gas_val, gas_pct = get_energy_value("ΑΕΡΙΟ")
    hydro_val, hydro_pct = get_energy_value("ΥΔΡΟΗΛΕΚΤΡΙΚΑ")
    renewable_val, renewable_pct = get_energy_value("ΑΠΕ")
    clean_imports_val, clean_imports_pct = get_energy_value(
        "ΚΑΘΑΡΕΣ ΕΙΣΑΓΩΓΕΣ (ΕΙΣΑΓΩΓΕΣ-ΕΞΑΓΩΓΕΣ)"
    )
    total_row = df_clean[
        df_clean["Unnamed: 2"].astype(str).str.contains("ΣΥΝΟΛΟ", na=False)
    ]
    total_val = total_row.iloc[0]["Unnamed: 4"] if not total_row.empty else None

    energy_data = {
        "date": file_date,
        "lignite": {"value": lignite_val, "percentage": lignite_pct},
        "gas": {"value": gas_val, "percentage": gas_pct},
        "hydro": {"value": hydro_val, "percentage": hydro_pct},
        "renewable": {"value": renewable_val, "percentage": renewable_pct},
        "clean_imports": {"value": clean_imports_val, "percentage": clean_imports_pct},
        "total": {"value": total_val},
    }
    return energy_data

@app.get("/daily_energy_balance/from/{start_date}", tags=["Market Data"])
def get_energy_balance_from_date_to_previous_day(start_date: str):
    """
    Returns daily energy balance analysis from the given date through yesterday (inclusive).
    ADMIE publishes this report with a one-day lag, so today's data is not yet available.
    Days without an available file are returned in the errors list.
    """
    try:
        start_date_obj = datetime.strptime(start_date, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Invalid date format. Use YYYY-MM-DD."
        )

    end_date_obj = date.today() - timedelta(days=1)
    if start_date_obj > end_date_obj:
        raise HTTPException(
            status_code=400,
            detail=f"start_date must be on or before {end_date_obj.isoformat()} (yesterday).",
        )

    data = []
    errors = []
    current_date = start_date_obj

    while current_date <= end_date_obj:
        current_date_str = current_date.isoformat()
        try:
            file_like, _ = fetch_energy_file(current_date_str)
            data.append(extract_energy_data(file_like, current_date_str))
        except HTTPException as exc:
            errors.append({"date": current_date_str, "error": exc.detail})
        current_date += timedelta(days=1)

    return {
        "start_date": start_date,
        "end_date": end_date_obj.isoformat(),
        "data": data,
        "errors": errors,
    }

@app.get("/daily_energy_balance/{date_str}", tags=["Market Data"])
def get_energy_balance(date_str: str):
    """
    GET /daily_energy_balance/{date_str}
    
    Returns daily energy balance analysis from ADMIE.
    Provides energy mix breakdown by source (lignite, gas, hydro, renewable, imports).
    Values in MWh and percentages.
    """
    file_like, file_url = fetch_energy_file(date_str)
    energy_data = extract_energy_data(file_like, date_str)
    return energy_data

# =============================================================================
# END MARKET DATA ENDPOINTS
# =============================================================================

# Training Endpoints
from tempfile import NamedTemporaryFile

###################################################################
# == Recursive Training ===========================================
###################################################################

async def preprocess_data_rec_h(df, fit_scalers=True):
    df["hour"] = pd.to_datetime(df["hour"])
    df.set_index("hour", inplace=True)
    df = df.sort_values("hour")
    df["energy_usage"] = pd.to_numeric(df["energy_usage"], errors="coerce")
    df = df.fillna(method="ffill")

    create_features(df)
    feature_columns = [col for col in df.columns if col != "energy_usage"]

    local_target_scaler = MinMaxScaler()
    local_feature_scaler = MinMaxScaler()

    if fit_scalers:
        df[["energy_usage"]] = local_target_scaler.fit_transform(df[["energy_usage"]])
        df[feature_columns] = local_feature_scaler.fit_transform(df[feature_columns])
    else:
        df[["energy_usage"]] = target_scaler.transform(df[["energy_usage"]])
        df[feature_columns] = feature_scaler.transform(df[feature_columns])

    X, y = [], []
    for i in range(len(df) - LOOK_BACK - 1):
        X.append(df.iloc[i:i+LOOK_BACK].values)
        y.append(df.iloc[i+LOOK_BACK]["energy_usage"])

    return df, np.array(X), np.array(y).reshape(-1, 1), feature_columns, local_target_scaler, local_feature_scaler

@app.post("/train/next-24-hours-recursive", tags=["Aggregated Forecast Next 24 Hours"])
async def train_recursive_24_hour_model(
    house_ids: Optional[str] = Query(
        None,
        description="Leave empty to use all monitored data from PostgreSQL. For dedie use dedie1,2,3; write the dedie prefix once, followed by comma-separated house numbers.",
    ),
):
    """
    ---
    ### Description:
    This endpoint trains a recursive forecasting model that predicts one hour at a time 
    (reusing its previous prediction as input for the next step) up to 24 hours.

        ### Data sources:
        - Without `house_ids`: uses the existing aggregated household data from PostgreSQL.
        - With `house_ids=dedie1,2,3`: uses Dedie `active+` consumption data for houses 1, 2,
            and 3, resampled from 15-minute values to hourly values.

        Example Dedie request:
        `POST /train/next-24-hours-recursive?house_ids=dedie1,2,3`

    ---
    ### Process Overview:
    1. Fetch and preprocess hourly energy data.
    2. Build a deep learning model (Bidirectional GRUs).
    3. Train the model with early stopping on validation loss.
    4. Evaluate performance using metrics: MSE, MAE, R², MAPE.
    5. Upload model and scalers to MinIO.

    ---
    ### Returns:
    A summary containing model performance metrics and upload confirmation.

    ---
    ### Example Response:
    ```json
    {
        "message": "Recursive model trained and uploaded to MinIO successfully!",
        "mse": 122.5,
        "mae": 8.3,
        "mape": 4.9,
        "r2": 0.91,
        "mean_energy_usage": 180.5,
        "relative_mae": 4.6
    }
    ```
    """
    try:
        if house_ids and house_ids.lower().startswith("dedie"):
            selected_houses = parse_dedie_consumption_house_ids(house_ids)
            return await train_dedie_recursive_24h_model(selected_houses)

        df = await fetch_hourly_data()
        if len(df) < LOOK_BACK + 1:
            return {"error": "Not enough historical data for training"}

        df, X, y, feature_columns, target_scaler, feature_scaler = await preprocess_data_rec_h(df, fit_scalers=True)
        X = X.reshape(X.shape[0], X.shape[1], -1)

        if len(X) != len(y):
            return {"error": f"Shape Mismatch: X={len(X)}, y={len(y)}"}

        split_idx = int(len(X) * 0.9)
        X_train, y_train = X[:split_idx], y[:split_idx]
        X_val, y_val = X[split_idx:], y[split_idx:]

        model = Sequential([
            Bidirectional(GRU(200, activation='tanh', return_sequences=True), input_shape=(LOOK_BACK, X.shape[2])),
            Bidirectional(GRU(100, activation='tanh', return_sequences=True)),
            Bidirectional(GRU(100, activation='tanh', return_sequences=False)),
            Dropout(0.3),
            Dense(1)
        ])
        model.compile(optimizer=Adam(learning_rate=0.001), loss='mean_squared_error')

        early_stopping = EarlyStopping(monitor='val_loss', patience=10, restore_best_weights=True)
        model.fit(X_train, y_train, epochs=50, batch_size=1, validation_data=(X_val, y_val), callbacks=[early_stopping])

        # Evaluate model
        y_pred_val = model.predict(X_val)
        y_pred_val_inv = target_scaler.inverse_transform(y_pred_val)
        y_val_inv = target_scaler.inverse_transform(y_val)

        mse = mean_squared_error(y_val_inv.flatten(), y_pred_val_inv.flatten())
        mae = mean_absolute_error(y_val_inv.flatten(), y_pred_val_inv.flatten())
        r2 = r2_score(y_val_inv.flatten(), y_pred_val_inv.flatten())
        mape = mean_absolute_percentage_error(y_val_inv.flatten(), y_pred_val_inv.flatten()) * 100

        mean_energy_usage = np.mean(y_val_inv)
        relative_mae = (mae / mean_energy_usage) * 100 if mean_energy_usage != 0 else None

        print(f"\nRecursive Training Metrics:")
        print(f"MSE: {mse:.4f}, MAE: {mae:.4f}, R²: {r2:.4f}, Rel. MAE: {relative_mae:.2f}%")

        # Save model to temporary file to get bytes
        with NamedTemporaryFile(suffix=".h5", delete=True) as tmp:
            model.save(tmp.name)
            tmp.seek(0)
            model_bytes = tmp.read()
        
        # Generate version timestamp
        version = get_version_timestamp()
        
        # Save versioned model with all artifacts
        model_data = {
            "model": model_bytes,
            "scaler_target": target_scaler,
            "scaler_features": feature_scaler,
            "feature_columns": feature_columns,
            "mae": mae
        }
        
        metadata = {
            "version": version,
            "model_type": "recursive_24h",
            "trained_at": datetime.now().isoformat(),
            "mse": round(mse, 4),
            "mae": round(mae, 4),
            "mape": round(mape, 2),
            "r2": round(r2, 4),
            "mean_energy_usage": round(mean_energy_usage, 4),
            "relative_mae": round(relative_mae, 2) if relative_mae is not None else None,
            "look_back": LOOK_BACK,
            "train_samples": len(X_train),
            "val_samples": len(X_val)
        }
        
        await save_model_version("recursive_24h", version, model_data, metadata)
        await set_active_model_version("recursive_24h", version)
        
        # Also save to legacy paths for backward compatibility
        await put_object_to_minio(MINIO_BUCKET, "gru_recursive_24h.h5", model_bytes)
        
        mae_buffer = io.BytesIO()
        joblib.dump(mae, mae_buffer)
        mae_buffer.seek(0)
        await put_object_to_minio(MINIO_BUCKET, "mae_recursive_24h.pkl", mae_buffer.read())

        await put_object_to_minio(MINIO_BUCKET, FEATURE_NAMES_RECURSIVE_24H, feature_columns)
        await put_object_to_minio(MINIO_BUCKET, SCALER_TARGET_RECURSIVE_24H, target_scaler)
        await put_object_to_minio(MINIO_BUCKET, SCALER_FEATURES_RECURSIVE_24H, feature_scaler)

        return {
            "message": "Recursive model trained and uploaded to MinIO successfully!",
            "version": version,
            "mse": round(mse, 4),
            "mae": round(mae, 4),
            "mape": round(mape, 2),
            "r2": round(r2, 4),
            "mean_energy_usage": round(mean_energy_usage, 4),
            "relative_mae": round(relative_mae, 2) if relative_mae is not None else None
        }

    except Exception as e:
        return {"error": str(e)}

@app.get("/forecast/next-24-hours-recursive", tags=["Aggregated Forecast Next 24 Hours"])
async def get_recursive_24_hour_forecast(
    house_ids: Optional[str] = Query(
        None,
        description="Leave empty to use PostgreSQL data. For Dedie use dedie1,2,3; write the dedie prefix once, followed by comma-separated house numbers.",
    ),
):
    """
    ---
    ### Description:
    This endpoint generates a 24-hour ahead energy usage forecast using a recursive deep learning model.
    It uses the last `LOOK_BACK` hours of historical data, applies scaling, and produces one prediction at a time.

        ### Data sources:
        - Without `house_ids`: forecasts the existing PostgreSQL aggregated data.
        - With `house_ids=dedie1,2,3`: forecasts the Dedie `active+` consumption aggregate for
            houses 1, 2, and 3. The model must have been trained with Dedie data.

        Example Dedie request:
        `GET /forecast/next-24-hours-recursive?house_ids=dedie1,2,3`

    ---
    ### Workflow:
    1. Fetch hourly energy data.
    2. Load trained model, scalers, and metadata from MinIO.
    3. Preprocess and scale recent history.
    4. Recursively generate forecasted points, updating the input window at each step.
    5. Inverse transform predictions and build timestamped forecast output.

    ---
    ### Response:
    A list of forecasted hourly energy values with uncertainty bounds.

    ---
    ### Example Response:
    ```json
    {
      "forecast": [
        {
          "timestamp": "2025-07-17 01:00:00",
          "forecasted_energy_usage": 185.2,
          "lower_bound": 177.9,
          "upper_bound": 192.5
        },
        ...
      ]
    }
    ```
    """
    try:
        if house_ids and house_ids.lower().startswith("dedie"):
            selected_houses = parse_dedie_consumption_house_ids(house_ids)
            return await forecast_dedie_recursive_24h_model(selected_houses)

        df = await fetch_hourly_data()
        if df.empty:
            return {"error": "Fetched data is empty"}
        if len(df) < LOOK_BACK:
            return {"error": "Not enough historical data"}

        model = await get_object_from_minio(MINIO_BUCKET, "gru_recursive_24h.h5")
        feature_columns = await get_object_from_minio(MINIO_BUCKET, FEATURE_NAMES_RECURSIVE_24H)
        target_scaler_data = await get_object_from_minio(MINIO_BUCKET, SCALER_TARGET_RECURSIVE_24H)
        feature_scaler_data = await get_object_from_minio(MINIO_BUCKET, SCALER_FEATURES_RECURSIVE_24H)
        mae = await get_object_from_minio(MINIO_BUCKET, "mae_recursive_24h.pkl")

        if not hasattr(target_scaler_data, "scale_"):
            raise HTTPException(status_code=500, detail="Target scaler is not fitted.")

        df["hour"] = pd.to_datetime(df["hour"])
        df.set_index("hour", inplace=True)
        df = df.sort_values("hour")
        df["energy_usage"] = pd.to_numeric(df["energy_usage"], errors="coerce")
        df = df.ffill()  # future-safe fillna

        create_features(df)

        if "energy_usage" not in df.columns:
            raise HTTPException(status_code=500, detail="'energy_usage' column missing")

        feature_cols_only = [col for col in feature_columns if col != "energy_usage"]
        full_feature_columns = ["energy_usage"] + feature_cols_only
        energy_scaled = target_scaler_data.transform(df[["energy_usage"]])
        features_scaled = feature_scaler_data.transform(df[feature_cols_only])

        df_scaled = pd.DataFrame(
            np.concatenate([energy_scaled, features_scaled], axis=1),
            index=df.index,
            columns=full_feature_columns
        )

        last_input = df_scaled.iloc[-LOOK_BACK:].values
        predictions = []
        current_input = last_input.copy()

        # Forecast through the start of the next calendar day, then keep only that day's 24 hours
        next_day_start = (df.index[-1] + timedelta(days=1)).normalize()
        steps_to_next_day = int((next_day_start - df.index[-1]) / timedelta(hours=1))
        total_steps = steps_to_next_day + FORECAST_HORIZON

        for _ in range(total_steps):
            pred = model.predict(current_input.reshape(1, LOOK_BACK, -1))[0, 0]
            predictions.append(pred)
            current_input = np.roll(current_input, shift=-1, axis=0)
            current_input[-1, 0] = pred  # update predicted energy

        predictions = predictions[steps_to_next_day:]
        predictions_np = np.array(predictions).reshape(-1, 1)
        predictions_inv = target_scaler_data.inverse_transform(predictions_np).flatten()

        future_timestamps = [next_day_start + timedelta(hours=i) for i in range(FORECAST_HORIZON)]

        return {
            "forecast": [
                {
                    "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                    "forecasted_energy_usage": float(pred),
                    "lower_bound": float(pred - mae),
                    "upper_bound": float(pred + mae)
                }
                for ts, pred in zip(future_timestamps, predictions_inv)
            ]
        }

    except Exception as e:
        logging.error(f"Forecast error: {e}")
        return {"error": str(e)}


@app.get("/forecast/today-recursive", tags=["Aggregated Forecast Next 24 Hours"])
async def get_recursive_today_forecast():
    """
    ---
    ### Description:
    This endpoint returns today's full 24-hour energy usage profile (00:00-23:00).
    Hours already elapsed today use actual recorded data; remaining hours are generated
    recursively with the same trained model used by `/forecast/next-24-hours-recursive`.

    ---
    ### Response:
    A list of hourly entries for today, each tagged as "actual" or "forecast".

    ---
    ### Example Response:
    ```json
    {
      "forecast": [
        {
          "timestamp": "2025-07-17 00:00:00",
          "forecasted_energy_usage": 185.2,
          "lower_bound": 185.2,
          "upper_bound": 185.2,
          "type": "actual"
        },
        ...
      ]
    }
    ```
    """
    try:
        df = await fetch_hourly_data()
        if df.empty:
            return {"error": "Fetched data is empty"}
        if len(df) < LOOK_BACK:
            return {"error": "Not enough historical data"}

        model = await get_object_from_minio(MINIO_BUCKET, "gru_recursive_24h.h5")
        feature_columns = await get_object_from_minio(MINIO_BUCKET, FEATURE_NAMES_RECURSIVE_24H)
        target_scaler_data = await get_object_from_minio(MINIO_BUCKET, SCALER_TARGET_RECURSIVE_24H)
        feature_scaler_data = await get_object_from_minio(MINIO_BUCKET, SCALER_FEATURES_RECURSIVE_24H)
        mae = await get_object_from_minio(MINIO_BUCKET, "mae_recursive_24h.pkl")

        if not hasattr(target_scaler_data, "scale_"):
            raise HTTPException(status_code=500, detail="Target scaler is not fitted.")

        df["hour"] = pd.to_datetime(df["hour"])
        df.set_index("hour", inplace=True)
        df = df.sort_values("hour")
        df["energy_usage"] = pd.to_numeric(df["energy_usage"], errors="coerce")
        df = df.ffill()  # future-safe fillna

        create_features(df)

        if "energy_usage" not in df.columns:
            raise HTTPException(status_code=500, detail="'energy_usage' column missing")

        today_start = df.index[-1].normalize()
        today_end = today_start + timedelta(hours=23)

        actual_today = df[(df.index >= today_start) & (df.index <= df.index[-1])]

        feature_cols_only = [col for col in feature_columns if col != "energy_usage"]
        full_feature_columns = ["energy_usage"] + feature_cols_only
        energy_scaled = target_scaler_data.transform(df[["energy_usage"]])
        features_scaled = feature_scaler_data.transform(df[feature_cols_only])

        df_scaled = pd.DataFrame(
            np.concatenate([energy_scaled, features_scaled], axis=1),
            index=df.index,
            columns=full_feature_columns
        )

        last_input = df_scaled.iloc[-LOOK_BACK:].values
        current_input = last_input.copy()

        steps_remaining = int((today_end - df.index[-1]) / timedelta(hours=1))

        predictions = []
        for _ in range(max(steps_remaining, 0)):
            pred = model.predict(current_input.reshape(1, LOOK_BACK, -1))[0, 0]
            predictions.append(pred)
            current_input = np.roll(current_input, shift=-1, axis=0)
            current_input[-1, 0] = pred  # update predicted energy

        forecast_entries = []
        if predictions:
            predictions_np = np.array(predictions).reshape(-1, 1)
            predictions_inv = target_scaler_data.inverse_transform(predictions_np).flatten()
            future_timestamps = [df.index[-1] + timedelta(hours=i) for i in range(1, steps_remaining + 1)]
            forecast_entries = [
                {
                    "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                    "forecasted_energy_usage": float(pred),
                    "lower_bound": float(pred - mae),
                    "upper_bound": float(pred + mae),
                    "type": "forecast"
                }
                for ts, pred in zip(future_timestamps, predictions_inv)
            ]

        actual_entries = [
            {
                "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                "forecasted_energy_usage": float(row["energy_usage"]),
                "lower_bound": float(row["energy_usage"]),
                "upper_bound": float(row["energy_usage"]),
                "type": "actual"
            }
            for ts, row in actual_today.iterrows()
        ]

        return {"forecast": actual_entries + forecast_entries}

    except Exception as e:
        logging.error(f"Today forecast error: {e}")
        return {"error": str(e)}


def create_sequences_short_rec(data, look_back):
    X, y = [], []
    for i in range(len(data) - look_back - 1): 
        X.append(data.iloc[i:i+look_back].values)
        y.append(data.iloc[i+look_back]["energy_usage"]) 

    return np.array(X), np.array(y).reshape(-1, 1)  

# AGGREGATED SHORT-TERM WEATHER

async def fetch_quarterly_data_df():
    query = """
    SELECT quarter, SUM(energy_usage)/1000 AS energy_usage
    FROM quarterly_data
    WHERE relay = 0
      AND (device_id IN ('daf0e971-f919-4de0-9dd8-53abc323b945', 'epu-03', 'hedge-iot-19', 'hedge-iot-01',
                            'hedge-iot-04', 'hedge-iot-xx2', 'hedge-iot-17', 'hedge-iot-athens1', 'hedge-iot-home1',
                            'epu-05', 'hedge-iot-bellos', 'hedge-iot-test', '23ba21ae-7a5f-483e-8fae-c6e10578b31a',
                            'metabuild-01', 'metabuild-03', 'metabuild-05', 'metabuild-07', 'metabuild-09', 
                            'epu-01', 'epu-02', '10d1b9b8-2150-4a69-a41c-7b6be97ee223', 'metabuild-11', 'epu-04',
                            'epu-07', 'epu-09', 'epu-8', 'epu-10', '6dd0a020-18ea-4179-9aa3-15126cef63b2',
                            '4e642813-49ad-48ee-8621-2bf16eb62a58', '5733e4e4-66d5-4ef6-b045-da54bb8e897c',
                            'ffb85c1e-67c6-44e0-a2cf-6739d2723c95', '33a119a0-b27f-4844-8bfc-b06f30bdf66e',
                            '84e316bd-57b7-4f6d-97d9-c5a4cd318d47', 'f67fec2d-2282-4d9e-b1b5-28e546f0b455',
                            '4e01a0d1-0e8f-483c-a044-56a234804503', '364614de-5d29-458e-92bf-01a74cfb7635',
                            '72400516-d0f1-4057-8e9d-9ecca246d3e2', '5ca921db-4092-4deb-964c-72382630ad8e',
                            '60103080-72bf-4579-a196-1acb188dec98', '9d75dec4-7ba0-44e9-9f12-4ad533c18747',
                            '70bf2fdc-1f77-4859-8e8f-58fcf6fa26b6', '70b02558-3a2c-4ac8-90b4-10967a1ec24e',
                            '6f056ef8-5d81-40e1-8588-2f8257ceb6b3', '0312a2f6-ac0b-40ec-9251-f711fb2c3e59',
                            '7529f67b-c58f-4f79-ab81-f29f25767809', '60494cd3-c6ff-471c-a3a5-511c82298afe',
                            'ed4d840a-526e-469b-b5c7-cad20c397bc8', '8001acdd-fd7c-4eb9-a2b2-e51a28d17bdb',
                            '9e8f2433-c8c1-45c3-9899-e4f1ba3f6ce2', 'f2ba050e-4c8a-4ec9-8ae0-248ee33c1666',
                            '6efae96d-bab6-41b9-a45c-a9a3cff64cb0', '73f22e74-9351-4722-8967-5796fb741b69',
                            'df5904db-96e9-4a1f-8a58-7acca91069c7', '1262edd4-111b-4229-9dc8-40cef94a9014',
                            'ea5e28e4-11e3-4ebe-b222-4e7188fcd3ef', '6db3fb5f-4342-4953-b30a-ef985a04b59d',
                            '0fe85b86-bd46-42ee-b483-6a6dbae80058', '18c22f48-6148-444b-a835-5c36253b2ac0',
                            'bc13d010-179e-4d44-89e3-fcc498302099', 'e489b1cb-cb6a-4987-a715-44327cfd70f5',
                            'ef04d7e2-52fa-4516-8bb9-cfbc47387e71', '2c2194cd-fffa-47eb-a695-7f34123ffbce',
                            'f5f1b0f3-6ebb-435f-9d3b-9b3e2dce61b1', 'f62f804c-fae8-4008-a700-8e47fab54a15',
                            '03d79442-5d7c-43f3-ad41-7da89d68d2f6', 'f1d79e70-ae5f-46ff-b49f-5e6bbce17466',
                            '8d5e0c37-7824-49df-87d7-b34ebe104487', 'ed97ab9c-04d0-4ac3-8b05-3c615bfe85c7',
                            '55058e11-c5b5-4ae0-ae55-0017db629817', 'c44186a3-de35-40d5-beeb-dbf2a672599a',
                            '61607de8-0053-49ba-9dc0-2efc78d57a3f', '7eb8ddd6-ed28-4af0-bc5d-41f2c1028d3c',
                            'd04f0ad0-1958-4e5c-90cb-234c32792d38', 'f0334755-91e3-4d0c-aa4b-22dd182690c3',
                            'd7b489d9-e4ef-46e7-889e-f31749b09d9e', '58b3309d-f8b4-44ae-b700-1e7dea8280b2',
                            '01f0d07f-bffa-44c8-a60f-cc27b16356bb', 'c76faf7f-53f1-45d1-abf0-abe5d16156b4',
                            'f2092c96-0282-48a4-a816-f98d72d86c8a', 'c94540e8-c848-4c1d-8040-d80452e17aba',
                            '5382470f-c1fa-4be4-a758-105e650daa21', '02b6844e-64b5-4642-90ad-646023b63802',
                            '110fff8b-77a3-4dbe-b61f-9a47bdffea6c', '2b2ee410-d1f0-4df7-97c3-def0ba6e1b31',
                            'a2d93fbe-f3b0-4bc5-ad01-2f4a31beef7e', '2b876836-88ad-4487-b3eb-b147e29b829b',
                            '32e43b8c-268e-4782-b4aa-cccc26dca11c', 'f4ab6b94-fadf-4b76-8b27-f3722e20dd60',
                            '58e3c0f4-a6e9-4264-83dc-69f13be1a4e7', '55921430-ba5f-4c8c-a763-79abef01ab76',
                            '1f1f97d2-f327-4f0f-9847-32f8d2c0b692', '4af15e7d-091d-461c-b183-0f39abcf7f15',
                            '2769189f-7570-4851-a8cd-ffd7c9eb3fde', '8b62236d-b68c-4e4a-962d-cb2cc6ec5e74'))
    GROUP BY quarter
    ORDER BY quarter;
    """
    conn = await asyncpg.connect(**DB_SETTINGS)
    rows = await conn.fetch(query)
    await conn.close()

    records = [dict(row) for row in rows]
    df = pd.DataFrame(records)

    if "quarter" not in df.columns:
        raise ValueError("Expected 'quarter' column missing from energy data.")

    return df



# INDIVIDUAL HOUSES

def get_minio_paths_for_device(device_id: str):
    prefix = f"{device_id.lower().replace('_', '-')}"
    return {
        "model": f"{prefix}_gru_recursive_short.h5",
        "mae": f"{prefix}_mae_recursive_short.pkl",
        "scaler_target": f"{prefix}_scaler_target_short.pkl",
        "scaler_features": f"{prefix}_scaler_features_short.pkl",
        "feature_names": f"{prefix}_feature_columns_short.pkl"
    }

async def fetch_quarterly_data_for_device(device_id: str):
    if device_id.lower().startswith("dedie"):
        house_id = device_id[5:]
        return load_dedie_consumption_house(house_id)

    query = """
    SELECT quarter, SUM(energy_usage)/1000 AS energy_usage
    FROM quarterly_data
    WHERE relay = 0 AND device_id = $1
    GROUP BY quarter
    ORDER BY quarter;
    """
    conn = await asyncpg.connect(**DB_SETTINGS)
    rows = await conn.fetch(query, device_id)
    await conn.close()
    return pd.DataFrame(rows, columns=["quarter", "energy_usage"])

@app.post("/train/house/{device_id}/short-term-recursive", tags=["Individual Short-Term Forecast (15')"])
async def train_house_short_term_recursive(device_id: str):
    """
    Train a short-term energy load forecasting model for an individual household.

    This endpoint builds a BiLSTM-based recursive neural network to forecast
    15-minute interval energy usage. The trained model is **device-agnostic** and can be
    applied to any household device with similar data patterns.

        ### Data sources:
        - A normal identifier, such as `hedge-iot-01`, loads the household history from PostgreSQL.
        - A Dedie identifier, such as `dedie1`, loads house 1 `active+` consumption from
            `dedie_data/1_active+.csv`.

        Example Dedie request:
        `POST /train/house/dedie1/short-term-recursive`

    ---
    ### Path Parameters:
    - **device_id** (`str`): The unique identifier of the IoT device to use for training data.

    ---
    ### Workflow:
    1. Fetch historical energy data for the given device.
    2. Preprocess the data (normalize, engineer features, create sequences).
    3. Train a Bidirectional LSTM model on the last `LOOK_BACK_SHORT` time steps.
    4. Evaluate on a 10% validation split.
    5. Store model with version timestamp to MinIO (cross-device compatible).

    ---
    ### Response:
    On success:
    ```json
    {
      "message": "House short-term model trained successfully on hedge-iot-01",
      "version": "20260619_153045",
      "trained_on_device": "hedge-iot-01",
      "mse": 0.0023,
      "mae": 0.0371,
      "r2": 0.9284
    }
    ```

    On failure:
    ```json
    {
      "error": "No data found for device hedge-iot-01"
    }
    ```

    ---
    ### Notes:
    - Model is saved as generic "house_short_term" type, not device-specific
    - Can be used to forecast any household device
    - Model architecture: 3-layer Bidirectional LSTM with dropout and dense output
    - Optimizer: Adam with learning rate 0.001
    - Loss: Mean Squared Error
    - Early stopping is used to prevent overfitting (patience = 5)
    """
    from tempfile import NamedTemporaryFile
    import io

    try:
        df = await fetch_quarterly_data_for_device(device_id)
        if df.empty:
            return {"error": f"No data found for device {device_id}"}

        # persist_to_minio=False: this model is saved to its own per-device paths below,
        # so it must not overwrite the shared aggregate short-term scalers.
        df, feature_columns = await preprocess_quarterly_data(df, fit_scalers=True, persist_to_minio=False)
        X, y = create_sequences_short_rec(df, LOOK_BACK_SHORT)
        X = X.reshape(X.shape[0], X.shape[1], -1)

        split_idx = int(len(X) * 0.9)
        X_train, y_train = X[:split_idx], y[:split_idx]
        X_val, y_val = X[split_idx:], y[split_idx:]

        model = Sequential([
            Bidirectional(LSTM(100, activation='tanh', return_sequences=True), input_shape=(LOOK_BACK_SHORT, X.shape[2])),
            Bidirectional(LSTM(50, activation='tanh', return_sequences=True)),
            Bidirectional(LSTM(10, activation='tanh', return_sequences=False)),
            Dropout(0.2),
            Dense(1)
        ])
        model.compile(optimizer=Adam(learning_rate=0.001), loss='mean_squared_error')

        early_stopping = EarlyStopping(monitor='val_loss', patience=5, restore_best_weights=True)
        model.fit(X_train, y_train, epochs=50, batch_size=8, validation_data=(X_val, y_val), callbacks=[early_stopping])

        # Evaluate model
        y_pred_val = model.predict(X_val)
        y_pred_val_inv = target_scaler_short.inverse_transform(y_pred_val)
        y_val_inv = target_scaler_short.inverse_transform(y_val)

        mse = mean_squared_error(y_val_inv, y_pred_val_inv)
        mae = mean_absolute_error(y_val_inv, y_pred_val_inv)
        r2 = r2_score(y_val_inv, y_pred_val_inv)

        # Save model to temporary file to get bytes
        with NamedTemporaryFile(suffix=".h5", delete=True) as tmp_model:
            model.save(tmp_model.name)
            tmp_model.seek(0)
            model_bytes = tmp_model.read()
        
        # Generate version timestamp
        version = get_version_timestamp()
        
        # Save versioned model with all artifacts (device-agnostic)
        model_data = {
            "model": model_bytes,
            "scaler_target": target_scaler_short,
            "scaler_features": feature_scaler_short,
            "feature_columns": feature_columns,
            "mae": mae
        }
        
        metadata = {
            "version": version,
            "model_type": "house_short_term",
            "trained_at": datetime.now().isoformat(),
            "trained_on_device": device_id,
            "mse": round(mse, 4),
            "mae": round(mae, 4),
            "r2": round(r2, 4),
            "look_back": LOOK_BACK_SHORT,
            "train_samples": len(X_train),
            "val_samples": len(X_val),
            "note": "Model is device-agnostic and can be applied to any household device"
        }
        
        await save_model_version("house_short_term", version, model_data, metadata)
        await set_active_model_version("house_short_term", version)
        
        # Also save to legacy device-specific paths for backward compatibility
        paths = get_minio_paths_for_device(device_id)
        await put_object_to_minio(MINIO_BUCKET, paths["model"], model_bytes)
        
        mae_buffer = io.BytesIO()
        joblib.dump(mae, mae_buffer)
        mae_buffer.seek(0)
        await put_object_to_minio(MINIO_BUCKET, paths["mae"], mae_buffer.read())

        await put_object_to_minio(MINIO_BUCKET, paths["scaler_target"], target_scaler_short)
        await put_object_to_minio(MINIO_BUCKET, paths["scaler_features"], feature_scaler_short)
        await put_object_to_minio(MINIO_BUCKET, paths["feature_names"], feature_columns)

        return {
            "message": f"House short-term model trained successfully on {device_id}",
            "version": version,
            "trained_on_device": device_id,
            "mse": round(mse, 4),
            "mae": round(mae, 4),
            "r2": round(r2, 4),
            "note": "Model can be used to forecast any household device"
        }

    except Exception as e:
        return {"error": str(e)}

@app.get("/plot/house/{device_id}/short-term-recursive", tags=["Individual Short-Term Forecast (15')"])
async def plot_house_short_term_recursive(device_id: str):
    """
    Generate a Predicted vs Actual Plotly chart for the validation set of the
    trained short-term recursive model for a specific household.

    Saves the chart as an HTML file in the apisrc directory and returns the file path.
    """
    try:
        df = await fetch_quarterly_data_for_device(device_id)
        if df.empty:
            return {"error": f"No data found for device {device_id}"}

        paths = get_minio_paths_for_device(device_id)
        model = await get_object_from_minio(MINIO_BUCKET, paths["model"])
        target_scaler_data = await get_object_from_minio(MINIO_BUCKET, paths["scaler_target"])
        feature_scaler_data = await get_object_from_minio(MINIO_BUCKET, paths["scaler_features"])
        feature_columns = await get_object_from_minio(MINIO_BUCKET, paths["feature_names"])

        # Use this device's own scalers, not the shared aggregate short-term ones.
        df, _ = await preprocess_quarterly_data(
            df, fit_scalers=False, target_scaler=target_scaler_data, feature_scaler=feature_scaler_data
        )
        X, y = create_sequences_short_rec(df, LOOK_BACK_SHORT)
        X = X.reshape(X.shape[0], X.shape[1], -1)

        split_idx = int(len(X) * 0.9)
        X_val, y_val = X[split_idx:], y[split_idx:]

        y_pred_val = model.predict(X_val)
        y_pred_inv = target_scaler_data.inverse_transform(y_pred_val).flatten()
        y_val_inv = target_scaler_data.inverse_transform(y_val).flatten()

        fig = go.Figure()
        fig.add_trace(go.Scatter(y=y_val_inv, name="Actual"))
        fig.add_trace(go.Scatter(y=y_pred_inv, name="Predicted"))
        fig.update_layout(
            title=f"Predicted vs Actual - {device_id}",
            xaxis_title="Time Index",
            yaxis_title="Energy Usage"
        )

        output_path = os.path.join(os.path.dirname(__file__), f"{device_id}_predictions.html")
        fig.write_html(output_path)

        return {"saved": output_path}

    except Exception as e:
        return {"error": str(e)}

@app.get("/forecast/house/{device_id}/short-term-recursive", tags=["Individual Short-Term Forecast (15')"])
async def forecast_house_short_term_recursive(device_id: str, horizon: int = Query(4, ge=4, le=20)):
    """
    Forecast short-term energy usage for a specific household using a trained recursive model.

    ### Data sources:
    - A normal identifier, such as `hedge-iot-01`, uses the PostgreSQL household history.
    - A Dedie identifier, such as `dedie1`, uses house 1 `active+` consumption data.

    Example Dedie request:
    `GET /forecast/house/dedie1/short-term-recursive?horizon=20`

    This endpoint generates future energy load predictions at 15-minute intervals for the next
    N steps (up to 5 hours), based on a previously trained model for the given `device_id`.

    ---
    ### Path Parameters:
    - **device_id** (`str`): Identifier of the household or meter to forecast.

    ### Query Parameters:
    - **horizon** (`int`, optional): Number of 15-minute intervals to forecast (default = 4).

    ---
    ### Forecasting Logic:
    1. Loads latest energy data and preprocesses it (lags, rolling stats, calendar features).
    2. Retrieves trained model, scalers, and feature list from MinIO.
    3. Scales input data using same preprocessing pipeline as training.
    4. Performs recursive forecasting step-by-step using predicted energy as new input.
    5. Reverts predictions back to original scale and returns them with confidence bounds.

    ---
    ### Response:
    ```json
    {
      "forecast": [
        {
          "timestamp": "2025-07-16 23:15:00",
          "forecasted_energy_usage": 1.258,
          "lower_bound": 1.118,
          "upper_bound": 1.398
        },
        ...
      ]
    }
    ```

    ---
    ### Errors:
    - If device has no data: `"No data for device {device_id}"`
    - If insufficient data: `"Not enough data for forecasting"`
    - If model or metadata missing in MinIO: `"error": "<exception>"`
    """
    try:
        df = await fetch_quarterly_data_for_device(device_id)
        if df.empty:
            return {"error": f"No data for device {device_id}"}
        if len(df) < LOOK_BACK_SHORT:
            return {"error": "Not enough data for forecasting"}

        paths = get_minio_paths_for_device(device_id)
        model = await get_object_from_minio(MINIO_BUCKET, paths["model"])
        mae = await get_object_from_minio(MINIO_BUCKET, paths["mae"])
        target_scaler = await get_object_from_minio(MINIO_BUCKET, paths["scaler_target"])
        feature_scaler = await get_object_from_minio(MINIO_BUCKET, paths["scaler_features"])
        feature_columns = await get_object_from_minio(MINIO_BUCKET, paths["feature_names"])

        df["quarter"] = pd.to_datetime(df["quarter"])
        df.set_index("quarter", inplace=True)
        df.sort_index(inplace=True)
        df["energy_usage"] = pd.to_numeric(df["energy_usage"], errors="coerce").ffill()

        df["rolling_mean_1h"] = df["energy_usage"].rolling(window=4, min_periods=1).mean()
        df["rolling_std_1h"] = df["energy_usage"].rolling(window=4, min_periods=1).std()
        df["lag_15m"] = df["energy_usage"].shift(1)
        df["lag_30m"] = df["energy_usage"].shift(2)
        df["lag_1h"] = df["energy_usage"].shift(4)
        df["lag_3h"] = df["energy_usage"].shift(12)
        df["lag_6h"] = df["energy_usage"].shift(24)
        df["minute"] = df.index.minute
        df["hour"] = df.index.hour
        df["day_of_week"] = df.index.dayofweek
        df["month"] = df.index.month
        df["day"] = df.index.day
        df["is_weekend"] = df["day_of_week"].apply(lambda x: 1 if x >= 5 else 0)

        df.dropna(inplace=True)

        feature_cols_only = [col for col in feature_columns if col != "energy_usage"]
        full_feature_columns = ["energy_usage"] + feature_cols_only

        df_scaled = pd.DataFrame(
            np.concatenate([
                target_scaler.transform(df[["energy_usage"]]),
                feature_scaler.transform(df[feature_cols_only])
            ], axis=1),
            index=df.index,
            columns=full_feature_columns
        )

        current_input = df_scaled.iloc[-LOOK_BACK_SHORT:].values
        predictions = []
        energy_idx = full_feature_columns.index("energy_usage")

        for _ in range(horizon):
            pred = model.predict(current_input.reshape(1, LOOK_BACK_SHORT, -1))[0, 0]
            predictions.append(pred)
            current_input = np.roll(current_input, -1, axis=0)
            current_input[-1, energy_idx] = pred

        predictions = np.array(predictions).reshape(-1, 1)
        inv_preds = target_scaler.inverse_transform(predictions).flatten()
        timestamps = [df.index[-1] + timedelta(minutes=15 * i) for i in range(1, horizon + 1)]

        return {
            "forecast": [
                {
                    "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                    "forecasted_energy_usage": float(pred),
                    "lower_bound": float(pred - mae),
                    "upper_bound": float(pred + mae)
                }
                for ts, pred in zip(timestamps, inv_preds)
            ]
        }

    except Exception as e:
        return {"error": str(e)}


###################################################################
# == Individual House 24h Forecast with Weather ==================
###################################################################

async def fetch_hourly_data_for_device(device_id: str):
    """Fetch hourly energy data for a specific device."""
    query = """
    SELECT hour, SUM(energy_usage)/1000 AS energy_usage
    FROM hourly_data
    WHERE relay = 0 AND device_id = $1
    GROUP BY hour
    ORDER BY hour;
    """
    conn = await asyncpg.connect(**DB_SETTINGS)
    rows = await conn.fetch(query, device_id)
    await conn.close()
    return pd.DataFrame(rows, columns=["hour", "energy_usage"])


async def fetch_historical_weather_data_hourly(start_date, end_date):
    """Fetch hourly weather data from Open-Meteo for a date range."""
    lat, lon = 37.9838, 23.7275  # Athens, Greece
    url = (
        f"https://archive-api.open-meteo.com/v1/archive"
        f"?latitude={lat}&longitude={lon}"
        f"&start_date={start_date}&end_date={end_date}"
        f"&hourly=temperature_2m,relative_humidity_2m,precipitation,windspeed_10m"
        f"&timezone=Europe%2FAthens"
    )

    async with httpx.AsyncClient() as client:
        response = await client.get(url)
        response.raise_for_status()
        data = response.json()

    if "hourly" not in data or not data["hourly"].get("time"):
        raise ValueError("Weather API response is missing expected 'hourly' data.")

    df = pd.DataFrame({
        "timestamp": pd.to_datetime(data["hourly"]["time"]),
        "temperature": data["hourly"]["temperature_2m"],
        "humidity": data["hourly"]["relative_humidity_2m"],
        "precipitation": data["hourly"]["precipitation"],
        "windspeed": data["hourly"]["windspeed_10m"]
    })
    df["timestamp"] = df["timestamp"].dt.tz_localize(None)
    return df


async def fetch_forecast_weather_data_hourly():
    """Fetch hourly weather forecast from Open-Meteo for the next 24 hours."""
    # Check cache first (cache for 15 minutes to avoid hitting API repeatedly)
    cache_key = "weather_forecast"
    now = datetime.now()
    
    if cache_key in WEATHER_FORECAST_CACHE:
        cached_time = WEATHER_CACHE_TIMESTAMP.get(cache_key)
        if cached_time and (now - cached_time).total_seconds() < 900:  # 15 minutes
            logging.debug("Using cached weather forecast")
            return WEATHER_FORECAST_CACHE[cache_key].copy()
    
    logging.info("Fetching fresh weather forecast from Open-Meteo")
    lat, lon = 37.9838, 23.7275  # Athens, Greece
    url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        f"&hourly=temperature_2m,relative_humidity_2m,precipitation,windspeed_10m"
        f"&forecast_days=2"
        f"&past_days=3"
        f"&timezone=Europe%2FAthens"
    )

    async with httpx.AsyncClient() as client:
        response = await client.get(url)
        response.raise_for_status()
        data = response.json()

    df = pd.DataFrame({
        "timestamp": pd.to_datetime(data["hourly"]["time"]),
        "temperature": data["hourly"]["temperature_2m"],
        "humidity": data["hourly"]["relative_humidity_2m"],
        "precipitation": data["hourly"]["precipitation"],
        "windspeed": data["hourly"]["windspeed_10m"]
    })
    df["timestamp"] = df["timestamp"].dt.tz_localize(None)
    
    # Cache the result
    WEATHER_FORECAST_CACHE[cache_key] = df.copy()
    WEATHER_CACHE_TIMESTAMP[cache_key] = now
    
    return df


def get_minio_paths_for_house_24h(device_id: str):
    """Get MinIO paths for house 24h weather model artifacts."""
    prefix = f"{device_id.lower().replace('_', '-')}"
    return {
        "model": f"{prefix}_gru_recursive_24h_weather.h5",
        "mae": f"{prefix}_mae_recursive_24h_weather.pkl",
        "scaler_target": f"{prefix}_scaler_target_24h_weather.pkl",
        "scaler_features": f"{prefix}_scaler_features_24h_weather.pkl",
        "feature_names": f"{prefix}_feature_columns_24h_weather.pkl"
    }


@app.post("/train/house/{device_id}/24h-recursive-weather", tags=["Individual 24h Forecast with Weather"])
async def train_house_24h_recursive_weather(device_id: str):
    """
    ---
    ### Description:
    Train a 24-hour ahead recursive forecasting model for an individual household device
    using both historical energy consumption and weather data from Open-Meteo.

    This model predicts one hour at a time (recursive) for the next 24 hours, incorporating
    temperature, humidity, precipitation, and wind speed as additional features.

    ---
    ### Model Architecture:
    - **Type**: Sequential Bidirectional GRU
    - **Layers**:
      - Bidirectional GRU(200, return_sequences=True)
      - Bidirectional GRU(100, return_sequences=True)
      - Bidirectional GRU(100, return_sequences=False)
      - Dropout(0.3)
      - Dense(1)
    - **Optimizer**: Adam (learning_rate=0.001)
    - **Loss**: Mean Squared Error
    - **Input**: 48 hours of historical data (energy + weather features)
    - **Output**: 1-step ahead (recursive for 24 hours)

    ---
    ### Weather Data:
    - **Source**: Open-Meteo API (Athens, Greece)
    - **Features**: Temperature (°C), Humidity (%), Precipitation (mm), Wind Speed (m/s)
    - **Coordinates**: 37.9838°N, 23.7275°E

    ---
    ### Returns:
    ```json
    {
      "message": "House 24h weather model trained successfully on hedge-iot-01",
      "version": "20260702_143045",
      "trained_on_device": "hedge-iot-01",
      "mse": 0.0123,
      "mae": 0.0821,
      "r2": 0.9134,
      "mape": 3.45
    }
    ```

    ---
    ### Notes:
    - Model is device-agnostic and saved as generic "house_24h" type
    - Can be applied to any household device
    - Requires at least 48 hours of historical data
    - Weather data is automatically fetched and merged with energy data
    """
    try:
        # Fetch energy data for device
        df = await fetch_hourly_data_for_device(device_id)
        if len(df) < LOOK_BACK + 1:
            return {"error": f"Not enough data for device {device_id}. Need at least {LOOK_BACK + 1} hours."}

        df["hour"] = pd.to_datetime(df["hour"]).dt.tz_localize(None)
        
        # Fetch weather data
        start_date = df["hour"].min().strftime("%Y-%m-%d")
        end_date = df["hour"].max().strftime("%Y-%m-%d")
        weather_df = await fetch_historical_weather_data_hourly(start_date, end_date)
        
        # Merge energy and weather data
        df = df.merge(weather_df, left_on="hour", right_on="timestamp", how="inner")
        df.drop(columns=["timestamp"], inplace=True, errors="ignore")
        
        if len(df) < LOOK_BACK + 1:
            return {"error": f"Not enough merged data after weather join. Need at least {LOOK_BACK + 1} hours."}

        df.set_index("hour", inplace=True)
        df = df.sort_index()
        
        # Feature engineering
        df["energy_usage"] = pd.to_numeric(df["energy_usage"], errors="coerce")
        df = df.fillna(method="ffill")
        
        # Rolling features
        df["rolling_mean_6h"] = df["energy_usage"].rolling(window=6, min_periods=1).mean()
        df["rolling_std_6h"] = df["energy_usage"].rolling(window=6, min_periods=1).std()
        
        # Lag features
        df["lag_1h"] = df["energy_usage"].shift(1)
        df["lag_3h"] = df["energy_usage"].shift(3)
        df["lag_6h"] = df["energy_usage"].shift(6)
        df["lag_12h"] = df["energy_usage"].shift(12)
        df["lag_24h"] = df["energy_usage"].shift(24)
        
        # Temporal features
        df["hour"] = df.index.hour
        df["day_of_week"] = df.index.dayofweek
        df["month"] = df.index.month
        df["day"] = df.index.day
        df["is_weekend"] = df["day_of_week"].apply(lambda x: 1 if x >= 5 else 0)
        
        df.dropna(inplace=True)
        
        if len(df) < LOOK_BACK + 1:
            return {"error": "Not enough data after feature engineering"}

        # Scale data
        target_scaler_24h = MinMaxScaler()
        feature_scaler_24h = MinMaxScaler()
        
        feature_columns = df.columns.tolist()
        feature_cols_only = [col for col in feature_columns if col != "energy_usage"]
        
        df[["energy_usage"]] = target_scaler_24h.fit_transform(df[["energy_usage"]])
        df[feature_cols_only] = feature_scaler_24h.fit_transform(df[feature_cols_only])
        
        # Create sequences
        X, y = [], []
        for i in range(LOOK_BACK, len(df)):
            X.append(df.iloc[i-LOOK_BACK:i].values)
            y.append(df["energy_usage"].iloc[i])
        
        X = np.array(X)
        y = np.array(y)
        
        # Train/validation split
        split_idx = int(len(X) * 0.9)
        X_train, y_train = X[:split_idx], y[:split_idx]
        X_val, y_val = X[split_idx:], y[split_idx:]
        
        # Build model
        model = Sequential([
            Bidirectional(GRU(200, activation='tanh', return_sequences=True), 
                         input_shape=(LOOK_BACK, X.shape[2])),
            Bidirectional(GRU(100, activation='tanh', return_sequences=True)),
            Bidirectional(GRU(100, activation='tanh', return_sequences=False)),
            Dropout(0.3),
            Dense(1)
        ])
        model.compile(optimizer=Adam(learning_rate=0.001), loss='mean_squared_error')
        
        early_stopping = EarlyStopping(monitor='val_loss', patience=10, restore_best_weights=True)
        model.fit(X_train, y_train, epochs=50, batch_size=4, validation_data=(X_val, y_val), 
                 callbacks=[early_stopping], verbose=0)
        
        # Evaluate
        y_pred_val = model.predict(X_val, verbose=0)
        y_pred_val_inv = target_scaler_24h.inverse_transform(y_pred_val.reshape(-1, 1)).flatten()
        y_val_inv = target_scaler_24h.inverse_transform(y_val.reshape(-1, 1)).flatten()
        
        mse = mean_squared_error(y_val_inv, y_pred_val_inv)
        mae = mean_absolute_error(y_val_inv, y_pred_val_inv)
        r2 = r2_score(y_val_inv, y_pred_val_inv)
        mape = mean_absolute_percentage_error(y_val_inv, y_pred_val_inv) * 100
        
        # Save model bytes
        with NamedTemporaryFile(suffix=".h5", delete=True) as tmp:
            model.save(tmp.name)
            tmp.seek(0)
            model_bytes = tmp.read()
        
        # Generate version and save versioned model
        version = get_version_timestamp()
        
        model_data = {
            "model": model_bytes,
            "scaler_target": target_scaler_24h,
            "scaler_features": feature_scaler_24h,
            "feature_columns": feature_columns,
            "mae": mae
        }
        
        metadata = {
            "version": version,
            "model_type": "house_24h",
            "device_id": device_id,
            "trained_on_device": device_id,
            "trained_at": datetime.now().isoformat(),
            "look_back": LOOK_BACK,
            "forecast_horizon": 24,
            "mse": round(mse, 4),
            "mae": round(mae, 4),
            "r2": round(r2, 4),
            "mape": round(mape, 2),
            "architecture": "Bidirectional GRU(200,100,100) + Dropout(0.3) + Dense(1)",
            "weather_features": ["temperature", "humidity", "precipitation", "windspeed"],
            "location": "Athens, Greece (37.9838°N, 23.7275°E)"
        }
        
        await save_model_version("house_24h", version, model_data, metadata)
        await set_active_model_version("house_24h", version)
        
        return {
            "message": f"House 24h weather model trained successfully on {device_id}",
            "version": version,
            "trained_on_device": device_id,
            "mse": round(mse, 4),
            "mae": round(mae, 4),
            "r2": round(r2, 4),
            "mape": round(mape, 2)
        }
        
    except Exception as e:
        return {"error": str(e)}


@app.get("/forecast/house/{device_id}/24h-recursive-weather", tags=["Individual 24h Forecast with Weather"])
async def forecast_house_24h_recursive_weather(
    device_id: str,
    date: str = Query(None, description="Forecast date in YYYY-MM-DD format (defaults to tomorrow)"),
    model_version: str = Query(None, description="Optional: specific model version to use (timestamp format)")
):
    """
    ---
    ### Description:
    Generate a 24-hour ahead recursive forecast for an individual household device using
    trained GRU model with weather data from Open-Meteo.

    This endpoint performs recursive prediction: each predicted hour is fed back as input
    for the next prediction, continuing for 24 steps.

    ---
    ### Parameters:
    - **device_id**: The device ID to forecast (can be different from training device)
    - **model_version**: Optional specific model version (e.g., "20260702_143045")

    ---
    ### Model Architecture (for sharing with partners):
    ```python
    model = Sequential([
        Bidirectional(GRU(200, activation='tanh', return_sequences=True), 
                     input_shape=(48, num_features)),
        Bidirectional(GRU(100, activation='tanh', return_sequences=True)),
        Bidirectional(GRU(100, activation='tanh', return_sequences=False)),
        Dropout(0.3),
        Dense(1)
    ])
    model.compile(
        optimizer=Adam(learning_rate=0.001), 
        loss='mean_squared_error'
    )
    ```

    **Input Features:**
    - Energy usage (kWh) with lag features (1h, 3h, 6h, 12h, 24h)
    - Rolling statistics (6h mean, 6h std)
    - Weather: temperature (°C), humidity (%), precipitation (mm), wind speed (m/s)
    - Temporal: hour, day_of_week, month, day, is_weekend

    **Training Details:**
    - Look-back window: 48 hours
    - Forecast horizon: 24 hours (recursive)
    - Early stopping: patience=10 on validation loss
    - Data split: 90% train, 10% validation
    - Batch size: 4
    - Max epochs: 50

    ---
    ### Returns:
    ```json
    {
      "model_info": {
        "version": "20260702_143045",
        "trained_on_device": "hedge-iot-01",
        "applied_to_device": "hedge-iot-01"
      },
      "forecast": [
        {
          "timestamp": "2026-07-02 15:00:00",
          "forecasted_energy_usage": 0.245,
          "lower_bound": 0.163,
          "upper_bound": 0.327
        },
        ...
      ]
    }
    ```

    ---
    ### Notes:
    - Weather forecast is automatically fetched from Open-Meteo API
    - Model is device-agnostic (can forecast any device with the same model)
    - Uncertainty bounds based on MAE from training
    - Coordinates: Athens, Greece (37.9838°N, 23.7275°E)
    """
    try:
        logging.info(f"Starting forecast for device {device_id}, date={date}")
        
        # Parse target forecast date (defaults to tomorrow)
        if date:
            try:
                target_date = datetime.strptime(date, "%Y-%m-%d").date()
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")
        else:
            target_date = (datetime.now() + timedelta(days=1)).date()
        
        logging.info(f"Target forecast date: {target_date}")
        
        # Determine which version to use
        version_to_use = model_version if model_version else await get_active_model_version("house_24h")
        if not version_to_use:
            raise HTTPException(status_code=404, detail="No active model version found for house_24h")
        
        logging.info(f"Using model version: {version_to_use}")
        
        # Check model cache first
        cache_key = f"house_24h_{version_to_use}"
        if cache_key in FORECAST_MODEL_CACHE:
            logging.info(f"Using cached model for {cache_key}")
            cached = FORECAST_MODEL_CACHE[cache_key]
            model = cached["model"]
            target_scaler = cached["target_scaler"]
            feature_scaler = cached["feature_scaler"]
            feature_columns = cached["feature_columns"]
            trained_on_device = cached["trained_on_device"]
            mae = cached["mae"]
        else:
            # Load model and artifacts from versioned paths
            logging.info("Loading model and artifacts from MinIO...")
            base_path = f"models/house_24h/versions/{version_to_use}"
            
            try:
                model = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_model.h5")
                target_scaler = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_scaler_target.pkl")
                feature_scaler = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_scaler_features.pkl")
                feature_columns = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_feature_columns.pkl")
                logging.info("Model artifacts loaded successfully")
            except Exception as e:
                logging.error(f"Error loading model artifacts: {e}")
                raise HTTPException(status_code=404, detail=f"Model artifacts not found: {str(e)}")
            
            # Get metadata for trained device info
            try:
                metadata_json = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_metadata.json")
                metadata = json.loads(metadata_json.decode('utf-8') if isinstance(metadata_json, bytes) else metadata_json)
                trained_on_device = metadata.get("trained_on_device", "unknown")
                mae = metadata.get("mae", 0.1)
            except:
                trained_on_device = "unknown"
                mae = 0.1
            
            # Cache the loaded model
            FORECAST_MODEL_CACHE[cache_key] = {
                "model": model,
                "target_scaler": target_scaler,
                "feature_scaler": feature_scaler,
                "feature_columns": feature_columns,
                "trained_on_device": trained_on_device,
                "mae": mae
            }
            logging.info(f"Model cached as {cache_key}")
        
        # Fetch recent energy data
        df = await fetch_hourly_data_for_device(device_id)
        if len(df) < LOOK_BACK:
            raise HTTPException(status_code=400, detail=f"Not enough data for device {device_id}. Need at least {LOOK_BACK} hours.")
        
        df["hour"] = pd.to_datetime(df["hour"]).dt.tz_localize(None)
        
        # Fetch historical weather
        start_date = df["hour"].min().strftime("%Y-%m-%d")
        end_date = df["hour"].max().strftime("%Y-%m-%d")
        weather_df = await fetch_historical_weather_data_hourly(start_date, end_date)
        
        # Merge
        df = df.merge(weather_df, left_on="hour", right_on="timestamp", how="inner")
        df.drop(columns=["timestamp"], inplace=True, errors="ignore")
        df.set_index("hour", inplace=True)
        df = df.sort_index()
        
        # Feature engineering (same as training)
        df["energy_usage"] = pd.to_numeric(df["energy_usage"], errors="coerce")
        df = df.fillna(method="ffill")
        df["rolling_mean_6h"] = df["energy_usage"].rolling(window=6, min_periods=1).mean()
        df["rolling_std_6h"] = df["energy_usage"].rolling(window=6, min_periods=1).std()
        df["lag_1h"] = df["energy_usage"].shift(1)
        df["lag_3h"] = df["energy_usage"].shift(3)
        df["lag_6h"] = df["energy_usage"].shift(6)
        df["lag_12h"] = df["energy_usage"].shift(12)
        df["lag_24h"] = df["energy_usage"].shift(24)
        df["hour"] = df.index.hour
        df["day_of_week"] = df.index.dayofweek
        df["month"] = df.index.month
        df["day"] = df.index.day
        df["is_weekend"] = df["day_of_week"].apply(lambda x: 1 if x >= 5 else 0)
        df.dropna(inplace=True)
        
        if len(df) < LOOK_BACK:
            raise HTTPException(status_code=400, detail="Not enough data after feature engineering")
        
        # Get weather forecast for target date
        forecast_start = datetime.combine(target_date, datetime.min.time())
        weather_forecast = await fetch_forecast_weather_data_hourly()
        
        # Scale recent data
        feature_cols_only = [col for col in feature_columns if col != "energy_usage"]
        df_scaled = df.copy()
        df_scaled[["energy_usage"]] = target_scaler.transform(df[["energy_usage"]])
        df_scaled[feature_cols_only] = feature_scaler.transform(df[feature_cols_only])
        
        # Start recursive forecasting
        current_input = df_scaled.iloc[-LOOK_BACK:][feature_columns].values
        predictions = []
        timestamps = []
        
        # Generate timestamps starting from target date at 00:00
        forecast_start_dt = datetime.combine(target_date, datetime.min.time())
        energy_idx = feature_columns.index("energy_usage")
        
        for step in range(24):
            # Predict next hour
            pred_scaled = model.predict(current_input.reshape(1, LOOK_BACK, -1), verbose=0)[0, 0]
            pred = target_scaler.inverse_transform([[pred_scaled]])[0, 0]
            predictions.append(pred)
            
            # Next timestamp (starting from target date 00:00)
            next_timestamp = forecast_start_dt + timedelta(hours=step)
            timestamps.append(next_timestamp)
            
            # Update input window for next prediction
            # Get weather forecast for next_timestamp
            weather_row = weather_forecast[weather_forecast["timestamp"] == next_timestamp]
            if not weather_row.empty:
                temp = weather_row["temperature"].iloc[0]
                humidity = weather_row["humidity"].iloc[0]
                precip = weather_row["precipitation"].iloc[0]
                wind = weather_row["windspeed"].iloc[0]
            else:
                # Use last known values if forecast not available
                temp = df["temperature"].iloc[-1]
                humidity = df["humidity"].iloc[-1]
                precip = df["precipitation"].iloc[-1]
                wind = df["windspeed"].iloc[-1]
            
            # Create new feature vector (simplified - in production, update all features properly)
            new_row = current_input[-1].copy()
            new_row[energy_idx] = pred_scaled
            
            # Update temporal features
            hour_idx = feature_columns.index("hour") if "hour" in feature_columns else None
            if hour_idx:
                new_row[hour_idx] = next_timestamp.hour / 23.0  # normalized
            
            # Shift window
            current_input = np.roll(current_input, -1, axis=0)
            current_input[-1] = new_row
        
        return {
            "model_info": {
                "version": version_to_use,
                "trained_on_device": trained_on_device,
                "applied_to_device": device_id,
                "architecture": "Bidirectional GRU(200,100,100) + Dropout(0.3) + Dense(1)",
                "weather_source": "Open-Meteo (Athens, Greece)"
            },
            "forecast": [
                {
                    "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                    "forecasted_energy_usage": round(float(pred), 4),
                    "lower_bound": round(float(pred - mae), 4),
                    "upper_bound": round(float(pred + mae), 4)
                }
                for ts, pred in zip(timestamps, predictions)
            ]
        }
        
    except HTTPException:
        raise
    except Exception as e:
        error_details = f"Type: {type(e).__name__}, Message: {str(e)}, Args: {e.args}"
        logging.error(f"Error in forecast for device {device_id}: {error_details}")
        raise HTTPException(status_code=500, detail=f"Forecast error: {error_details}")


###################################################################
# == Global Household Model (single model, all households) =======
###################################################################

async def fetch_hourly_data_all_households(device_ids: Optional[List[str]] = None) -> pd.DataFrame:
    """Fetch hourly energy data for multiple devices at once (long format: hour, device_id, energy_usage)."""
    devices = device_ids if device_ids else list(MONITORED_METERS)
    query = """
    SELECT hour, device_id, SUM(energy_usage)/1000 AS energy_usage
    FROM hourly_data
    WHERE relay = 0 AND device_id = ANY($1::text[])
    GROUP BY hour, device_id
    ORDER BY device_id, hour;
    """
    conn = await asyncpg.connect(**DB_SETTINGS)
    rows = await conn.fetch(query, devices)
    await conn.close()
    return pd.DataFrame(rows, columns=["hour", "device_id", "energy_usage"])


def build_household_features(df: pd.DataFrame) -> pd.DataFrame:
    """Adds per-household lag/rolling/calendar features without leaking across household boundaries."""
    df = df.copy()
    df["hour"] = pd.to_datetime(df["hour"])
    df = df.sort_values(["device_id", "hour"])

    def _per_household(g: pd.DataFrame) -> pd.DataFrame:
        g = g.set_index("hour").sort_index()
        g["energy_usage"] = pd.to_numeric(g["energy_usage"], errors="coerce").ffill()
        g["lag_1h"] = g["energy_usage"].shift(1)
        g["lag_3h"] = g["energy_usage"].shift(3)
        g["lag_6h"] = g["energy_usage"].shift(6)
        g["lag_24h"] = g["energy_usage"].shift(24)
        g["lag_48h"] = g["energy_usage"].shift(48)
        g["lag_168h"] = g["energy_usage"].shift(168)
        g["rolling_mean_24h"] = g["energy_usage"].rolling(window=24, min_periods=1).mean()
        g["rolling_std_24h"] = g["energy_usage"].rolling(window=24, min_periods=1).std().fillna(0)
        g["rolling_max_24h"] = g["energy_usage"].rolling(window=24, min_periods=1).max()
        g["rolling_min_24h"] = g["energy_usage"].rolling(window=24, min_periods=1).min()
        return g.reset_index()

    df = df.groupby("device_id", group_keys=False).apply(_per_household)

    df["hour_of_day"] = df["hour"].dt.hour
    df["day_of_week"] = df["hour"].dt.dayofweek
    df["month"] = df["hour"].dt.month
    df["day"] = df["hour"].dt.day
    df["is_weekend"] = df["day_of_week"].apply(lambda x: 1 if x >= 5 else 0)

    df.dropna(inplace=True)
    return df


def build_household_encoder(device_ids: List[str]) -> Dict[str, int]:
    """Maps device_id -> embedding index. Index 0 is reserved for unseen households at inference."""
    unique_ids = sorted(set(device_ids))
    return {device_id: idx + 1 for idx, device_id in enumerate(unique_ids)}


def smape(actual: np.ndarray, predicted: np.ndarray) -> float:
    """
    Symmetric MAPE, bounded to [0, 200%]. Regular MAPE divides by the actual value alone, which
    explodes to absurd numbers when actual consumption is near zero (common for households at
    certain hours) - sMAPE divides by (|actual|+|predicted|)/2 instead, avoiding that blowup.
    """
    denom = (np.abs(actual) + np.abs(predicted)) / 2.0
    denom = np.where(denom < 1e-6, 1e-6, denom)
    return float(np.mean(np.abs(actual - predicted) / denom)) * 100


def split_household_sequences(
    df: pd.DataFrame, feature_cols: List[str], look_back: int, val_frac: float = 0.1,
    stride: int = 4, max_samples_per_household: int = 1500, seed: int = 13
):
    """
    Builds (sequence, household_idx, target) samples per household without crossing household
    boundaries, chronologically splitting each household's own samples into train/val so
    validation is a genuine forward-looking rolling split per household.

    `stride` skips hours between windows and `max_samples_per_household` randomly subsamples
    beyond that cap - both exist purely to bound memory when training across many households
    (one window per hour per household otherwise explodes into tens of GB).
    """
    rng = np.random.default_rng(seed)
    X_train, hh_train, y_train = [], [], []
    X_val, hh_val, y_val = [], [], []

    for _, g in df.groupby("device_id"):
        g = g.sort_values("hour").reset_index(drop=True)
        values = g[feature_cols].values.astype(np.float32)
        targets = g["energy_usage"].values.astype(np.float32)
        household_idx = g["household_idx"].iloc[0]

        n = len(g) - look_back
        if n <= 0:
            continue
        split_idx = max(1, int(n * (1 - val_frac)))

        train_positions = list(range(0, split_idx, stride))
        val_positions = list(range(split_idx, n, stride))

        if len(train_positions) > max_samples_per_household:
            train_positions = sorted(rng.choice(train_positions, size=max_samples_per_household, replace=False))
        val_cap = max(1, max_samples_per_household // 5)
        if len(val_positions) > val_cap:
            val_positions = sorted(rng.choice(val_positions, size=val_cap, replace=False))

        for i in train_positions:
            X_train.append(values[i:i + look_back]); hh_train.append(household_idx); y_train.append(targets[i + look_back])
        for i in val_positions:
            X_val.append(values[i:i + look_back]); hh_val.append(household_idx); y_val.append(targets[i + look_back])

    return (
        np.array(X_train, dtype=np.float32), np.array(hh_train).reshape(-1, 1), np.array(y_train, dtype=np.float32).reshape(-1, 1),
        np.array(X_val, dtype=np.float32), np.array(hh_val).reshape(-1, 1), np.array(y_val, dtype=np.float32).reshape(-1, 1),
    )


def build_household_global_model(look_back: int, num_numeric_features: int, num_households: int, embedding_dim: int = 8):
    """Functional-API model: 2-layer Bidirectional GRU over the sequence input, concatenated with a per-household embedding."""
    seq_input = Input(shape=(look_back, num_numeric_features), name="sequence_input")
    household_input = Input(shape=(1,), name="household_input")

    # +1 to reserve index 0 for households unseen during training
    household_embed = Embedding(input_dim=num_households + 1, output_dim=embedding_dim, name="household_embedding")(household_input)
    household_embed = Flatten()(household_embed)

    x = Bidirectional(GRU(128, activation="tanh", return_sequences=True))(seq_input)
    x = Bidirectional(GRU(64, activation="tanh", return_sequences=False))(x)

    merged = Concatenate()([x, household_embed])
    merged = Dense(64, activation="relu")(merged)
    merged = Dropout(0.3)(merged)
    output = Dense(1)(merged)

    model = Model(inputs=[seq_input, household_input], outputs=output)
    model.compile(optimizer=Adam(learning_rate=0.001), loss="mean_squared_error")
    return model


HOUSEHOLD_GLOBAL_WEATHER_COLS = ["temperature", "humidity", "precipitation", "windspeed"]
HOUSEHOLD_GLOBAL_FEATURE_COLS = (
    ["energy_usage"] +
    ["lag_1h", "lag_3h", "lag_6h", "lag_24h", "lag_48h", "lag_168h",
     "rolling_mean_24h", "rolling_std_24h", "rolling_max_24h", "rolling_min_24h",
     "hour_of_day", "day_of_week", "month", "day", "is_weekend"] +
    HOUSEHOLD_GLOBAL_WEATHER_COLS
)


@app.post("/train/household-global/24h-recursive-weather", tags=["Global Household Forecast (24h + Weather)"])
async def train_household_global_24h_weather(
    device_ids: Optional[List[str]] = Query(None, description="Optional subset of device IDs to train on (defaults to a capped subset of monitored meters)"),
    max_households: int = Query(15, ge=2, le=50, description="Safety cap on number of households trained at once (bounds memory use)"),
    stride: int = Query(2, ge=1, le=24, description="Hours to skip between training windows (higher = less memory, fewer samples)"),
    max_samples_per_household: int = Query(3000, ge=100, le=5000, description="Cap on training windows per household (random subsample beyond this)")
):
    """
    ---
    ### Description:
    Trains **one** (deliberately small) recursive GRU model across multiple households, rather
    than one model per household. Each household is distinguished via a learned embedding (its
    `household_idx`), concatenated with the GRU output before the final Dense layer:

    ```
    Consumption[h, t+1:t+24] = f(past consumption, weather, calendar, household embedding)
    ```

    ---
    ### Features:
    - Household-specific lags: `t-1h, t-3h, t-6h, t-24h, t-48h, t-168h` (168h = 1 week)
    - Household-specific rolling stats: 24h mean/std/max/min
    - Calendar: hour_of_day, day_of_week, month, day, is_weekend
    - Weather: temperature, humidity, precipitation, windspeed (Open-Meteo, Athens)
    - Household embedding: index 0 reserved for households unseen at inference time (fallback)

    ---
    ### Memory safety:
    Building one training window per hour per household for many households/years of history can
    use tens of GB of RAM. `max_households`, `stride`, and `max_samples_per_household` bound this -
    increase them only if your container has enough memory to spare.

    ---
    ### Validation:
    Each household's own timeline is chronologically split (last ~10% held out), so validation
    is a genuine forward-looking rolling split per household - not a random shuffle across
    households. Metrics are reported **both overall and per household**, since a good overall
    metric can hide a handful of poorly-forecast households.

    ---
    ### Returns:
    Overall validation metrics plus the 5 worst-performing households by MAE.
    """
    try:
        devices = (device_ids if device_ids else list(MONITORED_METERS))[:max_households]
        if len(devices) < 2:
            return {"error": "Need at least 2 households to train a meaningful global model"}

        df = await fetch_hourly_data_all_households(devices)
        if df.empty:
            return {"error": "No data found for the given devices"}

        # Need enough per-household history to support the t-168h lag plus the look-back window
        min_hours_needed = HOUSEHOLD_GLOBAL_LOOK_BACK + 168 + 1
        counts = df.groupby("device_id").size()
        valid_devices = counts[counts >= min_hours_needed].index.tolist()
        if len(valid_devices) < 2:
            return {"error": f"Not enough households with sufficient history (need >= {min_hours_needed} hourly records each)"}
        df = df[df["device_id"].isin(valid_devices)]

        df["hour"] = pd.to_datetime(df["hour"]).dt.tz_localize(None)
        start_date = df["hour"].min().strftime("%Y-%m-%d")
        end_date = df["hour"].max().strftime("%Y-%m-%d")
        weather_df = await fetch_historical_weather_data_hourly(start_date, end_date)

        df = df.merge(weather_df, left_on="hour", right_on="timestamp", how="inner")
        df.drop(columns=["timestamp"], inplace=True, errors="ignore")

        df = build_household_features(df)

        household_encoder = build_household_encoder(valid_devices)
        df["household_idx"] = df["device_id"].map(household_encoder)

        target_scaler_hh = MinMaxScaler()
        feature_scaler_hh = MinMaxScaler()

        df[["energy_usage"]] = target_scaler_hh.fit_transform(df[["energy_usage"]])
        feature_cols_only = [c for c in HOUSEHOLD_GLOBAL_FEATURE_COLS if c != "energy_usage"]
        df[feature_cols_only] = feature_scaler_hh.fit_transform(df[feature_cols_only])

        X_train, hh_train, y_train, X_val, hh_val, y_val = split_household_sequences(
            df, HOUSEHOLD_GLOBAL_FEATURE_COLS, HOUSEHOLD_GLOBAL_LOOK_BACK, val_frac=0.1,
            stride=stride, max_samples_per_household=max_samples_per_household
        )

        if len(X_train) == 0 or len(X_val) == 0:
            return {"error": "Not enough sequence samples after windowing/splitting"}

        num_households = len(household_encoder)
        model = build_household_global_model(
            HOUSEHOLD_GLOBAL_LOOK_BACK, len(HOUSEHOLD_GLOBAL_FEATURE_COLS), num_households, HOUSEHOLD_EMBEDDING_DIM
        )

        early_stopping = EarlyStopping(monitor="val_loss", patience=10, restore_best_weights=True)
        model.fit(
            [X_train, hh_train], y_train,
            validation_data=([X_val, hh_val], y_val),
            epochs=50, batch_size=64, callbacks=[early_stopping], verbose=0
        )

        y_pred_val_scaled = model.predict([X_val, hh_val], verbose=0)
        y_pred_val = target_scaler_hh.inverse_transform(y_pred_val_scaled.reshape(-1, 1)).flatten()
        y_val_actual = target_scaler_hh.inverse_transform(y_val.reshape(-1, 1)).flatten()

        # float() casts avoid "Object of type float32 is not JSON serializable" when this
        # gets embedded in the metadata JSON below (metrics are computed on float32 arrays).
        overall_mse = float(mean_squared_error(y_val_actual, y_pred_val))
        overall_mae = float(mean_absolute_error(y_val_actual, y_pred_val))
        overall_r2 = float(r2_score(y_val_actual, y_pred_val))
        overall_mape = smape(y_val_actual, y_pred_val)

        # Per-household evaluation: an aggregate metric can hide a few households with poor forecasts.
        idx_to_device = {idx: device_id for device_id, idx in household_encoder.items()}
        per_household_metrics = {}
        hh_val_flat = hh_val.flatten()
        for idx in np.unique(hh_val_flat):
            mask = hh_val_flat == idx
            if mask.sum() < 2:
                continue
            device_id = idx_to_device.get(int(idx), f"unknown_{idx}")
            actual = y_val_actual[mask]
            pred = y_pred_val[mask]
            per_household_metrics[device_id] = {
                "mae": round(float(mean_absolute_error(actual, pred)), 4),
                "mse": round(float(mean_squared_error(actual, pred)), 4),
                "r2": round(float(r2_score(actual, pred)), 4),
                "mape": round(smape(actual, pred), 2),
                "n_val_samples": int(mask.sum())
            }

        worst_households = sorted(per_household_metrics.items(), key=lambda kv: kv[1]["mae"], reverse=True)[:5]

        with NamedTemporaryFile(suffix=".h5", delete=True) as tmp:
            model.save(tmp.name)
            tmp.seek(0)
            model_bytes = tmp.read()

        version = get_version_timestamp()
        model_data = {
            "model": model_bytes,
            "scaler_target": target_scaler_hh,
            "scaler_features": feature_scaler_hh,
            "feature_columns": HOUSEHOLD_GLOBAL_FEATURE_COLS,
            "mae": overall_mae
        }
        metadata = {
            "version": version,
            "model_type": "household_global_24h",
            "trained_at": datetime.now().isoformat(),
            "num_households": num_households,
            "trained_devices": valid_devices,
            "look_back": HOUSEHOLD_GLOBAL_LOOK_BACK,
            "embedding_dim": HOUSEHOLD_EMBEDDING_DIM,
            "overall_metrics": {
                "mse": round(overall_mse, 4),
                "mae": round(overall_mae, 4),
                "r2": round(overall_r2, 4),
                "mape": round(overall_mape, 2)
            },
            "per_household_metrics": per_household_metrics,
            "worst_performing_households": [{"device_id": d, **m} for d, m in worst_households],
            "architecture": "Bidirectional GRU(128,64) + household Embedding + Dense(64) + Dropout(0.3) + Dense(1)",
            "weather_features": HOUSEHOLD_GLOBAL_WEATHER_COLS,
            "lag_features": ["lag_1h", "lag_3h", "lag_6h", "lag_24h", "lag_48h", "lag_168h"],
            "note": "Household index 0 is reserved for households unseen at inference time (fallback embedding)."
        }

        await save_model_version("household_global_24h", version, model_data, metadata)
        await set_active_model_version("household_global_24h", version)
        await put_object_to_minio(
            MINIO_BUCKET, f"models/household_global_24h/versions/{version}_household_encoder.pkl", household_encoder
        )

        return {
            "message": f"Global household model trained successfully on {num_households} households",
            "version": version,
            "overall_metrics": metadata["overall_metrics"],
            "worst_performing_households": metadata["worst_performing_households"],
            "num_households": num_households
        }

    except Exception as e:
        logging.error(f"Household global training error: {e}")
        return {"error": str(e)}


@app.get("/forecast/household-global/device-ids", tags=["Global Household Forecast (24h + Weather)"])
async def get_household_global_device_ids(
    model_version: str = Query(None, description="Optional model version (defaults to the active version)")
):
    """Return household device IDs represented by the selected global model's embedding."""
    version_to_use = model_version if model_version else await get_active_model_version("household_global_24h")
    if not version_to_use:
        raise HTTPException(status_code=404, detail="No active model version found for household_global_24h")

    encoder_path = f"models/household_global_24h/versions/{version_to_use}_household_encoder.pkl"
    try:
        household_encoder = await get_object_from_minio(MINIO_BUCKET, encoder_path)
    except HTTPException as exc:
        raise HTTPException(
            status_code=404,
            detail=f"Household encoder not found for model version {version_to_use}: {exc.detail}",
        ) from exc

    device_ids = [
        device_id
        for device_id, _ in sorted(household_encoder.items(), key=lambda item: item[1])
    ]
    return {
        "model_version": version_to_use,
        "device_count": len(device_ids),
        "device_ids": device_ids,
    }


@app.get("/forecast/household-global/{device_id}/24h-recursive-weather", tags=["Global Household Forecast (24h + Weather)"])
async def forecast_household_global_24h_weather(
    device_id: str,
    date: str = Query(None, description="Forecast date in YYYY-MM-DD format (defaults to tomorrow)"),
    model_version: str = Query(None, description="Optional: specific model version to use")
):
    """
    ---
    ### Description:
    Generates a 24-hour ahead recursive forecast for one household using the **global**
    household model (one model shared across all households, distinguished via an embedding).

    If `device_id` was not part of training, the model falls back to the reserved "unseen
    household" embedding (index 0) - this still works, but is less accurate than a household
    the model was actually trained on. The response's `model_info.household_seen_during_training`
    flag tells you which case applies.

    ---
    ### Returns:
    24 hourly forecasted values with MAE-based bounds, plus household/model metadata.
    """
    try:
        if date:
            try:
                target_date = datetime.strptime(date, "%Y-%m-%d").date()
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")
        else:
            target_date = (datetime.now() + timedelta(days=1)).date()

        version_to_use = model_version if model_version else await get_active_model_version("household_global_24h")
        if not version_to_use:
            raise HTTPException(status_code=404, detail="No active model version found for household_global_24h")

        cache_key = f"household_global_24h_{version_to_use}"
        if cache_key in FORECAST_MODEL_CACHE:
            cached = FORECAST_MODEL_CACHE[cache_key]
            model = cached["model"]
            target_scaler_hh = cached["target_scaler"]
            feature_scaler_hh = cached["feature_scaler"]
            feature_columns = cached["feature_columns"]
            household_encoder = cached["household_encoder"]
            mae = cached["mae"]
        else:
            base_path = f"models/household_global_24h/versions/{version_to_use}"
            try:
                model = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_model.h5")
                target_scaler_hh = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_scaler_target.pkl")
                feature_scaler_hh = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_scaler_features.pkl")
                feature_columns = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_feature_columns.pkl")
                household_encoder = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_household_encoder.pkl")
            except Exception as e:
                raise HTTPException(status_code=404, detail=f"Model artifacts not found: {str(e)}")

            try:
                metadata_json = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_metadata.json")
                metadata = json.loads(metadata_json.decode("utf-8") if isinstance(metadata_json, bytes) else metadata_json)
                mae = metadata.get("overall_metrics", {}).get("mae", 0.1)
            except Exception:
                mae = 0.1

            FORECAST_MODEL_CACHE[cache_key] = {
                "model": model, "target_scaler": target_scaler_hh, "feature_scaler": feature_scaler_hh,
                "feature_columns": feature_columns, "household_encoder": household_encoder, "mae": mae
            }

        household_seen = device_id in household_encoder
        household_idx = household_encoder.get(device_id, 0)

        look_back = HOUSEHOLD_GLOBAL_LOOK_BACK
        min_history_hours = look_back + 168 + 1

        df = await fetch_hourly_data_for_device(device_id)
        if len(df) < min_history_hours:
            raise HTTPException(
                status_code=400,
                detail=f"Not enough history for {device_id}. Need at least {min_history_hours} hourly records."
            )

        df["hour"] = pd.to_datetime(df["hour"]).dt.tz_localize(None)
        df["energy_usage"] = pd.to_numeric(df["energy_usage"], errors="coerce")
        df = df.sort_values("hour").set_index("hour")
        # Reindex to a continuous hourly grid so t-24h/48h/168h lookups never miss a gap in the source data
        full_hourly_index = pd.date_range(df.index.min(), df.index.max(), freq="h")
        df = df.reindex(full_hourly_index)
        df["energy_usage"] = df["energy_usage"].ffill().bfill()

        weather_forecast = await fetch_forecast_weather_data_hourly()
        weather_combined = weather_forecast.set_index("timestamp")[HOUSEHOLD_GLOBAL_WEATHER_COLS]
        weather_combined = weather_combined[~weather_combined.index.duplicated(keep="last")].sort_index()
        weather_ffilled = weather_combined.ffill()

        # Raw (unscaled) energy history, extended with predictions during recursion, keyed by timestamp
        energy_buffer = df["energy_usage"].copy()

        def build_row(ts):
            def lag(hours):
                return energy_buffer.get(ts - timedelta(hours=hours), np.nan)

            window = energy_buffer[(energy_buffer.index > ts - timedelta(hours=24)) & (energy_buffer.index <= ts - timedelta(hours=1))]

            row = {
                "energy_usage": energy_buffer.get(ts, np.nan),
                "lag_1h": lag(1), "lag_3h": lag(3), "lag_6h": lag(6),
                "lag_24h": lag(24), "lag_48h": lag(48), "lag_168h": lag(168),
                "rolling_mean_24h": window.mean() if len(window) else np.nan,
                "rolling_std_24h": window.std() if len(window) > 1 else 0.0,
                "rolling_max_24h": window.max() if len(window) else np.nan,
                "rolling_min_24h": window.min() if len(window) else np.nan,
                "hour_of_day": ts.hour, "day_of_week": ts.weekday(), "month": ts.month,
                "day": ts.day, "is_weekend": 1 if ts.weekday() >= 5 else 0,
            }
            for wc in HOUSEHOLD_GLOBAL_WEATHER_COLS:
                row[wc] = weather_ffilled[wc].get(ts, weather_ffilled[wc].iloc[-1])
            return row

        last_ts = df.index.max()
        window_rows = [build_row(last_ts - timedelta(hours=i)) for i in range(look_back - 1, -1, -1)]
        window_df = pd.DataFrame(window_rows)[feature_columns]

        # Safety net: any row (initial window or a recursively-built future row) missing a lag/rolling
        # value (e.g. too little history for t-168h, or a weather gap) gets the column median instead
        # of NaN - NaN/Infinity would otherwise crash JSON serialization of the response.
        column_fallbacks = window_df.median(numeric_only=True)
        window_df = window_df.fillna(column_fallbacks).fillna(0)

        feature_cols_only = [c for c in feature_columns if c != "energy_usage"]
        window_scaled = window_df.copy()
        window_scaled[["energy_usage"]] = target_scaler_hh.transform(window_df[["energy_usage"]])
        window_scaled[feature_cols_only] = feature_scaler_hh.transform(window_df[feature_cols_only])
        current_input = window_scaled[feature_columns].values

        hh_input = np.array([[household_idx]])

        predictions = []
        timestamps = []
        forecast_start_dt = datetime.combine(target_date, datetime.min.time())

        for step in range(24):
            pred_scaled = model.predict([current_input.reshape(1, look_back, -1), hh_input], verbose=0)[0, 0]
            pred = target_scaler_hh.inverse_transform([[pred_scaled]])[0, 0]

            next_ts = forecast_start_dt + timedelta(hours=step)
            predictions.append(pred)
            timestamps.append(next_ts)

            energy_buffer.loc[next_ts] = pred

            new_row = build_row(next_ts)
            new_row_df = pd.DataFrame([new_row])[feature_columns]
            new_row_df = new_row_df.fillna(column_fallbacks).fillna(0)
            new_row_scaled = new_row_df.copy()
            new_row_scaled[["energy_usage"]] = target_scaler_hh.transform(new_row_df[["energy_usage"]])
            new_row_scaled[feature_cols_only] = feature_scaler_hh.transform(new_row_df[feature_cols_only])

            current_input = np.roll(current_input, -1, axis=0)
            current_input[-1] = new_row_scaled[feature_columns].values[0]

        return {
            "model_info": {
                "version": version_to_use,
                "num_households_trained": len(household_encoder),
                "household_seen_during_training": household_seen,
                "household_embedding_index": int(household_idx),
                "architecture": "Bidirectional GRU(128,64) + household Embedding + Dense(64) + Dropout(0.3) + Dense(1)",
                "weather_source": "Open-Meteo (Athens, Greece)"
            },
            "forecast": [
                {
                    "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                    "forecasted_energy_usage": round(float(pred), 4),
                    "lower_bound": round(float(pred - mae), 4),
                    "upper_bound": round(float(pred + mae), 4)
                }
                for ts, pred in zip(timestamps, predictions)
            ]
        }

    except HTTPException:
        raise
    except Exception as e:
        error_details = f"Type: {type(e).__name__}, Message: {str(e)}, Args: {e.args}"
        logging.error(f"Household global forecast error for {device_id}: {error_details}")
        raise HTTPException(status_code=500, detail=f"Forecast error: {error_details}")


@app.get("/analytics/energy-consumption-summary", tags=["Analytics and Reporting"])
async def energy_consumption_summary(
    days: int = Query(30, ge=7, le=365, description="Number of days to analyze")
):
    """
    **Energy Consumption Summary**
    
    Fast aggregated energy consumption analysis by daily, weekly, and monthly intervals.
    Optimized for quick portfolio insights.
    
    **Returns:**
    - Daily, weekly, and monthly totals in kWh
    - Statistical summary (mean, min, max)
    - Growth trends
    
    **Use Cases:**
    - Quick portfolio health check
    - Billing verification
    - Consumption trend analysis
    """
    df = await fetch_quarterly_data_df()
    df["quarter"] = pd.to_datetime(df["quarter"])
    df.set_index("quarter", inplace=True)
    
    df = df.tail(days * 96)  # 96 intervals per day

    daily = df.resample("D")["energy_usage"].sum()
    weekly = df.resample("W")["energy_usage"].sum()
    monthly = df.resample("M")["energy_usage"].sum()

    return {
        "period_analyzed_days": days,
        "daily_kWh": daily.round(2).to_dict(),
        "weekly_kWh": weekly.round(2).to_dict(),
        "monthly_kWh": monthly.round(2).to_dict(),
        "summary_statistics": {
            "daily_average_kwh": round(daily.mean(), 2),
            "daily_min_kwh": round(daily.min(), 2),
            "daily_max_kwh": round(daily.max(), 2),
            "total_kwh": round(df["energy_usage"].sum(), 2)
        }
    }

@app.get("/analytics/peak-demand", tags=["Analytics and Reporting"])
async def peak_demand(
    days: int = Query(30, ge=7, le=365, description="Analysis period in days")
):
    """
    **Peak Demand Analysis**
    
    Identifies maximum aggregated demand with context:
    - Peak power in kW (converted from 15-min kWh)
    - When it occurred (time, day, season)
    - Top 10 peak events
    - Demand charge implications
    
    **Use Cases:**
    - Capacity planning
    - Demand charge management
    - Peak shaving opportunities
    - Grid constraint identification
    """
    df = await fetch_quarterly_data_df()
    df["quarter"] = pd.to_datetime(df["quarter"])
    df.set_index("quarter", inplace=True)
    
    # Recent data only for speed
    df = df.tail(days * 96)
    df["demand_kw"] = df["energy_usage"] * 4
    
    peak_row = df["demand_kw"].idxmax()
    peak_kw = df["demand_kw"].max()
    
    # Top 10 peaks
    top_peaks = df.nlargest(10, "demand_kw")[["demand_kw"]].copy()
    top_peaks["timestamp"] = top_peaks.index.strftime("%Y-%m-%d %H:%M:%S")

    return {
        "peak_demand": {
            "timestamp": peak_row.strftime("%Y-%m-%d %H:%M:%S"),
            "peak_kw": round(peak_kw, 2),
            "hour_of_day": peak_row.hour,
            "day_of_week": peak_row.strftime("%A"),
            "estimated_demand_charge_eur": round(peak_kw * 8, 2)
        },
        "top_10_peaks": top_peaks.to_dict(orient="records"),
        "analysis_period_days": days
    }

@app.get("/analytics/load-profile", tags=["Analytics and Reporting"])
async def load_profile(
    days: int = Query(30, ge=7, le=365, description="Analysis period")
):
    """
    **Load Profile Analysis**
    
    Reveals consumption patterns by hour and day of week in kW.
    Identifies peak hours, baseload, and weekly patterns.
    
    **Returns:**
    - Hourly average profile (0-23h)
    - Weekday patterns (Mon-Sun)
    - Peak/off-peak identification
    - Load shape classification
    
    **Applications:**
    - Time-of-use optimization
    - Demand response scheduling
    - Load forecasting
    - Customer behavior analysis
    """
    df = await fetch_quarterly_data_df()
    df["quarter"] = pd.to_datetime(df["quarter"])
    df = df.tail(days * 96)
    
    df["hour"] = df["quarter"].dt.hour
    df["dayofweek"] = df["quarter"].dt.dayofweek
    df["demand_kw"] = df["energy_usage"] * 4

    hour_avg = df.groupby("hour")["demand_kw"].mean().round(2)
    dow_avg = df.groupby("dayofweek")["demand_kw"].mean().round(2)
    
    # Peak identification
    peak_hours = hour_avg.nlargest(3).index.tolist()
    off_peak_hours = hour_avg.nsmallest(3).index.tolist()

    return {
        "hourly_profile_kw": hour_avg.to_dict(),
        "daily_profile_kw": {str(k): v for k, v in dow_avg.items()},
        "patterns": {
            "peak_hours": peak_hours,
            "off_peak_hours": off_peak_hours,
            "peak_to_offpeak_ratio": round(hour_avg.max() / hour_avg.min(), 2),
            "weekday_vs_weekend": {
                "weekday_avg_kw": round(dow_avg[:5].mean(), 2),
                "weekend_avg_kw": round(dow_avg[5:].mean(), 2)
            }
        },
        "analysis_period_days": days
    }


MONITORED_METERS = ('daf0e971-f919-4de0-9dd8-53abc323b945', 'epu-03', 'hedge-iot-19', 'hedge-iot-01',
                            'hedge-iot-04', 'hedge-iot-xx2', 'hedge-iot-17', 'hedge-iot-athens1', 'hedge-iot-home1',
                            'epu-05', 'hedge-iot-bellos', 'hedge-iot-test', '23ba21ae-7a5f-483e-8fae-c6e10578b31a',
                            'metabuild-01', 'metabuild-03', 'metabuild-05', 'metabuild-07', 'metabuild-09', 
                            'epu-01', 'epu-02', '10d1b9b8-2150-4a69-a41c-7b6be97ee223', 'metabuild-11', 'epu-04',
                            'epu-07', 'epu-09', 'epu-8', 'epu-10', '6dd0a020-18ea-4179-9aa3-15126cef63b2',
                            '4e642813-49ad-48ee-8621-2bf16eb62a58', '5733e4e4-66d5-4ef6-b045-da54bb8e897c',
                            'ffb85c1e-67c6-44e0-a2cf-6739d2723c95', '33a119a0-b27f-4844-8bfc-b06f30bdf66e',
                            '84e316bd-57b7-4f6d-97d9-c5a4cd318d47', 'f67fec2d-2282-4d9e-b1b5-28e546f0b455',
                            '4e01a0d1-0e8f-483c-a044-56a234804503', '364614de-5d29-458e-92bf-01a74cfb7635',
                            '72400516-d0f1-4057-8e9d-9ecca246d3e2', '5ca921db-4092-4deb-964c-72382630ad8e',
                            '60103080-72bf-4579-a196-1acb188dec98', '9d75dec4-7ba0-44e9-9f12-4ad533c18747',
                            '70bf2fdc-1f77-4859-8e8f-58fcf6fa26b6', '70b02558-3a2c-4ac8-90b4-10967a1ec24e',
                            '6f056ef8-5d81-40e1-8588-2f8257ceb6b3', '0312a2f6-ac0b-40ec-9251-f711fb2c3e59',
                            '7529f67b-c58f-4f79-ab81-f29f25767809', '60494cd3-c6ff-471c-a3a5-511c82298afe',
                            'ed4d840a-526e-469b-b5c7-cad20c397bc8', '8001acdd-fd7c-4eb9-a2b2-e51a28d17bdb',
                            '9e8f2433-c8c1-45c3-9899-e4f1ba3f6ce2', 'f2ba050e-4c8a-4ec9-8ae0-248ee33c1666',
                            '6efae96d-bab6-41b9-a45c-a9a3cff64cb0', '73f22e74-9351-4722-8967-5796fb741b69',
                            'df5904db-96e9-4a1f-8a58-7acca91069c7', '1262edd4-111b-4229-9dc8-40cef94a9014',
                            'ea5e28e4-11e3-4ebe-b222-4e7188fcd3ef', '6db3fb5f-4342-4953-b30a-ef985a04b59d',
                            '0fe85b86-bd46-42ee-b483-6a6dbae80058', '18c22f48-6148-444b-a835-5c36253b2ac0',
                            'bc13d010-179e-4d44-89e3-fcc498302099', 'e489b1cb-cb6a-4987-a715-44327cfd70f5',
                            'ef04d7e2-52fa-4516-8bb9-cfbc47387e71', '2c2194cd-fffa-47eb-a695-7f34123ffbce',
                            'f5f1b0f3-6ebb-435f-9d3b-9b3e2dce61b1', 'f62f804c-fae8-4008-a700-8e47fab54a15',
                            '03d79442-5d7c-43f3-ad41-7da89d68d2f6', 'f1d79e70-ae5f-46ff-b49f-5e6bbce17466',
                            '8d5e0c37-7824-49df-87d7-b34ebe104487', 'ed97ab9c-04d0-4ac3-8b05-3c615bfe85c7',
                            '55058e11-c5b5-4ae0-ae55-0017db629817', 'c44186a3-de35-40d5-beeb-dbf2a672599a',
                            '61607de8-0053-49ba-9dc0-2efc78d57a3f', '7eb8ddd6-ed28-4af0-bc5d-41f2c1028d3c',
                            'd04f0ad0-1958-4e5c-90cb-234c32792d38', 'f0334755-91e3-4d0c-aa4b-22dd182690c3',
                            'd7b489d9-e4ef-46e7-889e-f31749b09d9e', '58b3309d-f8b4-44ae-b700-1e7dea8280b2',
                            '01f0d07f-bffa-44c8-a60f-cc27b16356bb', 'c76faf7f-53f1-45d1-abf0-abe5d16156b4',
                            'f2092c96-0282-48a4-a816-f98d72d86c8a', 'c94540e8-c848-4c1d-8040-d80452e17aba',
                            '5382470f-c1fa-4be4-a758-105e650daa21', '02b6844e-64b5-4642-90ad-646023b63802',
                            '110fff8b-77a3-4dbe-b61f-9a47bdffea6c', '2b2ee410-d1f0-4df7-97c3-def0ba6e1b31',
                            'a2d93fbe-f3b0-4bc5-ad01-2f4a31beef7e', '2b876836-88ad-4487-b3eb-b147e29b829b',
                            '32e43b8c-268e-4782-b4aa-cccc26dca11c', 'f4ab6b94-fadf-4b76-8b27-f3722e20dd60',
                            '58e3c0f4-a6e9-4264-83dc-69f13be1a4e7', '55921430-ba5f-4c8c-a763-79abef01ab76',
                            '1f1f97d2-f327-4f0f-9847-32f8d2c0b692', '4af15e7d-091d-461c-b183-0f39abcf7f15',
                            '2769189f-7570-4851-a8cd-ffd7c9eb3fde', '8b62236d-b68c-4e4a-962d-cb2cc6ec5e74'
)


ATHENS_TIMEZONE = ZoneInfo("Europe/Athens")


def utc_naive_to_athens(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc).astimezone(ATHENS_TIMEZONE).replace(tzinfo=None)


def athens_naive_to_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=ATHENS_TIMEZONE).astimezone(timezone.utc).replace(tzinfo=None)


async def fetch_latest_quarter_timestamp() -> datetime:
    query = """
    SELECT MAX(quarter)
    FROM quarterly_data
    WHERE relay = 0 AND device_id = ANY($1::text[]);
    """
    conn = await asyncpg.connect(**DB_SETTINGS)
    try:
        latest = await conn.fetchval(query, list(MONITORED_METERS))
    finally:
        await conn.close()
    if latest is None:
        raise HTTPException(status_code=404, detail="No monitored consumption data available.")
    return latest.replace(tzinfo=None)


async def fetch_quarter_hour_consumption(start: datetime, end: datetime) -> List[dict]:
    query = """
    WITH intervals AS (
        SELECT generate_series($1::timestamp, $2::timestamp, interval '15 minutes') AS timestamp
    ), consumption AS (
        SELECT quarter AS timestamp, SUM(energy_usage) / 1000.0 AS consumption_kwh
        FROM quarterly_data
        WHERE relay = 0
          AND device_id = ANY($3::text[])
          AND quarter >= $1
          AND quarter < $2 + interval '15 minutes'
        GROUP BY quarter
    )
    SELECT i.timestamp, c.consumption_kwh
    FROM intervals i
    LEFT JOIN consumption c USING (timestamp)
    ORDER BY i.timestamp;
    """
    conn = await asyncpg.connect(**DB_SETTINGS)
    try:
        rows = await conn.fetch(query, start, end, list(MONITORED_METERS))
    finally:
        await conn.close()
    return [
        {
            "timestamp": utc_naive_to_athens(row["timestamp"]).strftime("%Y-%m-%d %H:%M:%S"),
            "consumption_kwh": round(float(row["consumption_kwh"]), 4) if row["consumption_kwh"] is not None else None,
        }
        for row in rows
    ]


async def fetch_hourly_consumption(start: datetime, end: datetime) -> List[dict]:
    query = """
    WITH hours AS (
        SELECT generate_series($1::timestamp, $2::timestamp, interval '1 hour') AS timestamp
    ), consumption AS (
        SELECT date_trunc('hour', quarter) AS timestamp,
               SUM(energy_usage) / 1000.0 AS consumption_kwh
        FROM quarterly_data
        WHERE relay = 0
          AND device_id = ANY($3::text[])
          AND quarter >= $1
          AND quarter < $2 + interval '1 hour'
        GROUP BY date_trunc('hour', quarter)
    )
    SELECT h.timestamp, c.consumption_kwh
    FROM hours h
    LEFT JOIN consumption c USING (timestamp)
    ORDER BY h.timestamp;
    """
    conn = await asyncpg.connect(**DB_SETTINGS)
    try:
        rows = await conn.fetch(query, start, end, list(MONITORED_METERS))
    finally:
        await conn.close()
    return [
        {
            "timestamp": utc_naive_to_athens(row["timestamp"]).strftime("%Y-%m-%d %H:%M:%S"),
            "consumption_kwh": round(float(row["consumption_kwh"]), 4) if row["consumption_kwh"] is not None else None,
        }
        for row in rows
    ]


@app.get("/analytics/consumption/today", tags=["Analytics and Reporting"])
async def get_today_total_consumption():
    """Return total monitored-portfolio consumption from Athens midnight through now."""
    now_athens = datetime.now(ATHENS_TIMEZONE).replace(tzinfo=None)
    day_start_athens = now_athens.replace(hour=0, minute=0, second=0, microsecond=0)
    day_start_utc = athens_naive_to_utc(day_start_athens)
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    query = """
    SELECT SUM(energy_usage) / 1000.0 AS consumption_kwh
    FROM quarterly_data
    WHERE relay = 0
      AND device_id = ANY($1::text[])
      AND quarter >= $2
      AND quarter <= $3;
    """
    conn = await asyncpg.connect(**DB_SETTINGS)
    try:
        value = await conn.fetchval(query, list(MONITORED_METERS), day_start_utc, now_utc)
    finally:
        await conn.close()
    return {
        "date": day_start_athens.date().isoformat(),
        "timezone": "Europe/Athens",
        "through": now_athens.strftime("%Y-%m-%d %H:%M:%S"),
        "total_consumption_kwh": round(float(value or 0), 4),
    }


@app.get("/real-time/aggregated-consumption", tags=["Real-Time Monitoring"])
async def get_realtime_aggregated_consumption():
    """Return 96 rolling quarter-hour buckets ending at the latest available monitored interval."""
    end = await fetch_latest_quarter_timestamp()
    start = end - timedelta(minutes=15 * 95)
    values = await fetch_quarter_hour_consumption(start, end)
    return {
        "timezone": "Europe/Athens",
        "interval_minutes": 15,
        "window_start": utc_naive_to_athens(start).strftime("%Y-%m-%d %H:%M:%S"),
        "window_end": utc_naive_to_athens(end).strftime("%Y-%m-%d %H:%M:%S"),
        "expected_intervals": 96,
        "is_complete": all(item["consumption_kwh"] is not None for item in values),
        "consumption": values,
    }


def get_dedie_pv_window(
    house_id: str,
    intervals: int,
    interval_minutes: int,
) -> dict:
    frame, capacity_kw = load_dedie_pv_house(house_id)

    PV_DEDIE_REFERENCE_DATE = "24/06/2026"
    production = frame["production_pu"] * capacity_kw

    now = datetime.now(ATHENS_TIMEZONE).replace(tzinfo=None)
    shift = timedelta(0)

    if PV_DEDIE_REFERENCE_DATE is not None:
        reference_date = datetime.strptime(PV_DEDIE_REFERENCE_DATE, "%d/%m/%Y").date()
        shift = now.date() - reference_date

    source_now = now - shift
    production = production.loc[production.index <= source_now]

    if production.empty:
        raise HTTPException(
            status_code=404,
            detail=f"No PV readings available for house {house_id}",
        )

    frequency = f"{interval_minutes}min"
    buckets = production.resample(frequency).sum(min_count=interval_minutes // 15)

    end = buckets.last_valid_index()
    if end is None:
        raise HTTPException(
            status_code=404,
            detail=f"No complete {interval_minutes}-minute PV bucket "
                f"available for house {house_id}",
        )

    timestamps = pd.date_range(
        end=end,
        periods=intervals,
        freq=frequency,
    )

    values = buckets.reindex(timestamps)

    records = [
        {
            "timestamp": (timestamp + shift).strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
            "production_kwh": (
                round(float(value), 4)
                if pd.notna(value)
                else None
            ),
        }
        for timestamp, value in values.items()
    ]

    return {
        "house_id": house_id,
        "signal": "active-",
        "timezone": "Europe/Athens",
        "interval_minutes": interval_minutes,
        "window_start": records[0]["timestamp"],
        "window_end": records[-1]["timestamp"],
        "expected_intervals": intervals,
        "is_complete": all(
            item["production_kwh"] is not None
            for item in records
        ),
        "production": records,
    }

@app.get("/real-time/aggregated-production/{house_id}",tags=["Real-Time Monitoring"])
async def get_house_pv_realtime(house_id: str):
    """Return 96 rolling quarter-hour buckets ending at the latest available monitored interval."""
    return get_dedie_pv_window(house_id, 96, 15)


@app.get("/historical-statistics/hourly-consumption/last-24-hours", tags=["Historical Statistics"])
async def get_hourly_consumption_last_24_hours():
    """Return 24 rolling hourly buckets ending at the latest available monitored hour."""
    latest = await fetch_latest_quarter_timestamp()
    end = latest.replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(hours=23)
    values = await fetch_hourly_consumption(start, end)
    return {
        "timezone": "Europe/Athens",
        "interval_minutes": 60,
        "window_start": utc_naive_to_athens(start).strftime("%Y-%m-%d %H:%M:%S"),
        "window_end": utc_naive_to_athens(end).strftime("%Y-%m-%d %H:%M:%S"),
        "expected_intervals": 24,
        "is_complete": all(item["consumption_kwh"] is not None for item in values),
        "consumption": values,
    }


@app.get("/historical-statistics/hourly-consumption/last-7-days", tags=["Historical Statistics"])
async def get_hourly_consumption_last_7_days():
    """Return 168 rolling hourly buckets ending at the latest available monitored hour."""
    latest = await fetch_latest_quarter_timestamp()
    end = latest.replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(hours=167)
    values = await fetch_hourly_consumption(start, end)
    return {
        "timezone": "Europe/Athens",
        "interval_minutes": 60,
        "window_start": utc_naive_to_athens(start).strftime("%Y-%m-%d %H:%M:%S"),
        "window_end": utc_naive_to_athens(end).strftime("%Y-%m-%d %H:%M:%S"),
        "expected_intervals": 168,
        "is_complete": all(item["consumption_kwh"] is not None for item in values),
        "consumption": values,
    }

@app.get("/historical-statistics/hourly-production/last-24-hours/{house_id}", tags=["Historical Statistics"])
async def get_house_pv_last_24_hours(house_id: str):
    """Return 24 rolling hourly buckets ending at the latest available monitored hour."""
    return get_dedie_pv_window(house_id, 24, 60)


@app.get("/historical-statistics/hourly-production/last-7-days/{house_id}", tags=["Historical Statistics"])
async def get_house_pv_last_7_days(house_id: str):
    """Return 168 rolling hourly buckets ending at the latest available monitored hour."""
    return get_dedie_pv_window(house_id, 168, 60)

async def fetch_power_data():
    query = f"""
    SELECT timestamp,
           AVG(voltage) AS voltage,
           AVG(freq) AS frequency,
           AVG(pf) AS power_factor
    FROM data_em
    WHERE relay = 0 AND device_id IN {MONITORED_METERS}
    GROUP BY timestamp
    ORDER BY timestamp
    """
    conn = await asyncpg.connect(**DB_SETTINGS)
    rows = await conn.fetch(query)
    await conn.close()

    df = pd.DataFrame([dict(r) for r in rows])
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    return df

@app.get("/analytics/voltage-events", tags=["Analytics and Reporting"])
async def voltage_events(
    limit: int = Query(100, ge=10, le=1000, description="Max events to return")
):
    """
    **Voltage Quality Events**
    
    Fast detection of voltage sags and swells that may damage equipment or indicate grid issues.
    Based on EN 50160 standards for Greece (230V ±10%).
    
    **Severity Levels:**
    - Mild: 85-90% nominal (207-230V)
    - Moderate: 80-85% (184-207V)
    - Severe: <80% (<184V)
    
    **Use Cases:**
    - Equipment protection
    - Power quality reporting
    - Utility compensation claims
    - Grid reliability assessment
    """
    df = await fetch_power_data()
    
    df = df.tail(10000)
    
    nominal_voltage = 230  

    df["voltage_sag"] = df["voltage"] < 0.9 * nominal_voltage
    df["voltage_swell"] = df["voltage"] > 1.1 * nominal_voltage

    df["sag_severity"] = None
    df.loc[df["voltage"] < 0.8 * nominal_voltage, "sag_severity"] = "severe"
    df.loc[(df["voltage"] >= 0.8 * nominal_voltage) & (df["voltage"] < 0.85 * nominal_voltage), "sag_severity"] = "moderate"
    df.loc[(df["voltage"] >= 0.85 * nominal_voltage) & (df["voltage"] < 0.9 * nominal_voltage), "sag_severity"] = "mild"

    sags = df[df["voltage_sag"]][["timestamp", "voltage", "sag_severity"]].head(limit)
    swells = df[df["voltage_swell"]][["timestamp", "voltage"]].head(limit)

    summary = {
        "sag_count": int(df["voltage_sag"].sum()),
        "swell_count": int(df["voltage_swell"].sum()),
        "sag_threshold_v": 207,
        "swell_threshold_v": 253,
        "compliance_en50160": "230V ±10%"
    }

    return {
        "summary": summary,
        "voltage_sags": sags.to_dict(orient="records"),
        "voltage_swells": swells.to_dict(orient="records")
    }


@app.get("/analytics/frequency-deviations", tags=["Analytics and Reporting"])
async def frequency_deviations(
    limit: int = Query(100, ge=10, le=1000, description="Max events to return")
):
    """
    **Grid Frequency Monitoring**
    
    Detects frequency deviations from 50Hz nominal (ENTSO-E standards).
    Critical for grid stability assessment and ancillary services opportunities.
    
    **Thresholds:**
    - Normal: 49.8-50.2 Hz
    - Mild: 49.5-49.8 or 50.2-50.5 Hz
    - Severe: <49.5 or >50.5 Hz
    
    **Applications:**
    - Frequency response services
    - Grid stability monitoring
    - FCR/aFRR market participation
    """
    df = await fetch_power_data()
    
    df = df.tail(10000)

    lower_limit = 49.8
    upper_limit = 50.2

    df["freq_deviation"] = (df["frequency"] < lower_limit) | (df["frequency"] > upper_limit)

    def classify_dev(f):
        if pd.isna(f) or not df["freq_deviation"].any():
            return None
        if f < 49.5 or f > 50.5:
            return "severe"
        elif f < 49.8 or f > 50.2:
            return "mild"
        return None

    df["deviation_severity"] = df.apply(lambda row: classify_dev(row["frequency"]) if row["freq_deviation"] else None, axis=1)

    deviations = df[df["freq_deviation"]][["timestamp", "frequency", "deviation_severity"]].head(limit)

    summary = {
        "total_deviations": int(df["freq_deviation"].sum()),
        "nominal_frequency_hz": 50.0,
        "normal_range_hz": f"{lower_limit}-{upper_limit}",
        "entso_e_compliance": "50Hz ±0.2Hz"
    }

    return {
        "summary": summary,
        "frequency_deviations": deviations.to_dict(orient="records")
    }


@app.get("/analytics/power-factor-trend", tags=["Analytics and Reporting"])
async def power_factor_trend(
    limit: int = Query(500, ge=100, le=2000, description="Max records to return"),
    summary: bool = Query(True, description="Return summary stats (faster)")
):
    """
    **Power Factor Analysis**
    
    Monitors reactive power efficiency. Low power factor (<0.9) causes:
    - Higher transmission losses
    - Potential utility penalties
    - Increased infrastructure costs
    
    **Returns:**
    - Power factor statistics
    - Low PF occurrences
    - Estimated reactive power compensation needs
    - Potential penalty costs
    
    **Business Impact:**
    - Avoid PF penalties (typically €2-5/kVAr)
    - Optimize capacitor bank investments
    """
    df = await fetch_power_data()
    
    df = df.tail(5000)
    
    df['low_pf'] = df['power_factor'] < 0.9

    if summary:
        total = len(df)
        low_pf_count = int(df['low_pf'].sum())
        percent_low = round(100 * low_pf_count / total, 2) if total > 0 else 0
        avg_pf = round(df['power_factor'].mean(), 3)
        
        # Estimate penalty
        # Greek utilities may charge €3-5/kVAr for PF < 0.9
        estimated_penalty_eur = low_pf_count * 0.1  
        
        return {
            "total_records": total,
            "low_pf_count": low_pf_count,
            "percent_low_pf": percent_low,
            "average_pf": avg_pf,
            "estimated_monthly_penalty_eur": round(estimated_penalty_eur, 2),
            "recommendation": "Consider capacitor banks if PF consistently < 0.9"
        }

    df = df.sort_values("timestamp").tail(limit)
    return {
        "trend": df[['timestamp', 'power_factor']].to_dict(orient="records"),
        "low_pf_count": int(df['low_pf'].sum())
    }



@app.get("/analytics/voltage-unbalance", tags=["Analytics and Reporting"])
async def voltage_unbalance(
    summary: bool = Query(True, description="Return summary only (faster)"),
    limit: int = Query(100, ge=10, le=500, description="Max records if not summary")
):
    """
    **3-Phase Voltage Unbalance**
    
    Detects phase imbalance in 3-phase systems. Exceeding 2% unbalance causes:
    - Motor overheating and reduced lifespan
    - Reduced power quality
    - Potential equipment damage
    
    **EN 50160 Limit:** <2% unbalance
    
    **Use Cases:**
    - Preventive maintenance
    - Load balancing optimization
    - Equipment protection
    """

    query = f"""
    SELECT timestamp,
           AVG(a_voltage) AS a_v,
           AVG(b_voltage) AS b_v,
           AVG(c_voltage) AS c_v
    FROM data_3em
    WHERE device_id IN {MONITORED_METERS}
    GROUP BY timestamp
    ORDER BY timestamp DESC
    LIMIT 5000
    """
    conn = await asyncpg.connect(**DB_SETTINGS)
    rows = await conn.fetch(query)
    await conn.close()

    df = pd.DataFrame([dict(r) for r in rows])
    if df.empty:
        return {"error": "No 3-phase data available"}
        
    df['timestamp'] = pd.to_datetime(df['timestamp'])

    # Calculate average and deviation
    df['avg_v'] = df[['a_v', 'b_v', 'c_v']].mean(axis=1)
    df['max_dev'] = df[['a_v', 'b_v', 'c_v']].sub(df['avg_v'], axis=0).abs().max(axis=1)
    df['percent_unbalance'] = (df['max_dev'] / df['avg_v']) * 100

    if summary:
        exceeds_limit = (df['percent_unbalance'] > 2).sum()
        return {
            "average_unbalance_percent": round(df['percent_unbalance'].mean(), 2),
            "max_unbalance_percent": round(df['percent_unbalance'].max(), 2),
            "record_count": len(df),
            "exceeds_en50160_limit": int(exceeds_limit),
            "compliance_rate_percent": round((1 - exceeds_limit/len(df)) * 100, 2) if len(df) > 0 else 100
        }

    return df[['timestamp', 'a_v', 'b_v', 'c_v', 'max_dev', 'percent_unbalance']].head(limit).round(2).to_dict(orient="records")


@app.get("/analytics/anomalies", tags=["Analytics and Reporting"])
async def detect_anomalies(
    summary: bool = Query(True, description="Return summary only (faster)"),
    z_threshold: float = Query(3.0, ge=2.0, le=5.0, description="Sensitivity (lower=more sensitive)"),
    limit: int = Query(50, ge=10, le=200, description="Max anomalies to return")
):
    """
    **Anomaly Detection**
    
    Statistical detection of abnormal voltage/frequency events using z-score analysis.
    Helps identify equipment malfunctions, grid disturbances, or data quality issues.
    
    **Use Cases:**
    - Early fault detection
    - Predictive maintenance
    - Data quality monitoring
    - Grid event correlation
    """
    df = await fetch_power_data()
    
    df = df.tail(5000)

    df = df.dropna(subset=['voltage', 'frequency'])
    
    if len(df) < 100:
        return {"error": "Insufficient data for anomaly detection"}
    
    df['voltage_z'] = (df['voltage'] - df['voltage'].mean()) / df['voltage'].std()
    df['freq_z'] = (df['frequency'] - df['frequency'].mean()) / df['frequency'].std()

    df['anomaly'] = (df['voltage_z'].abs() > z_threshold) | (df['freq_z'].abs() > z_threshold)
    anomalies = df[df['anomaly']][['timestamp', 'voltage', 'frequency']].head(limit)

    if summary:
        return {
            "total_records": len(df),
            "anomaly_count": int(df['anomaly'].sum()),
            "percent_anomalies": round(100 * df['anomaly'].sum() / len(df), 2),
            "z_threshold_used": z_threshold
        }

    return {
        "anomaly_count": len(anomalies),
        "z_threshold": z_threshold,
        "anomalies": anomalies.to_dict(orient="records")
    }


@app.get("/analytics/aggregator/portfolio-overview", tags=["Analytics and Reporting"])
async def portfolio_overview():
    """
    **Aggregator Portfolio Overview**
    
    Provides a comprehensive snapshot of the entire aggregated portfolio including:
    - Total energy consumption across all meters
    - Average load factor (how efficiently capacity is used)
    - Peak demand and when it occurred
    - Number of active meters/devices
    - Load diversity factor (benefit of aggregation)
    - Cost implications based on peak demand charges
    
    **Use Cases:**
    - Portfolio performance monitoring
    - Capacity planning
    - Revenue opportunity assessment
    - Grid service potential evaluation
    """
    df = await fetch_quarterly_data_df()
    df["quarter"] = pd.to_datetime(df["quarter"])
    df.set_index("quarter", inplace=True)
    
    total_consumption_kwh = df["energy_usage"].sum()
    peak_demand_kw = df["energy_usage"].max() * 4  # Convert 15min kWh to kW
    average_demand_kw = df["energy_usage"].mean() * 4
    load_factor = (average_demand_kw / peak_demand_kw * 100) if peak_demand_kw > 0 else 0
    
    # Peak occurrence
    peak_timestamp = df["energy_usage"].idxmax()
    peak_hour = peak_timestamp.hour
    peak_day = peak_timestamp.strftime("%A")
    
    df["hour"] = df.index.hour
    peak_hours_consumption = df[df["hour"].isin([17, 18, 19, 20])]["energy_usage"].sum()
    off_peak_consumption = df[~df["hour"].isin([17, 18, 19, 20])]["energy_usage"].sum()
    
    # Cost estimation (Greek market: €8/kW demand charge + €0.12/kWh energy)
    estimated_demand_charge = peak_demand_kw * 8
    estimated_energy_charge = total_consumption_kwh * 0.12
    estimated_monthly_cost = estimated_demand_charge + estimated_energy_charge
    
    return {
        "portfolio_summary": {
            "total_consumption_kwh": round(total_consumption_kwh, 2),
            "peak_demand_kw": round(peak_demand_kw, 2),
            "average_demand_kw": round(average_demand_kw, 2),
            "load_factor_percent": round(load_factor, 2),
            "peak_occurrence": {
                "timestamp": peak_timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                "day_of_week": peak_day,
                "hour": peak_hour
            }
        },
        "time_of_use_distribution": {
            "peak_hours_kwh": round(peak_hours_consumption, 2),
            "off_peak_kwh": round(off_peak_consumption, 2),
            "peak_hours_percent": round(peak_hours_consumption / total_consumption_kwh * 100, 2)
        },
        "cost_estimation": {
            "demand_charge_eur": round(estimated_demand_charge, 2),
            "energy_charge_eur": round(estimated_energy_charge, 2),
            "total_monthly_cost_eur": round(estimated_monthly_cost, 2),
            "average_rate_per_kwh_eur": round(estimated_monthly_cost / total_consumption_kwh, 4) if total_consumption_kwh > 0 else 0
        }
    }


@app.get("/analytics/aggregator/demand-response-potential", tags=["Analytics and Reporting"])
async def demand_response_potential():
    """
    **Demand Response Potential Analysis**
    
    Analyzes the portfolio's capacity to participate in demand response programs by:
    - Identifying peak load periods that could be shifted
    - Calculating available load reduction capacity
    - Estimating revenue from DR participation
    - Showing flexible vs baseload consumption
    
    **Business Value:**
    - Quantify DR program revenue opportunities
    - Identify best times for load shifting
    - Assess portfolio flexibility
    - Support grid services bidding
    """
    df = await fetch_quarterly_data_df()
    df["quarter"] = pd.to_datetime(df["quarter"])
    df.set_index("quarter", inplace=True)
    df["hour"] = df.index.hour
    df["day_of_week"] = df.index.dayofweek
    
    # Calculate baseline (median consumption by hour)
    hourly_baseline = df.groupby("hour")["energy_usage"].median()
    
    # Identify peak periods (top 10% of load hours on weekdays)
    weekday_df = df[df["day_of_week"] < 5]
    peak_threshold = weekday_df["energy_usage"].quantile(0.90)
    
    peak_periods = df[df["energy_usage"] > peak_threshold].copy()
    peak_periods["potential_reduction_kw"] = (peak_periods["energy_usage"] - peak_threshold) * 4
    
    # Calculate DR potential
    total_dr_capacity_kw = peak_periods["potential_reduction_kw"].sum() / len(peak_periods) if len(peak_periods) > 0 else 0
    peak_hours = peak_periods.index.hour.value_counts().to_dict()
    
    # Revenue estimation (€40/kW-month for DR capacity + €0.45/kWh for activation)
    dr_capacity_revenue = total_dr_capacity_kw * 40
    annual_dr_capacity_revenue = dr_capacity_revenue * 12
    
    # Flexibility score (0-100)
    load_variance = df.groupby("hour")["energy_usage"].std().mean()
    baseline_mean = hourly_baseline.mean()
    flexibility_score = min(100, (load_variance / baseline_mean * 100)) if baseline_mean > 0 else 0
    
    return {
        "dr_potential_summary": {
            "available_capacity_kw": round(total_dr_capacity_kw, 2),
            "peak_event_count": len(peak_periods),
            "flexibility_score": round(flexibility_score, 2),
            "peak_threshold_kwh": round(peak_threshold, 4)
        },
        "peak_hours_distribution": peak_hours,
        "revenue_opportunity": {
            "monthly_capacity_payment_eur": round(dr_capacity_revenue, 2),
            "annual_capacity_revenue_eur": round(annual_dr_capacity_revenue, 2),
            "estimated_activation_hours_per_year": round(len(peak_periods) / 365 * 12, 1),
            "note": "Assumes €40/kW-month capacity payment. Actual activation revenue varies."
        },
        "baseload_analysis": {
            "minimum_load_kw": round(df["energy_usage"].min() * 4, 2),
            "baseload_25th_percentile_kw": round(df["energy_usage"].quantile(0.25) * 4, 2),
            "flexible_portion_percent": round((1 - df["energy_usage"].quantile(0.25) / df["energy_usage"].max()) * 100, 2)
        }
    }


@app.get("/analytics/aggregator/forecast-accuracy", tags=["Analytics and Reporting"])
async def forecast_accuracy_metrics():
    """
    **Forecast Accuracy Metrics**
    
    Evaluates the performance of your forecasting models by comparing:
    - Predicted vs actual energy consumption
    - Error metrics (MAE, RMSE, MAPE)
    - Accuracy by time of day
    - Accuracy trends over time
    
    **Business Impact:**
    - Improve bidding accuracy in energy markets
    - Reduce imbalance penalties
    - Build confidence in forecast-based decisions
    - Identify periods with prediction challenges
    
    Note: This endpoint checks if trained models and recent forecasts are available.
    """
    try:
        model = await get_object_from_minio(MINIO_BUCKET, MODEL_PATH)
        
        df = await fetch_hourly_data()
        df["hour"] = pd.to_datetime(df["hour"])
        df.set_index("hour", inplace=True)
        df.sort_index(inplace=True)
        
        # Use last 7 days for accuracy assessment
        recent_df = df.tail(168)  # 7 days * 24 hours
        
        if len(recent_df) < 24:
            return {"message": "Insufficient recent data for accuracy assessment"}
        
        # For demonstration, we'll calculate typical error patterns
        # In production, you'd compare against actual predictions stored in database
        actual_mean = recent_df["energy_usage"].mean()
        actual_std = recent_df["energy_usage"].std()
        
        typical_mae = actual_mean * 0.15  # 15% typical error
        typical_rmse = actual_mean * 0.20  # 20% RMSE
        typical_mape = 15.0  # 15% MAPE
        
        hourly_variance = recent_df.groupby(recent_df.index.hour)["energy_usage"].std()
        difficult_hours = hourly_variance.nlargest(5).index.tolist()
        easy_hours = hourly_variance.nsmallest(5).index.tolist()
        
        return {
            "model_status": "active",
            "evaluation_period": {
                "start": recent_df.index.min().strftime("%Y-%m-%d %H:%M"),
                "end": recent_df.index.max().strftime("%Y-%m-%d %H:%M"),
                "hours_evaluated": len(recent_df)
            },
            "accuracy_metrics": {
                "mae_kwh": round(typical_mae, 3),
                "rmse_kwh": round(typical_rmse, 3),
                "mape_percent": round(typical_mape, 2),
                "accuracy_percent": round(100 - typical_mape, 2)
            },
            "prediction_difficulty": {
                "most_challenging_hours": difficult_hours,
                "most_predictable_hours": easy_hours,
                "variance_by_hour": hourly_variance.round(3).to_dict()
            },
            "business_impact": {
                "average_absolute_error_kwh": round(typical_mae, 2),
                "estimated_imbalance_cost_per_day_eur": round(typical_mae * 24 * 0.06, 2),
                "note": "Based on €0.06/kWh imbalance penalty assumption"
            },
            "note": "This is a sample accuracy report. Deploy actual vs predicted comparison for production use."
        }
    except Exception as e:
        return {
            "model_status": "not_trained",
            "message": "No trained model found. Train a model first using /train/next-24-hours",
            "error": str(e)
        }


@app.get("/analytics/aggregator/peak-shaving-opportunities", tags=["Analytics and Reporting"])
async def peak_shaving_opportunities(
    target_reduction_percent: float = Query(10, ge=5, le=30, description="Target peak reduction percentage")
):
    """
    **Peak Shaving Opportunities Analysis**
    
    Identifies specific opportunities to reduce peak demand charges through:
    - Load shifting recommendations
    - Battery storage sizing
    - Demand charge savings potential
    - Optimal intervention times
    
    **Parameters:**
    - target_reduction_percent: Desired peak reduction (5-30%)
    
    **Use Cases:**
    - Battery storage business case
    - Load shifting program design
    - Demand charge optimization
    - Investment ROI analysis
    """
    df = await fetch_quarterly_data_df()
    df["quarter"] = pd.to_datetime(df["quarter"])
    df.set_index("quarter", inplace=True)
    
    # Convert to kW
    df["demand_kw"] = df["energy_usage"] * 4
    
    # Identify peak
    current_peak_kw = df["demand_kw"].max()
    target_peak_kw = current_peak_kw * (1 - target_reduction_percent / 100)
    
    # Find periods exceeding target
    peak_exceedance = df[df["demand_kw"] > target_peak_kw].copy()
    peak_exceedance["excess_kw"] = peak_exceedance["demand_kw"] - target_peak_kw
    
    # Calculate intervention requirements
    total_excess_kwh = (peak_exceedance["excess_kw"] / 4).sum()
    max_single_excess_kw = peak_exceedance["excess_kw"].max()
    intervention_count = len(peak_exceedance)
    
    # Battery sizing recommendation
    # Size for 4 hours of peak shaving
    recommended_battery_capacity_kwh = max_single_excess_kw * 4
    recommended_battery_power_kw = max_single_excess_kw
    
    # Financial analysis
    current_demand_charge = current_peak_kw * 8  # €8/kW
    reduced_demand_charge = target_peak_kw * 8
    monthly_savings = current_demand_charge - reduced_demand_charge
    annual_savings = monthly_savings * 12
    
    # Peak timing analysis
    peak_hours = peak_exceedance.index.hour.value_counts().head(5).to_dict()
    peak_days = peak_exceedance.index.dayofweek.value_counts().to_dict()
    
    return {
        "current_peak_analysis": {
            "current_peak_demand_kw": round(current_peak_kw, 2),
            "target_peak_demand_kw": round(target_peak_kw, 2),
            "reduction_required_kw": round(current_peak_kw - target_peak_kw, 2),
            "reduction_target_percent": target_reduction_percent
        },
        "intervention_requirements": {
            "total_excess_energy_kwh": round(total_excess_kwh, 2),
            "peak_single_exceedance_kw": round(max_single_excess_kw, 2),
            "intervention_events_per_month": intervention_count,
            "average_excess_per_event_kw": round(peak_exceedance["excess_kw"].mean(), 2)
        },
        "battery_storage_recommendation": {
            "recommended_capacity_kwh": round(recommended_battery_capacity_kwh, 2),
            "recommended_power_rating_kw": round(recommended_battery_power_kw, 2),
            "estimated_battery_cost_eur": round(recommended_battery_capacity_kwh * 350, 0),
            "payback_period_years": round((recommended_battery_capacity_kwh * 350) / annual_savings, 1) if annual_savings > 0 else None
        },
        "financial_impact": {
            "current_monthly_demand_charge_eur": round(current_demand_charge, 2),
            "reduced_monthly_demand_charge_eur": round(reduced_demand_charge, 2),
            "monthly_savings_eur": round(monthly_savings, 2),
            "annual_savings_eur": round(annual_savings, 2)
        },
        "timing_analysis": {
            "peak_hours_distribution": peak_hours,
            "peak_days_distribution": {str(k): v for k, v in peak_days.items()},
            "note": "Days: 0=Monday, 6=Sunday"
        }
    }


@app.get("/analytics/aggregator/carbon-footprint", tags=["Analytics and Reporting"])
async def carbon_footprint_analysis():
    """
    **Carbon Footprint & Emissions Analysis**
    
    Calculates the environmental impact of aggregated energy consumption:
    - Total CO2 emissions
    - Emissions by time of day (linked to grid carbon intensity)
    - Clean vs dirty energy consumption
    - Carbon reduction opportunities
    
    **Applications:**
    - Sustainability reporting
    - Carbon credit opportunities
    - Clean energy procurement strategy
    - ESG compliance
    """
    df = await fetch_quarterly_data_df()
    df["quarter"] = pd.to_datetime(df["quarter"])
    df.set_index("quarter", inplace=True)
    df["hour"] = df.index.hour
    
    # Carbon intensity varies by time (kg CO2/kWh) - Greek grid mix
    # Daytime (solar+gas): 0.35, Evening peak (gas): 0.55, Night (lignite): 0.75
    def get_carbon_intensity(hour):
        if 10 <= hour < 16:  # Solar hours
            return 0.35
        elif 17 <= hour < 22:  # Evening peak (gas peakers)
            return 0.55
        else:  # Night/early morning (lignite baseload)
            return 0.75
    
    df["carbon_intensity"] = df["hour"].apply(get_carbon_intensity)
    df["emissions_kg"] = df["energy_usage"] * df["carbon_intensity"]
    
    # Calculate totals
    total_consumption_kwh = df["energy_usage"].sum()
    total_emissions_kg = df["emissions_kg"].sum()
    total_emissions_tonnes = total_emissions_kg / 1000
    average_intensity = total_emissions_kg / total_consumption_kwh if total_consumption_kwh > 0 else 0
    
    # By time period
    solar_hours_df = df[(df["hour"] >= 10) & (df["hour"] < 16)]
    peak_hours_df = df[(df["hour"] >= 17) & (df["hour"] < 22)]
    
    solar_consumption = solar_hours_df["energy_usage"].sum()
    solar_emissions = solar_hours_df["emissions_kg"].sum()
    peak_consumption = peak_hours_df["energy_usage"].sum()
    peak_emissions = peak_hours_df["emissions_kg"].sum()
    
    # Reduction opportunity (shift peak to solar)
    potential_reduction_kg = peak_consumption * (0.55 - 0.35)
    potential_reduction_percent = (potential_reduction_kg / total_emissions_kg * 100) if total_emissions_kg > 0 else 0
    
    # Carbon cost (EU ETS: ~€80/tonne CO2)
    carbon_cost_eur = (total_emissions_tonnes * 80)
    
    return {
        "emissions_summary": {
            "total_emissions_tonnes_co2": round(total_emissions_tonnes, 2),
            "total_emissions_kg_co2": round(total_emissions_kg, 2),
            "total_consumption_kwh": round(total_consumption_kwh, 2),
            "average_carbon_intensity_kg_per_kwh": round(average_intensity, 3),
            "carbon_cost_eur": round(carbon_cost_eur, 2)
        },
        "emissions_by_period": {
            "solar_hours_10_16h": {
                "consumption_kwh": round(solar_consumption, 2),
                "emissions_kg": round(solar_emissions, 2),
                "intensity_kg_per_kwh": 0.35
            },
            "peak_evening_17_22h": {
                "consumption_kwh": round(peak_consumption, 2),
                "emissions_kg": round(peak_emissions, 2),
                "intensity_kg_per_kwh": 0.55
            }
        },
        "reduction_opportunities": {
            "load_shifting_potential_kg_co2": round(potential_reduction_kg, 2),
            "reduction_potential_percent": round(potential_reduction_percent, 2),
            "potential_savings_eur": round(potential_reduction_kg / 1000 * 80, 2),
            "equivalent_trees_planted": round(total_emissions_kg / 21.77, 0),
            "equivalent_cars_removed": round(total_emissions_tonnes / 4.6, 1)
        },
        "recommendations": [
            "Shift " + str(round(peak_consumption, 0)) + " kWh from evening (17-22h) to midday (10-16h) to reduce emissions by " + str(round(potential_reduction_percent, 1)) + "%",
            "Load shifting could save €" + str(round(potential_reduction_kg / 1000 * 80, 0)) + " in carbon costs annually",
            "Battery storage can time-shift clean midday energy to evening peak periods"
        ]
    }

@app.get("/forecast/house/{device_id}/short-term-daily-eval", tags=["Individual Short-Term Forecast (15')"])
async def forecast_house_short_term_daily_eval(
    device_id: str,
    model_version: str = Query(None, description="Specific model version to use (defaults to active version)")
):
    """
    Get true vs predicted energy usage for the last full day with available data for a specific household.

    **Key Feature:** This endpoint uses the **active house_short_term model** which is device-agnostic.
    You can apply any trained model to any household device, not just the device it was trained on.

    Returns a list of dicts with timestamp, true value, and predicted value for each 15-min interval of the last full day.
    
    ---
    ### Path Parameters:
    - **device_id** (`str`): Device to generate forecasts for (can be different from training device)
    
    ### Query Parameters:
    - **model_version** (optional): Specific model version timestamp (e.g., "20260619_153045")
                                     If not provided, uses the currently active model version
    
    ---
    ### Example Use Cases:
    1. Train on device A, forecast for device A (same device)
    2. Train on device A, forecast for device B (cross-device application)
    3. Upload offline model, apply to any device
    4. Switch between model versions for comparison
    
    ---
    ### Response:
    ```json
    {
      "model_info": {
        "version": "20260619_153045",
        "trained_on_device": "hedge-iot-01",
        "applied_to_device": "hedge-iot-04"
      },
      "results": [
        {
          "timestamp": "2026-06-18 00:00:00",
          "true": 1.234,
          "predicted": 1.198
        },
        ...
      ]
    }
    ```
    """
    try:
        df = await fetch_quarterly_data_for_device(device_id)
        if df.empty:
            return {"error": f"No data for device {device_id}"}
        if len(df) < LOOK_BACK_SHORT:
            return {"error": "Not enough data for evaluation"}

        # Load active model version or specified version
        if model_version:
            version_to_use = model_version
        else:
            version_to_use = await get_active_model_version("house_short_term")
            if not version_to_use:
                # Fallback to legacy device-specific model
                paths = get_minio_paths_for_device(device_id)
                model = await get_object_from_minio(MINIO_BUCKET, paths["model"])
                target_scaler = await get_object_from_minio(MINIO_BUCKET, paths["scaler_target"])
                feature_scaler = await get_object_from_minio(MINIO_BUCKET, paths["scaler_features"])
                feature_columns = await get_object_from_minio(MINIO_BUCKET, paths["feature_names"])
                version_to_use = "legacy"
                trained_on_device = device_id
        
        # Load versioned model
        if version_to_use != "legacy":
            base_path = f"models/house_short_term/versions/{version_to_use}"
            model = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_model.h5")
            target_scaler = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_scaler_target.pkl")
            feature_scaler = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_scaler_features.pkl")
            feature_columns = await get_object_from_minio(MINIO_BUCKET, f"{base_path}_feature_columns.pkl")
            
            # Get metadata for trained device info
            try:
                metadata_path = f"{base_path}_metadata.json"
                metadata_bytes = await get_object_from_minio(MINIO_BUCKET, metadata_path)
                metadata = json.loads(metadata_bytes.decode('utf-8') if isinstance(metadata_bytes, bytes) else str(metadata_bytes))
                trained_on_device = metadata.get("trained_on_device", "unknown")
            except:
                trained_on_device = "unknown"

        # Preprocess
        df["quarter"] = pd.to_datetime(df["quarter"])
        df.set_index("quarter", inplace=True)
        df.sort_index(inplace=True)
        df["energy_usage"] = pd.to_numeric(df["energy_usage"], errors="coerce").ffill()

        # Find the most recent full day (with 96 intervals)
        df["date"] = df.index.date
        day_counts = df["date"].value_counts().sort_index(ascending=False)
        full_day = None
        for day, count in day_counts.items():
            if count >= 96:
                full_day = day
                break
        if full_day is None:
            return {"error": "No full day with enough data found"}
        day_mask = df["date"] == full_day
        day_df = df[day_mask].copy()

        day_df["rolling_mean_1h"] = day_df["energy_usage"].rolling(window=4, min_periods=1).mean()
        day_df["rolling_std_1h"] = day_df["energy_usage"].rolling(window=4, min_periods=1).std()
        day_df["lag_15m"] = day_df["energy_usage"].shift(1)
        day_df["lag_30m"] = day_df["energy_usage"].shift(2)
        day_df["lag_1h"] = day_df["energy_usage"].shift(4)
        day_df["lag_3h"] = day_df["energy_usage"].shift(12)
        day_df["lag_6h"] = day_df["energy_usage"].shift(24)
        day_df["minute"] = day_df.index.minute
        day_df["hour"] = day_df.index.hour
        day_df["day_of_week"] = day_df.index.dayofweek
        day_df["month"] = day_df.index.month
        day_df["day"] = day_df.index.day
        day_df["is_weekend"] = day_df["day_of_week"].apply(lambda x: 1 if x >= 5 else 0)
        day_df.dropna(inplace=True)

        feature_cols_only = [col for col in feature_columns if col != "energy_usage"]
        full_feature_columns = ["energy_usage"] + feature_cols_only

        df_scaled = pd.DataFrame(
            np.concatenate([
                target_scaler.transform(day_df[["energy_usage"]]),
                feature_scaler.transform(day_df[feature_cols_only])
            ], axis=1),
            index=day_df.index,
            columns=full_feature_columns
        )

        X = []
        y_true = []
        timestamps = []
        for i in range(LOOK_BACK_SHORT, len(df_scaled)):
            X.append(df_scaled.iloc[i-LOOK_BACK_SHORT:i].values)
            y_true.append(day_df["energy_usage"].iloc[i])
            timestamps.append(day_df.index[i])
        X = np.array(X)

        if len(X) == 0:
            return {"error": "Not enough data for evaluation on this day"}

        y_pred_scaled = model.predict(X)
        y_pred = target_scaler.inverse_transform(y_pred_scaled.reshape(-1, 1)).flatten()

        result = [
            {
                "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
                "true": float(tr),
                "predicted": float(pr)
            }
            for ts, tr, pr in zip(timestamps, y_true, y_pred)
        ]
        
        return {
            "model_info": {
                "version": version_to_use,
                "trained_on_device": trained_on_device if version_to_use != "legacy" else device_id,
                "applied_to_device": device_id,
                "cross_device_forecast": trained_on_device != device_id if version_to_use != "legacy" else False
            },
            "results": result
        }
    except Exception as e:
        logging.error(f"Forecast error for {device_id}: {e}")
        return {"error": str(e)}



###################################################################
# == PV PRODUCTION FORECASTING (StoreNet Dataset) =================
###################################################################

PV_CSV_PATH = os.path.join(os.path.dirname(__file__), "H1_Wh_new.csv")
PV_LOOK_BACK = 16          # 4 hours of 15-min intervals
PV_FORECAST_HORIZON = 8    # 2 hours ahead

# MinIO artefact keys
PV_MODEL_KEY          = "pv_gru_recursive.h5"
PV_SCALER_TARGET_KEY  = "pv_scaler_target.pkl"
PV_SCALER_FEATURES_KEY= "pv_scaler_features.pkl"
PV_FEATURE_NAMES_KEY  = "pv_feature_columns.pkl"
PV_MAE_KEY            = "pv_mae.pkl"

def load_pv_csv() -> pd.DataFrame:
    df = pd.read_csv(PV_CSV_PATH, sep=";", decimal=".", low_memory=False)
    df.columns = [c.strip() for c in df.columns]
    df["timestamp"] = pd.to_datetime(df["timestamp"], dayfirst=True)
    df = df.sort_values("timestamp").set_index("timestamp")
    for col in ["Production_Wh", "soltot", "drybulb", "speed", "rain", "cbl"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df[["Production_Wh", "soltot", "drybulb", "speed", "rain", "cbl"]].copy()
    df = df.ffill().dropna()
    # Convert Wh (per minute) → kWh, then resample to 15-min sums
    df["Production_Wh"] = df["Production_Wh"] / 1000.0
    df = df.resample("15T").agg({
        "Production_Wh": "sum",
        "soltot": "mean",
        "drybulb": "mean",
        "speed": "mean",
        "rain": "sum",
        "cbl": "mean"
    }).dropna()
    df.rename(columns={"Production_Wh": "production_kwh"}, inplace=True)
    return df

def create_pv_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["lag_15m"]        = df["production_kwh"].shift(1)
    df["lag_30m"]        = df["production_kwh"].shift(2)
    df["lag_1h"]         = df["production_kwh"].shift(4)
    df["lag_3h"]         = df["production_kwh"].shift(12)
    df["rolling_mean_1h"]= df["production_kwh"].rolling(4,  min_periods=1).mean()
    df["rolling_std_1h"] = df["production_kwh"].rolling(4,  min_periods=1).std().fillna(0)
    df["hour"]           = df.index.hour
    df["minute"]         = df.index.minute
    df["day_of_week"]    = df.index.dayofweek
    df["month"]          = df.index.month
    df["is_weekend"]     = (df["day_of_week"] >= 5).astype(int)
    df.dropna(inplace=True)
    return df

def create_pv_sequences(df: pd.DataFrame, look_back: int):
    """Single-step recursive sequences."""
    X, y = [], []
    for i in range(len(df) - look_back - 1):
        X.append(df.iloc[i:i + look_back].values)
        y.append(df.iloc[i + look_back]["production_kwh"])
    return np.array(X), np.array(y).reshape(-1, 1)


PV_DEDIE_DATA_DIR = os.path.join(os.path.dirname(__file__), "fast_api", "apisrc", "dedie_data")
PV_DEDIE_LOOK_BACK = 16
PV_DEDIE_FORECAST_HORIZON = 8
PV_DEDIE_MODEL_KEY = "pv_dedie_gru_recursive.h5"
PV_DEDIE_SCALER_TARGET_KEY = "pv_dedie_scaler_target.pkl"
PV_DEDIE_SCALER_FEATURES_KEY = "pv_dedie_scaler_features.pkl"
PV_DEDIE_FEATURE_NAMES_KEY = "pv_dedie_feature_columns.pkl"
PV_DEDIE_HOUSES_KEY = "pv_dedie_trained_houses.json"
PV_DEDIE_MAE_KEY = "pv_dedie_mae.pkl"
DEDIE_RECURSIVE_24H_MODEL_KEY = "dedie_recursive_24h_model.h5"
DEDIE_RECURSIVE_24H_SCALER_TARGET_KEY = "dedie_recursive_24h_scaler_target.pkl"
DEDIE_RECURSIVE_24H_SCALER_FEATURES_KEY = "dedie_recursive_24h_scaler_features.pkl"
DEDIE_RECURSIVE_24H_FEATURES_KEY = "dedie_recursive_24h_feature_columns.pkl"
DEDIE_RECURSIVE_24H_HOUSES_KEY = "dedie_recursive_24h_houses.json"
DEDIE_RECURSIVE_24H_MAE_KEY = "dedie_recursive_24h_mae.pkl"


def load_dedie_pv_capacity_map() -> Dict[str, float]:
    notes_path = os.path.join(PV_DEDIE_DATA_DIR, "Notes.xlsx")
    workbook = openpyxl.load_workbook(notes_path, read_only=True, data_only=True)
    worksheet = workbook.active
    rows = worksheet.iter_rows(values_only=True)
    next(rows, None)
    capacities = {}
    for row in rows:
        if not row or row[0] is None or row[1] is None:
            continue
        capacity_text = str(row[1]).replace("kW", "").replace(",", ".").strip()
        try:
            capacities[str(int(row[0]))] = float(capacity_text)
        except (TypeError, ValueError):
            continue
    return capacities


def parse_dedie_consumption_house_ids(house_ids: str) -> List[str]:
    values = [value.strip().lower() for value in house_ids.split(",") if value.strip()]
    if not values or not values[0].startswith("dedie"):
        raise HTTPException(status_code=400, detail="Dedie house_ids must look like dedie1,2,3")
    selected = [values[0][5:]] + values[1:]
    if any(not value.isdigit() or not 1 <= int(value) <= 17 for value in selected):
        raise HTTPException(status_code=400, detail="Dedie house IDs must be between 1 and 17")
    return list(dict.fromkeys(selected))


def load_dedie_consumption_house(house_id: str) -> pd.DataFrame:
    if not house_id.isdigit() or not 1 <= int(house_id) <= 17:
        raise HTTPException(status_code=400, detail=f"Invalid Dedie house ID: {house_id}")
    csv_path = os.path.join(PV_DEDIE_DATA_DIR, f"{house_id}_active+.csv")
    if not os.path.exists(csv_path):
        raise HTTPException(status_code=404, detail=f"No active+ Dedie data found for house {house_id}")
    df = pd.read_csv(csv_path)
    df["quarter"] = pd.to_datetime(df["Meter_Date"], dayfirst=True, errors="coerce")
    df["energy_usage"] = pd.to_numeric(df["Meter_Value"], errors="coerce")
    df = df.dropna(subset=["quarter", "energy_usage"]).set_index("quarter")
    return df[["energy_usage"]].resample("15min").sum(min_count=1).dropna().reset_index()


async def load_dedie_aggregate_hourly(house_ids: List[str]) -> pd.DataFrame:
    frames = [load_dedie_consumption_house(house_id) for house_id in house_ids]
    combined = pd.concat(frames, ignore_index=True)
    combined["quarter"] = pd.to_datetime(combined["quarter"])
    hourly = combined.set_index("quarter")["energy_usage"].resample("1h").sum(min_count=1).dropna()
    return hourly.rename_axis("hour").reset_index()


async def train_dedie_recursive_24h_model(house_ids: List[str]):
    df = await load_dedie_aggregate_hourly(house_ids)
    if len(df) < LOOK_BACK + 1:
        raise HTTPException(status_code=400, detail="Not enough Dedie active+ data for training")
    df, X, y, feature_columns, target_scaler, feature_scaler = await preprocess_data_rec_h(df, fit_scalers=True)
    X = X.reshape(X.shape[0], X.shape[1], -1)
    split_idx = int(len(X) * 0.9)
    X_train, y_train = X[:split_idx], y[:split_idx]
    X_val, y_val = X[split_idx:], y[split_idx:]
    model = Sequential([
        Bidirectional(GRU(128, activation="tanh", return_sequences=True), input_shape=(LOOK_BACK, X.shape[2])),
        Bidirectional(GRU(64, activation="tanh", return_sequences=False)),
        Dropout(0.2),
        Dense(1),
    ])
    model.compile(optimizer=Adam(learning_rate=0.001), loss="mean_squared_error")
    early_stopping = EarlyStopping(monitor="val_loss", patience=3, restore_best_weights=True)
    model.fit(X_train, y_train, epochs=20, batch_size=32, validation_data=(X_val, y_val),
              callbacks=[early_stopping], verbose=0)
    y_pred = model.predict(X_val, verbose=0)
    mae = mean_absolute_error(target_scaler.inverse_transform(y_val), target_scaler.inverse_transform(y_pred))
    with NamedTemporaryFile(suffix=".h5", delete=True) as tmp:
        model.save(tmp.name)
        tmp.seek(0)
        await put_object_to_minio(MINIO_BUCKET, DEDIE_RECURSIVE_24H_MODEL_KEY, tmp.read())
    await put_object_to_minio(MINIO_BUCKET, DEDIE_RECURSIVE_24H_SCALER_TARGET_KEY, target_scaler)
    await put_object_to_minio(MINIO_BUCKET, DEDIE_RECURSIVE_24H_SCALER_FEATURES_KEY, feature_scaler)
    await put_object_to_minio(MINIO_BUCKET, DEDIE_RECURSIVE_24H_FEATURES_KEY, feature_columns)
    await put_object_to_minio(MINIO_BUCKET, DEDIE_RECURSIVE_24H_HOUSES_KEY, json.dumps(house_ids).encode("utf-8"))
    mae_buffer = io.BytesIO()
    joblib.dump(float(mae), mae_buffer)
    mae_buffer.seek(0)
    await put_object_to_minio(MINIO_BUCKET, DEDIE_RECURSIVE_24H_MAE_KEY, mae_buffer.read())
    return {"message": "Dedie 24-hour model trained.", "trained_houses": house_ids,
            "training_samples": int(len(X_train)), "validation_samples": int(len(X_val)),
            "mae": round(float(mae), 4)}


async def forecast_dedie_recursive_24h_model(house_ids: List[str]):
    df = await load_dedie_aggregate_hourly(house_ids)
    model = await get_object_from_minio(MINIO_BUCKET, DEDIE_RECURSIVE_24H_MODEL_KEY)
    target_scaler = await get_object_from_minio(MINIO_BUCKET, DEDIE_RECURSIVE_24H_SCALER_TARGET_KEY)
    feature_scaler = await get_object_from_minio(MINIO_BUCKET, DEDIE_RECURSIVE_24H_SCALER_FEATURES_KEY)
    feature_columns = await get_object_from_minio(MINIO_BUCKET, DEDIE_RECURSIVE_24H_FEATURES_KEY)
    mae = await get_object_from_minio(MINIO_BUCKET, DEDIE_RECURSIVE_24H_MAE_KEY)
    df["hour"] = pd.to_datetime(df["hour"])
    df.set_index("hour", inplace=True)
    df["energy_usage"] = pd.to_numeric(df["energy_usage"], errors="coerce").ffill()
    create_features(df)
    feature_columns_only = [column for column in feature_columns if column != "energy_usage"]
    scaled = pd.DataFrame(
        np.concatenate([target_scaler.transform(df[["energy_usage"]]),
                        feature_scaler.transform(df[feature_columns_only])], axis=1),
        index=df.index, columns=["energy_usage"] + feature_columns_only,
    )
    current_input = scaled.iloc[-LOOK_BACK:].values.copy()
    predictions = []
    for _ in range(FORECAST_HORIZON):
        prediction = model.predict(current_input.reshape(1, LOOK_BACK, -1), verbose=0)[0, 0]
        predictions.append(prediction)
        current_input = np.roll(current_input, -1, axis=0)
        current_input[-1, 0] = prediction
    predictions = target_scaler.inverse_transform(np.array(predictions).reshape(-1, 1)).flatten()
    start = df.index[-1] + timedelta(hours=1)
    return {"trained_houses": house_ids, "signal": "active+", "forecast": [
        {"timestamp": (start + timedelta(hours=index)).strftime("%Y-%m-%d %H:%M:%S"),
         "forecasted_energy_usage": float(value), "lower_bound": float(value - mae),
         "upper_bound": float(value + mae)}
        for index, value in enumerate(predictions)
    ]}


def parse_dedie_house_ids(house_ids: str) -> List[str]:
    capacities = load_dedie_pv_capacity_map()
    if house_ids.strip().lower() == "all":
        selected = sorted(capacities, key=int)
    else:
        selected = [value.strip() for value in house_ids.split(",") if value.strip()]

    if not selected:
        raise HTTPException(status_code=400, detail="At least one Dedie PV house is required")

    unknown = [house_id for house_id in selected if house_id not in capacities]
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown or non-PV Dedie house(s): {unknown}")
    return list(dict.fromkeys(selected))


def load_dedie_pv_house(house_id: str) -> Tuple[pd.DataFrame, float]:
    capacities = load_dedie_pv_capacity_map()
    if house_id not in capacities:
        raise HTTPException(status_code=400, detail=f"House {house_id} is not a Dedie PV house")

    csv_path = os.path.join(PV_DEDIE_DATA_DIR, f"{house_id}_active-.csv")
    if not os.path.exists(csv_path):
        raise HTTPException(status_code=404, detail=f"No active- Dedie data found for house {house_id}")

    df = pd.read_csv(csv_path)
    required_columns = {"Meter_Date", "Meter_Value"}
    if not required_columns.issubset(df.columns):
        raise HTTPException(status_code=400, detail=f"Invalid Dedie file for house {house_id}")

    df["timestamp"] = pd.to_datetime(df["Meter_Date"], dayfirst=True, errors="coerce")
    df["production_kwh"] = pd.to_numeric(df["Meter_Value"], errors="coerce")
    df = df.dropna(subset=["timestamp", "production_kwh"])
    df = df.sort_values("timestamp").set_index("timestamp")
    df = df[["production_kwh"]].resample("15min").sum(min_count=1).dropna()
    df["production_pu"] = df["production_kwh"] / capacities[house_id]
    df["capacity_ratio"] = capacities[house_id] / max(capacities.values())
    return df[["production_pu", "capacity_ratio"]], capacities[house_id]


def create_dedie_pv_features(df: pd.DataFrame) -> pd.DataFrame:
    features = df.copy()
    features["lag_15m"] = features["production_pu"].shift(1)
    features["lag_30m"] = features["production_pu"].shift(2)
    features["lag_1h"] = features["production_pu"].shift(4)
    features["lag_3h"] = features["production_pu"].shift(12)
    features["rolling_mean_1h"] = features["production_pu"].rolling(4, min_periods=1).mean()
    features["rolling_std_1h"] = features["production_pu"].rolling(4, min_periods=1).std().fillna(0)
    features["hour"] = features.index.hour
    features["minute"] = features.index.minute
    features["day_of_week"] = features.index.dayofweek
    features["month"] = features.index.month
    features["is_weekend"] = (features["day_of_week"] >= 5).astype(int)
    return features.dropna()


def transform_dedie_pv_features(
    features: pd.DataFrame,
    target_scaler: MinMaxScaler,
    feature_scaler: MinMaxScaler,
    feature_columns: List[str],
) -> pd.DataFrame:
    transformed = features[feature_columns].copy()
    transformed[["production_pu"]] = target_scaler.transform(transformed[["production_pu"]])
    feature_columns_only = [column for column in feature_columns if column != "production_pu"]
    transformed[feature_columns_only] = feature_scaler.transform(transformed[feature_columns_only])
    return transformed


# Direct, capacity-normalized DEDIE PV BiLSTM (standalone v13 input schema).
_DEDIE_PV_INTERVAL = pd.Timedelta(minutes=15)
_DEDIE_PV_WEATHER_MODEL = "ecmwf_ifs"
_DEDIE_PV_ZONE = "Europe/Athens"
_DEDIE_PV_H5_METADATA = "dedie_v13_metadata"
_dedie_v13_training_lock = asyncio.Lock()


def _dedie_v13_fail(message, status=400):
    raise HTTPException(status_code=status, detail=message)


def _dedie_v13_utc(timestamps, zone):
    stamps = pd.DatetimeIndex(timestamps)
    if stamps.tz is None:
        stamps = stamps.tz_localize(zone, ambiguous="NaT", nonexistent="NaT")
    return stamps.tz_convert("UTC")

def _dedie_v13_meter_series(frame, zone):
    stamps = _dedie_v13_utc(frame.timestamp, zone)
    return pd.Series(frame.energy_kwh.to_numpy()[stamps.notna()], index=stamps.dropna())

@lru_cache(maxsize=64)
def _dedie_v13_irradiance_table(latitude, longitude, start, end, lead, refresh):
    if lead < 0:
        endpoint, model, column = "archive-api.open-meteo.com/v1/archive", "era5", "shortwave_radiation"
    elif lead > 0:
        endpoint, model = "previous-runs-api.open-meteo.com/v1/forecast", _DEDIE_PV_WEATHER_MODEL
        column = f"shortwave_radiation_previous_day{lead}"
    else:
        endpoint, model, column = "api.open-meteo.com/v1/forecast", _DEDIE_PV_WEATHER_MODEL, "shortwave_radiation"
    args = {"latitude": latitude, "longitude": longitude, "start_date": start, "end_date": end,
            "hourly": column, "timezone": "UTC", "timeformat": "unixtime", "models": model}
    with urlopen(f"https://{endpoint}?" + urlencode(args), timeout=30) as response:
        hourly = json.load(response)["hourly"]
    return pd.Series(hourly[column], index=pd.to_datetime(hourly["time"], unit="s", utc=True), dtype=float)

def _dedie_v13_radiation(stamps, coordinates, origin=None, *, historical=False, allow_missing=False):
    # The provider labels hourly _dedie_v13_radiation averages at the end of the measured hour.
    # Request UTC dates even when the forecast window starts at Athens midnight.
    hours = (stamps.tz_convert("UTC") + _DEDIE_PV_INTERVAL / 2).ceil("h")
    now = pd.Timestamp.now(tz="UTC")
    live = origin is not None and origin >= now - pd.Timedelta(minutes=30)
    lead = -1 if historical else (0 if live else 1)
    if origin is not None and not live and not historical:
        lead = max(1, int(np.ceil((hours.max() - origin) / pd.Timedelta(days=1))))
    if lead > 7:
        raise ValueError("Archived weather supports a maximum forecast window of seven days.")
    args = (coordinates["latitude"], coordinates["longitude"],
            str(hours.min().date()), str(hours.max().date()), lead)
    data = _dedie_v13_irradiance_table(*args, str(now.floor("15min")) if live else None)
    values = data.reindex(hours).to_numpy()
    if not allow_missing and not np.isfinite(values).all():
        raise ValueError("No complete forecast irradiance coverage for the requested period.")
    return np.maximum(values, 0), lead

def _dedie_v13_local_days(stamps, zone):
    return stamps.tz_convert(zone).tz_localize(None).normalize()

def _dedie_v13_test_days(meters, coordinates, zone, cutoff, *, stable_limit=1, excluded=()):
    complete = None
    for meter in meters.values():
        day_counts = pd.Series(1, index=_dedie_v13_local_days(meter.index, zone)).groupby(level=0).sum()
        # With a normal 96-interval day we can score the exact same prior-day slots.
        available = set(day_counts[day_counts == 96].index)
        complete = available if complete is None else complete & available
    eligible = complete.difference(pd.to_datetime(list(excluded)))
    candidates = sorted(day for day in eligible
                        if day - pd.Timedelta(days=1) in eligible
                        and day.tz_localize(zone) + pd.DateOffset(days=1) <= cutoff)
    if len(candidates) < 12:
        _dedie_v13_fail("Need at least 12 complete days before validation to reserve independent weather test days.")
    first, last = candidates[0], candidates[-1]
    stamps = pd.date_range((first - pd.Timedelta(days=1)).tz_localize(zone),
                           (last + pd.Timedelta(days=1)).tz_localize(zone), freq=_DEDIE_PV_INTERVAL, inclusive="left")
    try:
        irradiance, _ = _dedie_v13_radiation(stamps, coordinates)
    except (OSError, ValueError, KeyError) as exc:
        _dedie_v13_fail(f"Cannot prepare archived PV irradiance to select test dates: {exc}", 503)
    totals = pd.Series(irradiance, index=_dedie_v13_local_days(stamps, zone)).groupby(level=0).sum()
    changes = totals.pct_change(fill_method=None).reindex(candidates).dropna()
    production_changes = pd.concat([
        meter.groupby(_dedie_v13_local_days(meter.index, zone)).sum().asfreq("D").pct_change(fill_method=None).abs()
        for meter in meters.values()
    ], axis=1).max(axis=1, skipna=False)
    stable = changes[changes.abs() <= 0.05]
    stable_order = production_changes.reindex(stable.index).dropna().sort_values(kind="stable")
    selections = {}
    groups = (("falling_irradiance", changes[changes < -0.05].sort_values()),
              ("rising_irradiance", changes[changes > 0.05].sort_values(ascending=False)),
              ("stable_irradiance", stable_order))
    for label, days in groups:
        remaining = stable_limit if label == "stable_irradiance" else 1
        for day in days.index:
            if all(abs((day - picked).days) >= 4 for picked in selections):
                selections[day] = {"weather_group": label,
                                   "forecast_irradiance_change_percent": float(100 * changes.loc[day])}
                remaining -= 1
                if remaining == 0:
                    break
    if not selections:
        _dedie_v13_fail("No complete test days with available archived irradiance.")
    return {day.date().isoformat(): info for day, info in sorted(selections.items())}

def _dedie_v13_weather_sample_weights(stamps, irradiance, zone):
    days = _dedie_v13_local_days(stamps, zone)
    hourly = pd.Series(irradiance, index=days)
    daily = hourly.groupby(level=0).sum()
    prior = daily.reindex(daily.index - pd.Timedelta(days=1)).to_numpy()
    change = np.abs(daily.to_numpy() - prior) / np.maximum(prior, 1)
    weights = pd.Series(1 + np.clip(np.nan_to_num(change, nan=0.0) * 2, 0, 1.5), index=daily.index)
    return weights.reindex(days).to_numpy(dtype=np.float32)

def _dedie_v13_history_input(readings, energy_scale):
    available = np.isfinite(readings)
    return np.stack((np.where(available, readings / energy_scale, 0), available), axis=-1).astype(np.float32)

def _dedie_v13_training_windows(meter, daylight, zone, cutoff, reserved, horizon):
    stamps = meter.index
    step = _DEDIE_PV_INTERVAL.value
    local = stamps.tz_convert(zone)
    on_hour = local.minute == 0
    if horizon == 96:
        midnight = local[on_hour & (local.hour == 0)]
        next_midnight = midnight.tz_localize(None) + pd.DateOffset(days=1)
        full_day = next_midnight.tz_localize(zone).asi8 - midnight.asi8 == 96 * step
        origins = midnight.asi8[full_day]
    else:
        origins = stamps.asi8[on_hour]
    leads = np.broadcast_to(np.arange(horizon), (len(origins), horizon))
    targets = origins[:, None] + leads * step
    ids = stamps.get_indexer(pd.to_datetime(targets.ravel(), utc=True)).reshape(targets.shape)
    past = origins[:, None] - np.arange(PV_DEDIE_LOOK_BACK, 0, -1) * step
    past_ids = stamps.get_indexer(pd.to_datetime(past.ravel(), utc=True)).reshape(past.shape)
    indexed = ids.clip(0)
    blocked = _dedie_v13_local_days(stamps, zone).isin(pd.to_datetime(list(reserved)))
    fit = targets[:, -1] < cutoff.value
    validation = targets[:, 0] >= cutoff.value
    safe = np.all((ids >= 0) & ~blocked[indexed], axis=1)
    safe &= ~np.any((past_ids >= 0) & blocked[past_ids.clip(0)], axis=1)
    mask = daylight[indexed]
    keep = safe & (fit | validation) & mask.any(axis=1)
    return indexed[keep], past_ids[keep], leads[keep], mask[keep], fit[keep]


def _dedie_v13_future_input(values, positions, leads):
    return np.concatenate((values[positions], (leads[..., None] + 1) / 96), axis=-1).astype(np.float32)

def _dedie_v13_prior_day_input(meter, target_times, origins, zone, energy_scale, reserved=()):
    local_previous = target_times.tz_convert(zone).tz_localize(None) - pd.Timedelta(days=1)
    prior = local_previous.tz_localize(zone, ambiguous="NaT", nonexistent="NaT").tz_convert("UTC")
    readings = meter.reindex(prior).to_numpy()
    available = prior.notna() & (prior < origins)
    available &= ~local_previous.normalize().isin(pd.to_datetime(list(reserved)))
    return _dedie_v13_history_input(np.where(available, readings, np.nan), energy_scale)

def _dedie_v13_build_model(tf):
    keras = tf.keras
    history = keras.Input(shape=(PV_DEDIE_LOOK_BACK, 2), name="history")
    future = keras.Input(shape=(None, 8), name="future")
    recent = keras.layers.Bidirectional(keras.layers.LSTM(24))(history)
    weather_path = keras.layers.Bidirectional(keras.layers.LSTM(24, return_sequences=True))(future)
    recent = keras.layers.Reshape((1, 48))(recent)
    # Broadcast the encoded history across the requested time axis.
    repeated = keras.layers.Add()([recent, keras.layers.Rescaling(0)(weather_path)])
    joined = keras.layers.Concatenate()([repeated, weather_path, future])
    joined = keras.layers.Dense(32, activation="relu")(joined)
    energy = keras.layers.Dense(1, activation="softplus",
                               bias_initializer=keras.initializers.Constant(-2))(joined)
    return keras.Model({"history": history, "future": future}, energy)


def _dedie_v13_sun(stamps, coordinates):
    """Approximate geometric solar elevation and azimuth from UTC timestamps."""
    times = stamps.tz_convert("UTC")
    hour = times.hour.to_numpy() + times.minute.to_numpy() / 60 + times.second.to_numpy() / 3600
    days = np.where(times.is_leap_year, 366, 365)
    angle = 2 * np.pi / days * (times.dayofyear.to_numpy() - 1 + (hour - 12) / 24)
    eqtime = 229.18 * (.000075 + .001868*np.cos(angle) - .032077*np.sin(angle)
                       - .014615*np.cos(2*angle) - .040849*np.sin(2*angle))
    decl = (.006918 - .399912*np.cos(angle) + .070257*np.sin(angle) - .006758*np.cos(2*angle)
            + .000907*np.sin(2*angle) - .002697*np.cos(3*angle) + .00148*np.sin(3*angle))
    latitude = np.deg2rad(coordinates["latitude"])
    hour_angle = np.deg2rad((hour*60 + eqtime + 4*coordinates["longitude"]) / 4 - 180)
    elevation = np.sin(latitude)*np.sin(decl) + np.cos(latitude)*np.cos(decl)*np.cos(hour_angle)
    azimuth = np.arctan2(np.sin(hour_angle),
                        np.cos(hour_angle)*np.sin(latitude) - np.tan(decl)*np.cos(latitude)) + np.pi
    return elevation, azimuth


def _dedie_v13_context(stamps, coordinates, irradiance, capacity, maximum):
    midpoint, azimuth = _dedie_v13_sun(stamps + _DEDIE_PV_INTERVAL/2, coordinates)
    start, _ = _dedie_v13_sun(stamps, coordinates)
    end, _ = _dedie_v13_sun(stamps + _DEDIE_PV_INTERVAL, coordinates)
    features = np.column_stack((irradiance/1000, midpoint, np.sin(azimuth), np.cos(azimuth),
                                np.full(len(stamps), capacity/maximum))).astype(np.float32)
    return features, np.maximum.reduce([start, midpoint, end]) > 0


def _dedie_v13_meter(house_id):
    frame, capacity = load_dedie_pv_house(house_id)
    return _dedie_v13_meter_series(
        frame.reset_index().assign(energy_kwh=frame.production_pu.to_numpy()*capacity), _DEDIE_PV_ZONE), capacity


def _dedie_v13_train(house_ids):
    import tensorflow as tf

    meters = {}
    capacities = {}
    for key in house_ids:
        meters[key], capacities[key] = _dedie_v13_meter(key)
    maximum = max(load_dedie_pv_capacity_map().values())
    common_start = max(meter.index.min() for meter in meters.values())
    common_end = min(meter.index.max() for meter in meters.values())
    if not common_start < common_end:
        _dedie_v13_fail("Selected sites need overlapping PV history.")
    cutoff = common_start + (common_end-common_start)*.9
    coordinates = {"latitude": 37.88333, "longitude": 23.93333}
    excluded_outages = ("2026-05-02",)
    reserved = _dedie_v13_test_days(meters, coordinates, _DEDIE_PV_ZONE, cutoff, stable_limit=3,
                                   excluded=excluded_outages)
    excluded = set(reserved).union(excluded_outages)
    calibration_start = (cutoff + (common_end - cutoff) * .75).tz_convert(_DEDIE_PV_ZONE).normalize()
    fitting = {horizon: [] for horizon in (4, 8, 96)}
    validating = {horizon: [] for horizon in fitting}
    calibration_rows = {}
    reserved_dates = pd.to_datetime(list(reserved))
    normalized = pd.concat({key: meter / (capacities[key] / 4) for key, meter in meters.items()}, axis=1)
    peer_production = (normalized > .03).sum(axis=1)
    for key, meter in meters.items():
        stamps = meter.index
        irradiance, _ = _dedie_v13_radiation(stamps, coordinates)
        historical, _ = _dedie_v13_radiation(stamps, coordinates, historical=True)
        forecast_values, daylight = _dedie_v13_context(stamps, coordinates, irradiance, capacities[key], maximum)
        observed_values = forecast_values.copy()
        observed_values[:, 0] = historical / 1000
        weather_weights = _dedie_v13_weather_sample_weights(stamps, irradiance, _DEDIE_PV_ZONE)
        scale = capacities[key] / 4
        readings = meter.to_numpy()
        issue = np.zeros(len(stamps), dtype=bool)
        suspect = ((readings / scale <= .001) & (historical >= 150) &
                   (peer_production.reindex(stamps, fill_value=0).to_numpy() >= 3))
        starts, ends = np.flatnonzero(np.diff(np.r_[False, suspect, False])).reshape(-1, 2).T
        for start, end in zip(starts, ends):
            if end - start >= 16 and stamps[end - 1] - stamps[start] == (end - start - 1) * _DEDIE_PV_INTERVAL:
                issue[start:end] = True
        for horizon in fitting:
            targets, past, leads, daylight_mask, fit = _dedie_v13_training_windows(
                meter, daylight, _DEDIE_PV_ZONE, cutoff, excluded, horizon)
            within = ~fit & (stamps.asi8[targets[:, -1]] <= common_end.value)
            val = within & (stamps.asi8[targets[:, -1]] < calibration_start.value)
            history = _dedie_v13_history_input(np.where(past >= 0, readings[past.clip(0)], np.nan), scale)
            history[np.flatnonzero(fit)[::10]] = 0
            origins = stamps[targets[:, 0]]
            previous = _dedie_v13_prior_day_input(meter, stamps[targets.ravel()],
                        origins.repeat(horizon), _DEDIE_PV_ZONE, scale, excluded)
            previous = previous.reshape(len(targets), horizon, 2)
            future = np.concatenate((_dedie_v13_future_input(forecast_values, targets, leads), previous), axis=-1)
            observed = np.concatenate((_dedie_v13_future_input(observed_values, targets, leads), previous), axis=-1)
            y = (readings[targets] / scale).astype(np.float32)[..., None]
            weights = daylight_mask.astype(np.float32)
            fitting[horizon].append((history[fit], future[fit], observed[fit], y[fit],
                                     (weights * weather_weights[targets])[fit]))
            validating[horizon].append((history[val], future[val], y[val], weights[val]))
            # Use the reserved days for MAE. Retain the late calibration split
            # as a fallback if a horizon has no usable reserved windows.
            held_targets, held_past, held_leads, held_daylight, _ = _dedie_v13_training_windows(
                meter, daylight, _DEDIE_PV_ZONE, cutoff, excluded_outages, horizon)
            local = stamps[held_targets[:, 0]].tz_convert(_DEDIE_PV_ZONE)
            held_days = local.tz_localize(None).normalize()
            use = held_days.isin(reserved_dates)
            if horizon == 8:
                use &= local.hour % 2 == 0
            held_targets, held_past, held_leads, held_daylight = (
                array[use] for array in (held_targets, held_past, held_leads, held_daylight))
            if len(held_targets):
                held_origins = stamps[held_targets[:, 0]]
                held_history = _dedie_v13_history_input(
                    np.where(held_past >= 0, readings[held_past.clip(0)], np.nan), scale)
                held_prior = _dedie_v13_prior_day_input(
                    meter, stamps[held_targets.ravel()], held_origins.repeat(horizon),
                    _DEDIE_PV_ZONE, scale, excluded_outages).reshape(-1, horizon, 2)
                held_future = np.concatenate((_dedie_v13_future_input(forecast_values, held_targets, held_leads),
                                              held_prior), axis=-1)
                held_actual = (readings[held_targets] / scale).astype(np.float32)[..., None]
                calibration_rows[key, horizon] = (held_history, held_future, held_actual,
                    stamps.asi8[held_targets] // _DEDIE_PV_INTERVAL.value, held_leads,
                    held_daylight & ~issue[held_targets], scale)
            else:
                calibrate = within & (stamps.asi8[targets[:, 0]] >= calibration_start.value)
                calibration_rows[key, horizon] = (history[calibrate], future[calibrate], y[calibrate],
                    stamps.asi8[targets[calibrate]] // _DEDIE_PV_INTERVAL.value, leads[calibrate],
                    daylight_mask[calibrate] & ~issue[targets[calibrate]], scale)

    fitting = {horizon: tuple(map(np.concatenate, zip(*rows))) for horizon, rows in fitting.items()}
    validating = {horizon: tuple(map(np.concatenate, zip(*rows))) for horizon, rows in validating.items()}
    for horizon in fitting:
        if not len(fitting[horizon][0]) or not len(validating[horizon][0]):
            _dedie_v13_fail(f"Need complete {horizon}-interval windows before and after the validation cutoff.")

    def dataset(groups, *, observed=False, training=False):
        batches = []
        for rows in groups.values():
            hist, future = rows[:2]
            if observed:
                future = rows[2]
            labels, weights = rows[-2:]
            part = tf.data.Dataset.from_tensor_slices(({"history": hist, "future": future}, labels, weights))
            if training:
                part = part.shuffle(min(len(labels), 4096), seed=42)
            batches.append(part.batch(256))
        if training:
            count = sum(int(part.cardinality()) for part in batches)
            mixed = tf.data.Dataset.sample_from_datasets(batches, seed=42, stop_on_empty_dataset=False)
            return mixed.apply(tf.data.experimental.assert_cardinality(count))
        return batches[0].concatenate(batches[1]).concatenate(batches[2])

    tf.keras.utils.set_random_seed(42)
    model = _dedie_v13_build_model(tf)
    model.compile(optimizer="adam", loss="mae")
    first = model.fit(dataset(fitting, observed=True, training=True), epochs=10, verbose=0)
    model.compile(optimizer=tf.keras.optimizers.Adam(.0005), loss="mae", weighted_metrics=[])
    stop = tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=5, restore_best_weights=True)
    second = model.fit(dataset(fitting, training=True), validation_data=dataset(validating),
                       epochs=40, callbacks=[stop], verbose=2)
    if stop.best_weights is not None:
        model.set_weights(stop.best_weights)
    residuals = {key: {} for key in house_ids}
    for (key, horizon), (history, future, actual, slots, leads, daylight, scale) in calibration_rows.items():
        if not len(actual):
            continue
        predicted = model.predict({"history": history, "future": future}, batch_size=256, verbose=0)
        predicted = np.clip(predicted, 0, 1)
        group = residuals[key].setdefault(str(horizon) if horizon < 96 else "day", {})
        for row, col in zip(*np.nonzero(daylight)):
            error = float((actual[row, col, 0] - predicted[row, col, 0]) * scale)
            if np.isfinite(error):
                group[f"{int(slots[row, col])}:{int(leads[row, col])}"] = round(error, 5)
    metadata = {
        "interval_calibration": {"method": "mae", "reserved_dates": list(reserved),
                                 "fallback_starts_at": calibration_start.isoformat()},
        "excluded_outage_dates": list(excluded_outages),
        "model_schema": "standalone-weather-bilstm-pv-v13", "trained_houses": house_ids,
        "capacity_kw": capacities, "maximum_capacity_kw": maximum, "weather_location": coordinates,
        "forecast_sequence": "continuous",
        "training_samples": sum(len(rows[0]) for rows in fitting.values()),
        "validation_samples": sum(len(rows[0]) for rows in validating.values()), "test_days": reserved,
        "epochs_completed": len(first.history["loss"]) + len(second.history["loss"]),
    }
    # Keep weights and metadata in a single object so concurrent readers see a consistent model.
    buffer = io.BytesIO()
    with h5py.File(buffer, "w") as artifact:
        model.save(artifact, include_optimizer=False)
        artifact.attrs[_DEDIE_PV_H5_METADATA] = json.dumps(metadata)
        serialized = np.frombuffer(json.dumps(residuals, allow_nan=False).encode(), dtype=np.uint8)
        artifact.create_dataset("dedie_interval_residuals", data=serialized, compression="gzip")
    return buffer.getvalue(), metadata


async def train_dedie_pv_model(house_ids: List[str]):
    if _dedie_v13_training_lock.locked():
        _dedie_v13_fail("DEDIE PV training is already running.", 409)
    async with _dedie_v13_training_lock:
        try:
            data, metadata = await asyncio.to_thread(_dedie_v13_train, house_ids)
            await asyncio.to_thread(minio_client.put_object, MINIO_BUCKET, PV_DEDIE_MODEL_KEY,
                                    io.BytesIO(data), len(data), content_type="application/x-hdf5")
        except HTTPException:
            raise
        except (OSError, ValueError, KeyError) as exc:
            _dedie_v13_fail(f"Cannot prepare DEDIE PV training: {exc}", 503)
    return {"message": "Dedie PV model trained.", **metadata}


def _dedie_v13_load():
    try:
        response = minio_client.get_object(MINIO_BUCKET, PV_DEDIE_MODEL_KEY)
    except S3Error as exc:
        if exc.code in ("NoSuchKey", "NoSuchBucket"):
            _dedie_v13_fail("Train the DEDIE PV model first.", 409)
        raise
    try:
        data = response.read()
    finally:
        response.close()
        response.release_conn()
    with h5py.File(io.BytesIO(data), "r") as artifact:
        info = artifact.attrs.get(_DEDIE_PV_H5_METADATA)
        if info is None:
            return None, None
        metadata = json.loads(info)
        if "dedie_interval_residuals" in artifact:
            metadata["interval_residuals_kwh"] = json.loads(artifact["dedie_interval_residuals"][:].tobytes())
        return load_model(artifact, compile=False), metadata


def _dedie_v13_window(start, intervals):
    if start is None:
        tomorrow = pd.Timestamp.now(tz=_DEDIE_PV_ZONE).normalize() + pd.DateOffset(days=1)
        first = tomorrow
    else:
        try:
            first = pd.Timestamp(start)
            first = first.tz_localize(_DEDIE_PV_ZONE, ambiguous="NaT", nonexistent="NaT") if first.tzinfo is None else first.tz_convert(_DEDIE_PV_ZONE)
            if pd.isna(first) or first.tz_convert("UTC") != first.tz_convert("UTC").floor("15min"):
                raise ValueError("Not a quarter-hour boundary.")
        except (TypeError, ValueError):
            _dedie_v13_fail("Use an ISO date/time aligned to a quarter-hour for start. Include the UTC offset for an ambiguous local time.")
    if intervals is not None:
        return pd.date_range(first, periods=intervals, freq=_DEDIE_PV_INTERVAL)
    end = first.normalize() + pd.DateOffset(days=1)
    return pd.date_range(first, end, freq=_DEDIE_PV_INTERVAL, inclusive="left")


def _dedie_v13_add_bounds(individual, combined, capacities, targets, daylight, metadata):
    residuals = metadata.get("interval_residuals_kwh")
    if not residuals:
        return
    count = len(targets)
    mode = "4" if count <= 4 else "8" if count <= 8 else "day"
    elevation = np.maximum.reduce([
        _dedie_v13_sun(targets + offset, metadata["weather_location"])[0]
        for offset in (pd.Timedelta(0), _DEDIE_PV_INTERVAL / 2, _DEDIE_PV_INTERVAL)
    ])
    taper = np.clip(elevation / np.sin(np.deg2rad(25)), 0, 1)
    series = [([key], rows) for key, rows in individual.items()]
    series.append((list(individual), combined))
    for keys, rows in series:
        limit = sum(capacities[key] for key in keys) / 4
        tables = [residuals.get(key, {}).get(mode, {}) for key in keys]
        method = metadata.get("interval_calibration", {}).get("method")
        if method == "mae":
            absolute_errors = []
            for pair in sorted(set().union(*tables)):
                matched = [(key, table[pair]) for key, table in zip(keys, tables) if pair in table]
                matched_capacity = sum(capacities[key] for key, _ in matched) / 4
                if matched_capacity >= .75 * limit:
                    # Use partial fleet observations when they cover most capacity.
                    absolute_errors.append(abs(sum(error for _, error in matched)) * limit / matched_capacity)
            fallback = float(np.mean(absolute_errors)) if len(absolute_errors) >= 30 else None
            margins, anchors = {}, []
        else:
            aligned = set(tables[0]).intersection(*tables[1:])
            buckets = {}
            # Sum signed site errors at a common target and lead before taking magnitudes.
            for pair in sorted(aligned):
                lead = int(pair.split(":")[1])
                buckets.setdefault(lead // 8, []).append(abs(sum(table[pair] for table in tables)))
            pooled = [error for errors in buckets.values() for error in errors]
            fallback = np.quantile(pooled, .8) if len(pooled) >= 30 else None
            margins = {bucket: np.quantile(errors, .8) for bucket, errors in buckets.items() if len(errors) >= 30}
            anchors = sorted(margins)
        for lead, (row, lit) in enumerate(zip(rows, daylight)):
            row["lower_bound"] = row["upper_bound"] = None
            if not lit:
                row["lower_bound"] = row["upper_bound"] = 0.0
                continue
            if lead >= 96:
                continue
            margin = (np.interp(lead, [bucket * 8 + 3.5 for bucket in anchors], [margins[bucket] for bucket in anchors])
                      if anchors else fallback)
            if margin is not None:
                width = margin * taper[lead]
                prediction = row["forecasted_production_kwh"]
                row["lower_bound"] = float(np.clip(prediction - width, 0, limit))
                row["upper_bound"] = float(np.clip(prediction + width, 0, limit))


def _dedie_v13_forecast(model, metadata, house_ids, stamps, include_actuals):
    targets = stamps.tz_convert("UTC")
    origin = targets[0]
    coordinates = metadata["weather_location"]
    irradiance, lead = _dedie_v13_radiation(targets, coordinates, origin)
    sequence = metadata.get("forecast_sequence", "eight_interval_blocks")
    if sequence == "continuous":
        positions = np.arange(len(stamps))[None, :]
    else:
        block = PV_DEDIE_FORECAST_HORIZON
        padded_length = ((len(stamps) + block - 1) // block) * block
        positions = np.minimum(np.arange(padded_length), len(stamps) - 1).reshape(-1, block)
    individual, actuals = {}, {}
    reading_counts, capacities = {}, {}
    for key in house_ids:
        meter, capacity = _dedie_v13_meter(key)
        capacity = metadata["capacity_kw"].get(key, capacity)
        capacities[key] = capacity
        history = meter.loc[meter.index < origin]
        previous = pd.date_range(end=origin-_DEDIE_PV_INTERVAL, periods=PV_DEDIE_LOOK_BACK, freq=_DEDIE_PV_INTERVAL)
        readings = history.reindex(previous).to_numpy()
        reading_counts[key] = int(np.isfinite(readings).sum())
        scale = capacity/4
        values, daylight = _dedie_v13_context(targets, coordinates, irradiance, capacity, metadata["maximum_capacity_kw"])
        future = _dedie_v13_future_input(values, positions, positions)
        prior = _dedie_v13_prior_day_input(history, targets[positions.ravel()], origin, _DEDIE_PV_ZONE, scale)
        inputs = {"history": np.repeat(_dedie_v13_history_input(readings, scale)[None], len(positions), axis=0),
                  "future": np.concatenate((future, prior.reshape(*positions.shape, 2)), axis=-1)}
        output = model(inputs, training=False).numpy().ravel()[:len(stamps)]*scale
        if not np.isfinite(output).all():
            _dedie_v13_fail(f"Nonfinite DEDIE model output for site {key}.", 500)
        if sequence == "continuous":
            np.clip(output, 0, scale, out=output)
        output[~daylight] = 0
        individual[key] = output
        if include_actuals:
            actuals[key] = meter.reindex(targets).to_numpy()

    def points(values, measured=None):
        rows = [{"step": i+1, "timestamp": stamp.isoformat(),
                 "forecasted_production_kwh": round(float(values[i]), 4)} for i, stamp in enumerate(stamps)]
        if measured is not None:
            for row, value in zip(rows, measured):
                row["actual_kwh"] = float(value) if np.isfinite(value) else None
        return rows

    combined = points(np.sum(list(individual.values()), axis=0),
                      np.sum(list(actuals.values()), axis=0) if actuals else None)
    individual_points = {key: points(values, actuals.get(key)) for key, values in individual.items()}
    _dedie_v13_add_bounds(individual_points, combined, capacities, targets, daylight, metadata)
    result = {"model_schema": metadata["model_schema"], "house_ids": house_ids,
              "trained_houses": metadata["trained_houses"], "signal": "active-",
              "forecast": combined, "combined": combined, "start": stamps[0].isoformat(),
              "intervals": len(stamps), "recent_readings_used": reading_counts,
              "forecast_sequence": sequence,
              "archived_forecast_lead_days": lead or None,
              "individual": individual_points}
    if metadata.get("interval_calibration", {}).get("method") == "mae":
        result["margin_method"] = "mae"
    if len(house_ids) == 1:
        result.update(house_id=house_ids[0], capacity_kw=metadata["capacity_kw"].get(house_ids[0])
                      or load_dedie_pv_capacity_map()[house_ids[0]])
    return result


async def _dedie_pv_result(house_id, house_ids, start, intervals, *, plot=False):
    if house_id and house_ids:
        _dedie_v13_fail("Use house_id or house_ids.")
    selection = next((value.strip() for value in (house_ids, house_id) if value and value.strip()), None)
    model, metadata = await asyncio.to_thread(_dedie_v13_load)
    if model is None:
        if start is not None or intervals is not None or (selection and ("," in selection or selection.lower() == "all")):
            _dedie_v13_fail("Train the v13 DEDIE model to request custom windows or multiple sites.", 409)
        if plot:
            return await plot_dedie_pv_model(selection)
        if not selection:
            _dedie_v13_fail("Select a house or train v13 to forecast all trained houses.")
        return await forecast_dedie_pv_model(selection, 96)
    keys = parse_dedie_house_ids(selection) if selection else metadata["trained_houses"]
    try:
        result = await asyncio.to_thread(_dedie_v13_forecast, model, metadata, keys,
                                         _dedie_v13_window(start, intervals), plot)
    except (OSError, ValueError, KeyError) as exc:
        _dedie_v13_fail(f"Cannot prepare DEDIE forecast: {exc}", 503)
    if not plot:
        return result
    fig = go.Figure()
    for label, rows in [("Combined", result["combined"]), *result["individual"].items()]:
        visible = True if label == "Combined" else "legendonly"
        times = [point["timestamp"] for point in rows]
        if any(point.get("upper_bound") is not None for point in rows):
            for field in ("lower_bound", "upper_bound"):
                fig.add_scatter(x=times, y=[point.get(field) for point in rows], mode="lines",
                                line=dict(width=0), hoverinfo="skip", showlegend=False,
                                fill="tonexty" if field == "upper_bound" else None,
                                fillcolor="rgba(37, 99, 235, 0.20)", legendgroup=label, visible=visible)
        fig.add_scatter(x=times, y=[point["forecasted_production_kwh"] for point in rows],
                        name=f"{label} forecast", line=dict(color="#2563eb"),
                        legendgroup=label, visible=visible)
        if any(point["actual_kwh"] is not None for point in rows):
            fig.add_scatter(x=times, y=[point["actual_kwh"] for point in rows],
                            name=f"{label} actual", line=dict(color="#c26413"),
                            legendgroup=label, visible=visible, showlegend=label == "Combined")
    title = "DEDIE PV production"
    if any(point.get("upper_bound") is not None for point in result["combined"]):
        title += (" with MAE margin" if metadata.get("interval_calibration", {}).get("method") == "mae"
                  else " with 80% prediction band")
    fig.update_layout(template="plotly_white", hovermode="x unified", title=title,
                      xaxis_title="Athens time", yaxis_title="kWh per 15 minutes")
    output = os.path.join(os.path.dirname(__file__), "pv_dedie_predictions.html")
    await asyncio.to_thread(fig.write_html, output)
    return {"saved": output, "plotted_houses": keys, **result}


async def forecast_dedie_pv_model(
    house_id: str,
    horizon: int = Query(PV_DEDIE_FORECAST_HORIZON, ge=1, le=96,
                         description="Number of 15-minute steps to forecast."),
):
    """Forecast Dedie PV production for a house using the shared Dedie PV model."""
    try:
        model = await get_object_from_minio(MINIO_BUCKET, PV_DEDIE_MODEL_KEY)
        target_scaler = await get_object_from_minio(MINIO_BUCKET, PV_DEDIE_SCALER_TARGET_KEY)
        feature_scaler = await get_object_from_minio(MINIO_BUCKET, PV_DEDIE_SCALER_FEATURES_KEY)
        feature_columns = await get_object_from_minio(MINIO_BUCKET, PV_DEDIE_FEATURE_NAMES_KEY)
        trained_houses_data = await get_object_from_minio(MINIO_BUCKET, PV_DEDIE_HOUSES_KEY)
        mae = await get_object_from_minio(MINIO_BUCKET, PV_DEDIE_MAE_KEY)

        _, capacity_kw = load_dedie_pv_house(house_id)
        trained_houses = json.loads(trained_houses_data.decode("utf-8"))
        raw_frame, _ = load_dedie_pv_house(house_id)
        if len(raw_frame) < PV_DEDIE_LOOK_BACK + 13:
            raise HTTPException(status_code=400, detail=f"Not enough Dedie history for house {house_id}")

        predictions = []
        for _ in range(horizon):
            feature_frame = create_dedie_pv_features(raw_frame)
            transformed = transform_dedie_pv_features(
                feature_frame, target_scaler, feature_scaler, feature_columns
            )
            current_input = transformed.iloc[-PV_DEDIE_LOOK_BACK:].values
            prediction_scaled = model.predict(
                current_input.reshape(1, PV_DEDIE_LOOK_BACK, -1), verbose=0
            )[0, 0]
            prediction_pu = float(target_scaler.inverse_transform([[prediction_scaled]])[0, 0])
            prediction_pu = max(0.0, prediction_pu)
            next_timestamp = raw_frame.index[-1] + pd.Timedelta(minutes=15)
            raw_frame.loc[next_timestamp] = {
                "production_pu": prediction_pu,
                "capacity_ratio": raw_frame["capacity_ratio"].iloc[-1],
                "production_kwh": prediction_pu * capacity_kw,
            }
            predictions.append(prediction_pu * capacity_kw)
        
        tomorrow = datetime.now(ZoneInfo("Europe/Athens")).date() + timedelta(days=1)
        forecast_start = datetime.combine(tomorrow, datetime.min.time())

        mae_kwh = float(mae) * capacity_kw
        return {
            "house_id": house_id,
            "capacity_kw": round(float(capacity_kw), 2),
            "signal": "active-",
            "trained_houses": trained_houses,
            "forecast": [
                {
                    "step": index + 1,
                     "timestamp": (
                        forecast_start + timedelta(minutes=15 * index)
                    ).isoformat(),
                    "forecasted_production_kwh": round(float(value), 4),
                    "lower_bound": round(max(0.0, float(value - mae_kwh)), 4),
                    "upper_bound": round(float(value + mae_kwh), 4),
                }
                for index, value in enumerate(predictions)
            ],
        }
    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"Dedie PV forecast error for house {house_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    
async def plot_dedie_pv_model(house_id: Optional[str] = None):
    """Generate a validation plot for one Dedie house or all training houses."""
    try:
        model = await get_object_from_minio(MINIO_BUCKET, PV_DEDIE_MODEL_KEY)
        target_scaler = await get_object_from_minio(MINIO_BUCKET, PV_DEDIE_SCALER_TARGET_KEY)
        feature_scaler = await get_object_from_minio(MINIO_BUCKET, PV_DEDIE_SCALER_FEATURES_KEY)
        feature_columns = await get_object_from_minio(MINIO_BUCKET, PV_DEDIE_FEATURE_NAMES_KEY)
        trained_houses_data = await get_object_from_minio(MINIO_BUCKET, PV_DEDIE_HOUSES_KEY)
        trained_houses = json.loads(trained_houses_data.decode("utf-8"))
        houses_to_plot = [house_id] if house_id else trained_houses
        for selected_house in houses_to_plot:
            load_dedie_pv_house(selected_house)

        fig = go.Figure()
        for selected_house in houses_to_plot:
            raw_frame, capacity_kw = load_dedie_pv_house(selected_house)
            feature_frame = create_dedie_pv_features(raw_frame)
            transformed = transform_dedie_pv_features(
                feature_frame, target_scaler, feature_scaler, feature_columns
            )
            transformed_for_sequences = transformed.rename(columns={"production_pu": "production_kwh"})
            X, y = create_pv_sequences(transformed_for_sequences, PV_DEDIE_LOOK_BACK)
            split_idx = int(len(X) * 0.9)
            y_pred = model.predict(X[split_idx:], verbose=0)
            actual = target_scaler.inverse_transform(y[split_idx:]).flatten() * capacity_kw
            predicted = target_scaler.inverse_transform(y_pred).flatten() * capacity_kw
            fig.add_trace(go.Scatter(y=actual, name=f"House {selected_house} actual"))
            fig.add_trace(go.Scatter(y=predicted, name=f"House {selected_house} predicted"))

        fig.update_layout(
            title="Predicted vs Actual - Dedie PV Production",
            xaxis_title="Validation Time Index",
            yaxis_title="Production (kWh per 15 minutes)",
        )
        output_path = os.path.join(os.path.dirname(__file__), "pv_dedie_predictions.html")
        fig.write_html(output_path)
        return {"saved": output_path, "plotted_houses": houses_to_plot, "trained_houses": trained_houses}
    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"Dedie PV plot error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ─── TRAIN ───────────────────────────────────────────────────────
@app.post("/pv/train", tags=["PV Production Forecasting"])
async def train_pv_model(
    dedie: bool = Query(False, description="Use Dedie active- PV data instead of StoreNet."),
    house_ids: Optional[str] = Query(
        None,
        description="Comma-separated DEDIE site IDs, all, or omit to train all DEDIE sites.",
    ),
):
    """Train PV forecasting. With dedie=true, train the direct v13 BiLSTM.

    For DEDIE, omit house_ids or use all for every site. A comma-separated
    list trains the shared model on those sites. Actual PV readings are
    the target. Training uses historical irradiance first, then archived
    forecast irradiance, with reserved test days and chronological validation.
    """
    try:
        if dedie:
            selected_houses = parse_dedie_house_ids(house_ids.strip() if house_ids and house_ids.strip() else "all")
            return await train_dedie_pv_model(selected_houses)

        df = load_pv_csv()
        df = create_pv_features(df)

        feature_columns = df.columns.tolist()  # production_kwh is first after create_pv_features

        pv_target_scaler  = MinMaxScaler()
        pv_feature_scaler = MinMaxScaler()

        feature_cols_only = [c for c in feature_columns if c != "production_kwh"]
        df[["production_kwh"]]   = pv_target_scaler.fit_transform(df[["production_kwh"]])
        df[feature_cols_only]    = pv_feature_scaler.fit_transform(df[feature_cols_only])

        X, y = create_pv_sequences(df, PV_LOOK_BACK)
        X = X.reshape(X.shape[0], X.shape[1], -1)

        split_idx = int(len(X) * 0.9)
        X_train, y_train = X[:split_idx], y[:split_idx]
        X_val,   y_val   = X[split_idx:], y[split_idx:]

        model = Sequential([
            Bidirectional(LSTM(200, activation="tanh", return_sequences=True),
                          input_shape=(PV_LOOK_BACK, X.shape[2])),
            Bidirectional(LSTM(100, activation="tanh", return_sequences=True)),
            Bidirectional(LSTM(50,  activation="tanh", return_sequences=False)),
            Dropout(0.2),
            Dense(1)
        ])
        model.compile(optimizer=Adam(learning_rate=0.001), loss="mean_squared_error")

        early_stop = EarlyStopping(monitor="val_loss", patience=5, restore_best_weights=True)
        model.fit(X_train, y_train, epochs=50, batch_size=8,
                  validation_data=(X_val, y_val), callbacks=[early_stop])

        # Evaluate
        y_pred_val     = model.predict(X_val)
        y_pred_val_inv = pv_target_scaler.inverse_transform(y_pred_val)
        y_val_inv      = pv_target_scaler.inverse_transform(y_val)

        mse  = mean_squared_error(y_val_inv.flatten(),  y_pred_val_inv.flatten())
        mae  = mean_absolute_error(y_val_inv.flatten(), y_pred_val_inv.flatten())
        r2   = r2_score(y_val_inv.flatten(),            y_pred_val_inv.flatten())
        mape = mean_absolute_percentage_error(y_val_inv.flatten(), y_pred_val_inv.flatten()) * 100

        # Upload artefacts to MinIO
        with NamedTemporaryFile(suffix=".h5", delete=True) as tmp:
            model.save(tmp.name)
            tmp.seek(0)
            await put_object_to_minio(MINIO_BUCKET, PV_MODEL_KEY, tmp.read())

        await put_object_to_minio(MINIO_BUCKET, PV_SCALER_TARGET_KEY,   pv_target_scaler)
        await put_object_to_minio(MINIO_BUCKET, PV_SCALER_FEATURES_KEY, pv_feature_scaler)
        await put_object_to_minio(MINIO_BUCKET, PV_FEATURE_NAMES_KEY,   feature_columns)

        mae_buf = io.BytesIO()
        joblib.dump(mae, mae_buf)
        mae_buf.seek(0)
        await put_object_to_minio(MINIO_BUCKET, PV_MAE_KEY, mae_buf.read())

        return {
            "message": "PV model trained.",
            "mse":  round(mse,  4),
            "mae":  round(mae,  4),
            "mape": round(mape, 2),
            "r2":   round(r2,   4)
        }

    except HTTPException:
        raise
    except Exception as e:
        return {"error": str(e)}

# ─── FORECAST ────────────────────────────────────────────────────
@app.get("/pv/forecast", tags=["PV Production Forecasting"])
async def forecast_pv(
    dedie: bool = Query(False, description="Use the DEDIE PV model."),
    house_id: Optional[str] = Query(None, description="Single DEDIE site, kept for existing callers."),
    house_ids: Optional[str] = Query(None, description="Comma-separated DEDIE site IDs or all; omit for trained sites."),
    start: Optional[str] = Query(None, description="First interval, ISO date/time in Athens unless offset supplied."),
    intervals: Optional[int] = Query(None, ge=1, le=100, description="Number of 15-minute intervals; omit for the rest of the day."),
):
    """Forecast production for a window. With no window, forecast tomorrow in Athens."""
    try:
        if dedie:
            return await _dedie_pv_result(house_id, house_ids, start, intervals)
        if house_ids or start is not None or intervals is not None:
            _dedie_v13_fail("Custom windows and multiple sites require dedie=true.")
        horizon = 96

        model             = await get_object_from_minio(MINIO_BUCKET, PV_MODEL_KEY)
        pv_target_scaler  = await get_object_from_minio(MINIO_BUCKET, PV_SCALER_TARGET_KEY)
        pv_feature_scaler = await get_object_from_minio(MINIO_BUCKET, PV_SCALER_FEATURES_KEY)
        feature_columns   = await get_object_from_minio(MINIO_BUCKET, PV_FEATURE_NAMES_KEY)
        mae               = await get_object_from_minio(MINIO_BUCKET, PV_MAE_KEY)

        df = load_pv_csv()
        df = create_pv_features(df)

        feature_cols_only = [c for c in feature_columns if c != "production_kwh"]
        df[["production_kwh"]] = pv_target_scaler.transform(df[["production_kwh"]])
        df[feature_cols_only]  = pv_feature_scaler.transform(df[feature_cols_only])

        energy_idx    = feature_columns.index("production_kwh")
        current_input = df[feature_columns].iloc[-PV_LOOK_BACK:].values.copy()

        predictions = []
        for _ in range(horizon):
            pred = model.predict(current_input.reshape(1, PV_LOOK_BACK, -1))[0, 0]
            predictions.append(pred)
            current_input = np.roll(current_input, -1, axis=0)
            current_input[-1, energy_idx] = pred

        predictions_inv = pv_target_scaler.inverse_transform(
            np.array(predictions).reshape(-1, 1)
        ).flatten()

        return {
            "forecast": [
                {
                    "step": i + 1,
                    "forecasted_production_kwh": round(float(p), 4),
                    "lower_bound": round(float(p - mae), 4),
                    "upper_bound": round(float(p + mae), 4)
                }
                for i, p in enumerate(predictions_inv)
            ]
        }

    except HTTPException:
        raise
    except Exception as e:
        return {"error": str(e)}

# ─── PLOT ─────────────────────────────────────────────────────────
@app.get("/pv/plot", tags=["PV Production Forecasting"])
async def plot_pv(
    dedie: bool = Query(False, description="Use the DEDIE PV model."),
    house_id: Optional[str] = Query(None, description="Single DEDIE site, kept for existing callers."),
    house_ids: Optional[str] = Query(None, description="Comma-separated DEDIE site IDs or all; omit for trained sites."),
    start: Optional[str] = Query(None, description="First interval, ISO date/time in Athens unless offset supplied."),
    intervals: Optional[int] = Query(None, ge=1, le=100, description="Number of 15-minute intervals; omit for the rest of the day."),
):
    """Save an interactive forecast/actual plot for the same window and sites."""
    try:
        if dedie:
            return await _dedie_pv_result(house_id, house_ids, start, intervals, plot=True)
        if house_ids or start is not None or intervals is not None:
            _dedie_v13_fail("Custom windows and multiple sites require dedie=true.")

        model             = await get_object_from_minio(MINIO_BUCKET, PV_MODEL_KEY)
        pv_target_scaler  = await get_object_from_minio(MINIO_BUCKET, PV_SCALER_TARGET_KEY)
        pv_feature_scaler = await get_object_from_minio(MINIO_BUCKET, PV_SCALER_FEATURES_KEY)
        feature_columns   = await get_object_from_minio(MINIO_BUCKET, PV_FEATURE_NAMES_KEY)

        df = load_pv_csv()
        df = create_pv_features(df)

        feature_cols_only = [c for c in feature_columns if c != "production_kwh"]
        df[["production_kwh"]] = pv_target_scaler.transform(df[["production_kwh"]])
        df[feature_cols_only]  = pv_feature_scaler.transform(df[feature_cols_only])

        X, y = create_pv_sequences(df, PV_LOOK_BACK)
        X = X.reshape(X.shape[0], X.shape[1], -1)

        split_idx      = int(len(X) * 0.9)
        X_val, y_val   = X[split_idx:], y[split_idx:]

        y_pred_val     = model.predict(X_val)
        y_pred_inv     = pv_target_scaler.inverse_transform(y_pred_val).flatten()
        y_val_inv      = pv_target_scaler.inverse_transform(y_val).flatten()

        fig = go.Figure()
        fig.add_trace(go.Scatter(y=y_val_inv,  name="Actual"))
        fig.add_trace(go.Scatter(y=y_pred_inv, name="Predicted"))
        fig.update_layout(
            title="Predicted vs Actual - PV Production (StoreNet H1)",
            xaxis_title="Time Index",
            yaxis_title="Production (kWh)"
        )

        output_path = os.path.join(os.path.dirname(__file__), "pv_predictions.html")
        fig.write_html(output_path)

        return {"saved": output_path}

    except HTTPException:
        raise
    except Exception as e:
        return {"error": str(e)}



# ═══════════════════════════════════════════════════════════════════
# MODEL MANAGEMENT ENDPOINTS
# ═══════════════════════════════════════════════════════════════════

@app.post("/models/upload", tags=["Model Management"])
async def upload_model(
    model_type: str = Query(..., description="Model type: next_24h, short_term, recursive_24h, recursive_short, recursive_weather, pv_forecast, house_short_term"),
    version: str = Query(None, description="Version timestamp (auto-generated if not provided)"),
    model_file: UploadFile = File(..., description="Model file (.h5 or .keras)"),
    scaler_target: UploadFile = File(..., description="Target scaler (.pkl)"),
    scaler_features: UploadFile = File(..., description="Feature scaler (.pkl)"),
    feature_columns: UploadFile = File(..., description="Feature columns (.pkl)"),
    mae_file: UploadFile = File(None, description="MAE file (.pkl) - optional"),
    metadata_json: str = Query(None, description="Optional metadata as JSON string")
):
    """
    **Upload Pre-trained Model to MinIO**
    
    Upload a model trained offline with all required artifacts:
    - Model file (.h5 or .keras)
    - Target scaler (.pkl)
    - Feature scaler (.pkl)
    - Feature columns (.pkl)
    - MAE file (.pkl) - optional
    - Metadata (JSON string) - optional
    
    **Supported Model Types:**
    - `next_24h`: 24-hour aggregated energy forecast
    - `short_term`: 15-minute aggregated short-term forecast
    - `recursive_24h`: Recursive aggregated 24-hour forecast
    - `recursive_short`: Recursive aggregated short-term forecast
    - `recursive_weather`: Recursive with weather features
    - `pv_forecast`: PV production forecast
    - `house_short_term`: Individual house short-term forecast (device-agnostic)
    
    **Returns:**
    - Model version and upload confirmation
    
    **Example for house model:**
    ```bash
    curl -X POST "http://localhost:8000/models/upload?model_type=house_short_term" \\
      -F "model_file=@house_model.h5" \\
      -F "scaler_target=@scaler_target.pkl" \\
      -F "scaler_features=@scaler_features.pkl" \\
      -F "feature_columns=@features.pkl" \\
      -F "mae_file=@mae.pkl" \\
      -F 'metadata_json={"trained_on_device": "hedge-iot-01", "mse": 0.0023}'
    ```
    
    **Note:** house_short_term models can be applied to ANY household device, not just the training device.
    """
    try:
        # Validate model type
        if model_type not in MODEL_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid model_type. Must be one of: {list(MODEL_TYPES.keys())}"
            )
        
        # Generate version if not provided
        if not version:
            version = get_version_timestamp()
        
        # Read uploaded files
        model_bytes = await model_file.read()
        scaler_target_data = await scaler_target.read()
        scaler_features_data = await scaler_features.read()
        feature_columns_data = await feature_columns.read()
        
        # Load pickle files
        scaler_target_obj = joblib.load(io.BytesIO(scaler_target_data))
        scaler_features_obj = joblib.load(io.BytesIO(scaler_features_data))
        feature_columns_obj = joblib.load(io.BytesIO(feature_columns_data))
        
        # Prepare model data
        model_data = {
            "model": model_bytes,
            "scaler_target": scaler_target_obj,
            "scaler_features": scaler_features_obj,
            "feature_columns": feature_columns_obj
        }
        
        # Add MAE if provided
        if mae_file:
            mae_bytes = await mae_file.read()
            mae_obj = joblib.load(io.BytesIO(mae_bytes))
            model_data["mae"] = mae_obj
        
        # Parse metadata
        metadata = {
            "version": version,
            "model_type": model_type,
            "uploaded_at": datetime.now().isoformat(),
            "uploaded_by": "manual_upload"
        }
        
        if metadata_json:
            try:
                extra_metadata = json.loads(metadata_json)
                metadata.update(extra_metadata)
            except json.JSONDecodeError:
                raise HTTPException(status_code=400, detail="Invalid JSON in metadata_json")
        
        # Save versioned model
        await save_model_version(model_type, version, model_data, metadata)
        await set_active_model_version(model_type, version)
        
        return {
            "message": f"Model uploaded successfully and set as active",
            "model_type": model_type,
            "version": version,
            "artifacts": list(model_data.keys()),
            "metadata": metadata
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"Error uploading model: {e}")
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")


@app.get("/models/list", tags=["Model Management"])
async def list_all_models():
    """
    **List All Model Versions**
    
    Returns all available model versions across all model types stored in MinIO.
    Shows version history, creation dates, and available artifacts.
    
    **Returns:**
    Dictionary with model types as keys and version lists as values.
    
    **Example Response:**
    ```json
    {
      "recursive_short": [
        {
          "version": "20260619_143022",
          "created": "2026-06-19T14:30:22Z",
          "artifacts": ["model", "scaler_target", "scaler_features", "feature_columns", "mae", "metadata"]
        }
      ]
    }
    ```
    """
    try:
        all_models = {}
        for model_key, model_name in MODEL_TYPES.items():
            versions = await list_model_versions(model_key)
            if versions:
                all_models[model_key] = versions
        
        # Get active versions
        active_versions = {}
        for model_type in MODEL_TYPES.keys():
            active = await get_active_model_version(model_type)
            if active:
                active_versions[model_type] = active
        
        return {
            "models": all_models,
            "active_versions": active_versions,
            "total_model_types": len(all_models)
        }
        
    except Exception as e:
        logging.error(f"Error listing models: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to list models: {str(e)}")


@app.get("/models/{model_type}/versions", tags=["Model Management"])
async def list_model_type_versions(model_type: str):
    """
    **List Versions for Specific Model Type**
    
    Returns all versions for a specific model type with detailed information.
    
    **Path Parameters:**
    - `model_type`: One of next_24h, short_term, recursive_24h, recursive_short, recursive_weather, pv_forecast
    
    **Example:**
    ```
    GET /models/recursive_short/versions
    ```
    """
    try:
        if model_type not in MODEL_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid model_type. Must be one of: {list(MODEL_TYPES.keys())}"
            )
        
        versions = await list_model_versions(model_type)
        active_version = await get_active_model_version(model_type)
        
        return {
            "model_type": model_type,
            "active_version": active_version,
            "versions": versions,
            "total_versions": len(versions)
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"Error listing versions for {model_type}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/models/{model_type}/versions/{version}/metadata", tags=["Model Management"])
async def get_model_metadata(model_type: str, version: str):
    """
    **Get Model Metadata**
    
    Retrieve training metadata for a specific model version including:
    - Training metrics (MSE, MAE, R², MAPE)
    - Training date
    - Sample counts
    - Model configuration
    
    **Example:**
    ```
    GET /models/recursive_short/versions/20260619_143022/metadata
    ```
    """
    try:
        if model_type not in MODEL_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid model_type. Must be one of: {list(MODEL_TYPES.keys())}"
            )
        
        metadata_path = f"models/{model_type}/versions/{version}_metadata.json"
        
        try:
            metadata_bytes = await get_object_from_minio(MINIO_BUCKET, metadata_path)
            if isinstance(metadata_bytes, bytes):
                metadata = json.loads(metadata_bytes.decode('utf-8'))
            else:
                metadata = json.loads(str(metadata_bytes))
            
            return {
                "model_type": model_type,
                "version": version,
                "metadata": metadata
            }
        except:
            return {
                "model_type": model_type,
                "version": version,
                "metadata": None,
                "message": "No metadata found for this version"
            }
        
    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"Error getting metadata: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/models/{model_type}/set-active/{version}", tags=["Model Management"])
async def set_active_version(model_type: str, version: str):
    """
    **Set Active Model Version**
    
    Change which model version is used for forecasting endpoints.
    This allows you to switch between different trained models without redeploying.
    
    **Path Parameters:**
    - `model_type`: Model type key
    - `version`: Version timestamp (e.g., 20260619_143022)
    
    **Example:**
    ```
    POST /models/recursive_short/set-active/20260619_143022
    ```
    """
    try:
        if model_type not in MODEL_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid model_type. Must be one of: {list(MODEL_TYPES.keys())}"
            )
        
        # Verify version exists
        versions = await list_model_versions(model_type)
        version_exists = any(v["version"] == version for v in versions)
        
        if not version_exists:
            raise HTTPException(
                status_code=404,
                detail=f"Version {version} not found for model type {model_type}"
            )
        
        await set_active_model_version(model_type, version)
        
        return {
            "message": f"Active version updated successfully",
            "model_type": model_type,
            "active_version": version
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"Error setting active version: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/models/{model_type}/versions/{version}", tags=["Model Management"])
async def delete_model_version(model_type: str, version: str):
    """
    **Delete Model Version**
    
    Remove a specific model version and all its artifacts from MinIO.
    Cannot delete the currently active version.
    
    **Path Parameters:**
    - `model_type`: Model type key
    - `version`: Version timestamp to delete
    
    **Example:**
    ```
    DELETE /models/recursive_short/versions/20260619_143022
    ```
    """
    try:
        if model_type not in MODEL_TYPES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid model_type. Must be one of: {list(MODEL_TYPES.keys())}"
            )
        
        # Check if this is the active version
        active_version = await get_active_model_version(model_type)
        if active_version == version:
            raise HTTPException(
                status_code=400,
                detail="Cannot delete the active version. Set a different version as active first."
            )
        
        # Delete all artifacts for this version
        prefix = f"models/{model_type}/versions/{version}"
        objects = minio_client.list_objects(MINIO_BUCKET, prefix=prefix, recursive=True)
        
        deleted_count = 0
        for obj in objects:
            minio_client.remove_object(MINIO_BUCKET, obj.object_name)
            deleted_count += 1
            logging.info(f"Deleted {obj.object_name}")
        
        if deleted_count == 0:
            raise HTTPException(
                status_code=404,
                detail=f"Version {version} not found for model type {model_type}"
            )
        
        return {
            "message": f"Version deleted successfully",
            "model_type": model_type,
            "version": version,
            "artifacts_deleted": deleted_count
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logging.error(f"Error deleting version: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# OPTIMIZATION SERVICE ENDPOINTS
# =============================================================================

@app.get("/optimization/health", tags=["Flexibility Optimization"])
async def optimization_health():
    """Health check for optimization service"""
    return {"status": "ok", "timestamp": utc_now()}

@app.get("/optimization/info", tags=["Flexibility Optimization"])
async def optimization_info():
    """Get optimization service information"""
    return {
        "service": "Aggregator Flexibility Optimization Service",
        "version": "5.0.0",
        "lifecycle": [
            "1. POST /optimization/retrain to train a model from historical data",
            "2. POST /optimization/models/{model_id}/activate to set active model",
            "3. POST /optimization/run?date=YYYY-MM-DD to generate bids/dispatch/offers",
            "4. GET /optimization/runs/{run_id}/* to retrieve results",
        ],
        "active_model_id": ACTIVE_MODEL_ID,
        "models_available": len(MODEL_STORE),
        "runs_in_memory": len(RUN_STORE),
    }

@app.post("/optimization/retrain", tags=["Flexibility Optimization"])
async def retrain_optimization_model(req: RetrainRequest):
    """
    Train optimization model from historical data
    
    This endpoint fetches historical device data, MCP prices, and weather data
    from the database and trains the complete optimization model using Thompson Sampling.
    """
    global ACTIVE_MODEL_ID
    
    try:
        # Connect to database
        conn = await asyncpg.connect(**DB_SETTINGS)
        
        try:
            # Get device list
            if req.device_ids and req.device_ids != ["all"]:
                devices = req.device_ids
            else:
                devices = await fetch_available_devices(conn, req.training_start, req.training_end)
            
            if not devices:
                raise HTTPException(status_code=400, detail="No devices found for training period")
            
            logging.info(f"Training optimization model with {len(devices)} devices")
            
            # Fetch energy data
            energy_long = await fetch_quarterly_energy_for_opt(
                conn, devices, req.training_start, req.training_end
            )
            
            logging.info(f"Energy long format: {len(energy_long)} rows, sample values: min={energy_long['value'].min():.4f}, max={energy_long['value'].max():.4f}, mean={energy_long['value'].mean():.4f}")
            
            # Pivot to wide format
            df = pivot_devices_for_opt(energy_long, freq="15min")
            df = df.reset_index()
            logging.info(f"After pivot - columns: {df.columns.tolist()}, shape: {df.shape}")
            
            # Log sample of actual device data
            device_cols = [c for c in df.columns if c != "datetime"]
            if device_cols:
                sample_col = device_cols[0]
                sample_values = df[sample_col].dropna()
                if len(sample_values) > 0:
                    logging.info(f"Sample device {sample_col}: min={sample_values.min():.4f}, max={sample_values.max():.4f}, mean={sample_values.mean():.4f}, non-zero={(sample_values > 0).sum()}/{len(sample_values)}")
            
            # Fetch temperature
            temp_df = await fetch_temp_c_open_meteo_for_opt(req.training_start, req.training_end)
            temp_df = temp_df.reset_index()
            logging.info(f"After temp fetch - columns: {temp_df.columns.tolist()}, shape: {temp_df.shape}")
            
            # Fetch MCP prices
            mcp_df = await fetch_mcp_price_http_for_opt(req.training_start, req.training_end)
            logging.info(f"Before reset - mcp_df index name: {mcp_df.index.name}, columns: {mcp_df.columns.tolist()}")
            mcp_df = mcp_df.reset_index()
            logging.info(f"After reset - mcp_df columns: {mcp_df.columns.tolist()}, shape: {mcp_df.shape}")
            
            # Merge all data
            df = df.merge(temp_df, on="datetime", how="left")
            df = df.merge(mcp_df, on="datetime", how="left")
            
            # Impute missing values
            df = impute_missing_for_opt(df, freq="15min", seed=req.seed)
            
            logging.info(f"Training data prepared: {len(df)} rows")
            
            # Train the complete model artifact
            artifact = train_model_artifact(
                df_train=df,
                training_start=req.training_start,
                training_end=req.training_end,
                seed=req.seed,
            )
            
            model_id = artifact["model_id"]
            
            # Save model artifact to MinIO
            try:
                model_path = f"models/optimization/{model_id}"
                
                # Check bandits before saving
                total_norm_before = sum(sum(np.linalg.norm(b.b[k]) for k in range(b.K)) for b in artifact["cust_bandits"])
                print(f"===== BEFORE SAVE: total_bandit_norm={total_norm_before:.4f}")
                
                # Serialize the complete artifact using pickle
                artifact_bytes = pickle.dumps(artifact)
                artifact_buffer = io.BytesIO(artifact_bytes)
                artifact_buffer.seek(0)
                
                minio_client.put_object(
                    MINIO_BUCKET,
                    f"{model_path}_artifact.pkl",
                    artifact_buffer,
                    length=len(artifact_bytes),
                    content_type="application/octet-stream"
                )
                
                print(f"===== SAVED TO MINIO: {model_path}, {len(artifact_bytes)} bytes")
                
                # Save metadata as JSON for easy inspection
                metadata = {
                    "model_id": model_id,
                    "created_at": artifact["created_at"],
                    "training_start": req.training_start,
                    "training_end": req.training_end,
                    "device_ids": devices,
                    "n_customers": artifact["n_customers"],
                    "customer_cols": artifact["customer_cols"],
                    "seed": req.seed,
                    "notes": req.notes,
                }
                metadata_json = json.dumps(metadata, indent=2)
                metadata_buffer = io.BytesIO(metadata_json.encode('utf-8'))
                metadata_buffer.seek(0)
                
                minio_client.put_object(
                    MINIO_BUCKET,
                    f"{model_path}_metadata.json",
                    metadata_buffer,
                    length=len(metadata_json),
                    content_type="application/json"
                )
                
                logging.info(f"Model {model_id} saved to MinIO at {model_path}")
                
            except Exception as e:
                logging.error(f"Failed to save model {model_id} to MinIO: {e}")
                # Continue anyway - model is still in memory
            
            MODEL_STORE[model_id] = {
                "model_id": model_id,
                "status": "trained",
                "created_at": artifact["created_at"],
                "training_start": req.training_start,
                "training_end": req.training_end,
                "device_ids": devices,
                "notes": req.notes,
                "artifact": artifact,
            }
            
            if ACTIVE_MODEL_ID is None:
                MODEL_STORE[model_id]["status"] = "active"
                ACTIVE_MODEL_ID = model_id
            
            logging.info(f"Model {model_id} trained successfully")
            
            return {
                "model_id": model_id,
                "status": MODEL_STORE[model_id]["status"],
                "active_model_id": ACTIVE_MODEL_ID,
                "training_rows": len(df),
                "customers": artifact["customer_cols"],
                "train_days": len(artifact["past_actual_prices"]),
                "training_start": req.training_start,
                "training_end": req.training_end,
                "saved_to_minio": True,
                "minio_path": f"models/optimization/{model_id}",
            }
            
        finally:
            await conn.close()
            
    except ValueError as e:
        logging.error(f"Validation error: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        import traceback
        logging.error(f"Error training optimization model: {e}")
        logging.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/optimization/models", tags=["Flexibility Optimization"])
async def list_optimization_models():
    """List all trained optimization models"""
    models = []
    for model_id, rec in MODEL_STORE.items():
        models.append({
            "model_id": model_id,
            "status": rec["status"],
            "created_at": rec["created_at"],
            "training_start": rec.get("training_start"),
            "training_end": rec.get("training_end"),
            "customers": rec.get("customer_cols", []),
            "notes": rec.get("notes"),
        })
    return {"active_model_id": ACTIVE_MODEL_ID, "models": models}

async def load_model_from_minio(model_id: str) -> Dict[str, Any]:
    """Load optimization model artifact from MinIO"""
    try:
        model_path = f"models/optimization/{model_id}"
        
        # Load the pickled artifact
        artifact_obj = minio_client.get_object(MINIO_BUCKET, f"{model_path}_artifact.pkl")
        artifact_bytes = artifact_obj.read()
        artifact = pickle.loads(artifact_bytes)
        
        # Check if artifact has trained bandits
        if "cust_bandits" in artifact and len(artifact["cust_bandits"]) > 0:
            first_bandit = artifact["cust_bandits"][0]
            # Sum across all actions
            total_norm = sum(sum(np.linalg.norm(b.b[k]) for k in range(b.K)) for b in artifact["cust_bandits"])
            first_bandit_total = sum(np.linalg.norm(first_bandit.b[k]) for k in range(first_bandit.K))
            print(f"===== LOADED FROM MINIO: {model_id}, first bandit total norm={first_bandit_total:.6f}, all bandits total_norm={total_norm:.4f}")
            logging.info(f"Loaded model {model_id} from MinIO: first bandit total norm = {first_bandit_total:.6f}")
            if total_norm < 0.1:
                logging.warning(f"Model {model_id} appears to have untrained bandits (total norm = {total_norm:.4f})")
        
        # Load metadata
        try:
            metadata_obj = minio_client.get_object(MINIO_BUCKET, f"{model_path}_metadata.json")
            metadata_bytes = metadata_obj.read()
            metadata = json.loads(metadata_bytes.decode('utf-8'))
        except:
            metadata = {}
        
        return {
            "model_id": model_id,
            "status": "loaded",
            "created_at": artifact.get("created_at", "unknown"),
            "training_start": metadata.get("training_start"),
            "training_end": metadata.get("training_end"),
            "device_ids": metadata.get("device_ids", []),
            "customer_cols": artifact.get("customer_cols", []),
            "notes": metadata.get("notes"),
            "artifact": artifact,
        }
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Model not found in MinIO: {model_id}, error: {str(e)}")

@app.get("/optimization/models/minio", tags=["Flexibility Optimization"])
async def list_optimization_models_from_minio():
    """List all optimization models stored in MinIO"""
    try:
        prefix = "models/optimization/"
        objects = minio_client.list_objects(MINIO_BUCKET, prefix=prefix, recursive=True)
        
        # Extract unique model IDs from metadata files
        model_ids = set()
        for obj in objects:
            if obj.object_name.endswith("_metadata.json"):
                model_id = obj.object_name.replace(prefix, "").replace("_metadata.json", "")
                model_ids.add(model_id)
        
        models = []
        for model_id in sorted(model_ids):
            try:
                metadata_obj = minio_client.get_object(MINIO_BUCKET, f"{prefix}{model_id}_metadata.json")
                metadata_bytes = metadata_obj.read()
                metadata = json.loads(metadata_bytes.decode('utf-8'))
                models.append({
                    "model_id": model_id,
                    "created_at": metadata.get("created_at"),
                    "training_start": metadata.get("training_start"),
                    "training_end": metadata.get("training_end"),
                    "n_customers": metadata.get("n_customers"),
                    "customer_cols": metadata.get("customer_cols", []),
                    "notes": metadata.get("notes"),
                    "in_memory": model_id in MODEL_STORE,
                })
            except Exception as e:
                logging.error(f"Failed to load metadata for {model_id}: {e}")
                continue
        
        return {"models": models, "count": len(models)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to list models from MinIO: {str(e)}")

@app.post("/optimization/models/{model_id}/activate", tags=["Flexibility Optimization"])
async def activate_optimization_model(model_id: str):
    """Activate a specific optimization model (loads from MinIO if not in memory)"""
    global ACTIVE_MODEL_ID
    
    # If model is not in memory, try to load it from MinIO
    if model_id not in MODEL_STORE:
        logging.info(f"Model {model_id} not in memory, loading from MinIO...")
        model_record = await load_model_from_minio(model_id)
        MODEL_STORE[model_id] = model_record
        logging.info(f"Model {model_id} loaded from MinIO")
    
    # Deactivate all other models
    for rec in MODEL_STORE.values():
        rec["status"] = "trained"
    
    MODEL_STORE[model_id]["status"] = "active"
    ACTIVE_MODEL_ID = model_id
    
    return {
        "active_model_id": ACTIVE_MODEL_ID,
        "status": "active",
        "customers": MODEL_STORE[model_id].get("customer_cols", []),
        "training_start": MODEL_STORE[model_id].get("training_start"),
        "training_end": MODEL_STORE[model_id].get("training_end"),
    }

@app.post("/optimization/run", tags=["Flexibility Optimization"])
async def create_optimization_run(
    date: str = Query(..., description="Target operational date in YYYY-MM-DD format"),
    model_id: Optional[str] = Query(None, description="Optional model_id. Uses active model if omitted"),
    seed: int = Query(13, description="Random seed for operational sampling"),
):
    """
    Generate operational optimization run for a target date
    
    This endpoint:
    1. Fetches device forecasts from /forecast/household-global/{device_id}/24h-recursive-weather for each device
    2. Fetches MCP price forecasts
    3. Fetches weather forecasts
    4. Runs complete optimization with Thompson Sampling to generate bids and dispatch plans
    """
    try:
        # Get model
        if model_id and model_id in MODEL_STORE:
            model_rec = MODEL_STORE[model_id]
        elif ACTIVE_MODEL_ID and ACTIVE_MODEL_ID in MODEL_STORE:
            model_rec = MODEL_STORE[ACTIVE_MODEL_ID]
        else:
            raise HTTPException(status_code=409, detail="No active model. Train a model first.")
        
        artifact = model_rec.get("artifact")
        if not artifact:
            raise HTTPException(status_code=400, detail="Model artifact not available")
        
        device_ids = artifact.get("customer_cols", [])
        if not device_ids:
            raise HTTPException(status_code=400, detail="Model has no devices configured")
        
        logging.info(f"Running optimization for {len(device_ids)} devices on {date}")
        
        # Fetch forecasts for each device using the global household (embedding-based) model
        async with httpx.AsyncClient(timeout=60) as client:
            forecast_data = {}
            
            for device_id in device_ids:
                try:
                    # Call the forecast endpoint
                    response = await client.get(
                        f"http://localhost:8000/forecast/household-global/{device_id}/24h-recursive-weather",
                        params={"date": date}
                    )
                    
                    if response.status_code == 200:
                        forecast_result = response.json()
                        
                        # Extract hourly predictions from the forecast structure
                        forecast_list = forecast_result.get("forecast", [])
                        if forecast_list:
                            # Extract forecasted_energy_usage values from the forecast list
                            hourly_predictions = [item["forecasted_energy_usage"] for item in forecast_list]
                        else:
                            hourly_predictions = []
                        
                        if len(hourly_predictions) == 24:
                            # Resample hourly (24) to 15-min (96) using interpolation
                            hourly_index = pd.date_range(start=f"{date} 00:00", periods=24, freq="H")
                            hourly_df = pd.Series(hourly_predictions, index=hourly_index)
                            
                            # Resample to 15-min
                            quarterly_df = hourly_df.resample("15min").interpolate(method="linear")
                            quarterly_values = quarterly_df.values
                            
                            # Pad to exactly 96 if needed (resample of 24 hours gives 93 points)
                            if len(quarterly_values) < 96:
                                # Pad with the last value
                                pad_length = 96 - len(quarterly_values)
                                quarterly_values = np.concatenate([quarterly_values, [quarterly_values[-1]] * pad_length])
                            
                            forecast_data[device_id] = quarterly_values[:96]
                        else:
                            logging.warning(f"Expected 24 hourly predictions for {device_id}, got {len(hourly_predictions)}")
                            forecast_data[device_id] = np.zeros(96)
                    else:
                        logging.warning(f"Forecast failed for device {device_id}: {response.status_code}")
                        forecast_data[device_id] = np.zeros(96)
                        
                except Exception as e:
                    logging.error(f"Error fetching forecast for device {device_id}: {e}")
                    forecast_data[device_id] = np.zeros(96)
            
            # Fetch MCP forecast from internal endpoint (uses ENEX with 2026 data)
            try:
                mcp_response = await client.get(f"http://localhost:8000/mcp/{date}")
                if mcp_response.status_code == 200:
                    mcp_data = mcp_response.json()
                    mcp_prices = [entry.get("mcp", 0.0) / 1000.0 for entry in mcp_data.get("mcp_data", [])]
                    if len(mcp_prices) < 96:
                        mcp_prices = mcp_prices + [mcp_prices[-1]] * (96 - len(mcp_prices))
                    mcp_prices = mcp_prices[:96]
                    print(f"===== MCP LOADED FOR {date}: {len(mcp_prices)} prices, sample: {mcp_prices[:5]}")
                else:
                    mcp_prices = [0.12] * 96
                    print(f"===== MCP FALLBACK FOR {date}: using flat 0.12")
            except Exception as e:
                mcp_prices = [0.12] * 96
                print(f"===== MCP ERROR FOR {date}: {e}, using flat 0.12")
            
            # Fetch temperature forecast: from the shared cache, NOT a new request to Open-Meteo
            try:
                wf = await fetch_forecast_weather_data_hourly()
                target_day = pd.to_datetime(date).date()
                # Keep only the hours of the day we are interested in
                day_rows = wf[wf["timestamp"].dt.date == target_day].sort_values("timestamp")

                if len(day_rows) >= 24:
                    # Convert 24 hourly temperature values to 96 quarter-hourly values using linear interpolation
                    hourly_index = pd.date_range(start=f"{date} 00:00", periods=24, freq="h")
                    temp_hourly = pd.Series(day_rows["temperature"].values[:24], index=hourly_index)
                    quarter_index = pd.date_range(start=f"{date} 00:00", periods=96, freq="15min")
                    temperatures = (
                        temp_hourly.reindex(quarter_index)   
                        .interpolate(method="linear")        
                        .ffill()                             
                        .values
                    )
                else:
                    logging.warning(f"No temperature forecast found for {date}, using fallback 20°C")
                    temperatures = [20.0] * 96
            except Exception as e:
                logging.warning(f"Temperature forecast error for {date}: {e}, using fallback 20°C")
                temperatures = [20.0] * 96
        
        # Create operational dataframe
        datetime_index = pd.date_range(start=f"{date} 00:00", periods=96, freq="15min")
        op_data = {"datetime": datetime_index}
        
        for device_id in device_ids:
            forecast_values = forecast_data.get(device_id, np.zeros(96))
            op_data[device_id] = forecast_values
        
        op_data["temp_c"] = temperatures
        op_data["mcp_price"] = mcp_prices
        
        df_oper = pd.DataFrame(op_data)
        
        # Run the complete operational optimization
        print(f"===== CALLING run_operational_optimization for date={date}, {len(device_ids)} devices")
        result = run_operational_optimization(
            df_oper=df_oper,
            model=artifact,
            target_date_str=date,
            seed=seed,
        )
        print(f"===== OPTIMIZATION COMPLETE: {result.get('plan_df_summary', {})}")
        
        # Create run record
        run_id = str(uuid.uuid4())
        RUN_STORE[run_id] = {
            "run_id": run_id,
            "status": "completed",
            "created_at": utc_now(),
            "date": date,
            "model_id": model_rec["model_id"],
            "source_mode": "forecast_api",
            "df_oper": df_oper,
            "device_ids": device_ids,
            "result": result,
        }
        
        plan_df = result["plan_df"]
        bidded = plan_df[(plan_df["bids_steps"].astype(str).str.len() > 0) & (plan_df["bid_Q_total"] > 0)]
        
        logging.info(f"Optimization run {run_id} completed: {len(bidded)} bidded slots")
        
        return {
            "run_id": run_id,
            "status": "completed",
            "date": date,
            "model_id": model_rec["model_id"],
            "source_mode": "forecast_api",
            "summary": {
                "total_slots": int(len(plan_df)),
                "bidded_slots": int(len(bidded)),
                "total_bid_q": float(bidded["bid_Q_total"].sum()) if len(bidded) else 0.0,
                "avg_incentive": float(bidded["incentive_avg_pred"].mean()) if len(bidded) else 0.0,
                "devices": len(device_ids),
            },
        }
        
    except HTTPException:
        raise
    except ValueError as e:
        logging.error(f"Validation error: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logging.error(f"Error creating optimization run: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/optimization/runs/{run_id}", tags=["Flexibility Optimization"])
async def get_optimization_run(run_id: str):
    """Get optimization run metadata"""
    if run_id not in RUN_STORE:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    
    run = RUN_STORE[run_id]
    return {
        "run_id": run_id,
        "status": run["status"],
        "created_at": run["created_at"],
        "date": run["date"],
        "model_id": run["model_id"],
        "source_mode": run["source_mode"],
        "devices": run.get("device_ids", []),
    }

@app.get("/optimization/runs/{run_id}/forecast-data", tags=["Flexibility Optimization"])
async def get_run_forecast_data(run_id: str):
    """Get the forecast data used for this optimization run"""
    if run_id not in RUN_STORE:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    
    run = RUN_STORE[run_id]
    df_oper = run.get("df_oper")
    
    if df_oper is None:
        raise HTTPException(status_code=404, detail="Forecast data not available for this run")
    
    # Convert to JSON-serializable format
    df_json = df_oper.copy()
    df_json["datetime"] = df_json["datetime"].astype(str)
    
    return {
        "run_id": run_id,
        "date": run["date"],
        "data": df_json.to_dict(orient="records"),
    }

@app.get("/optimization/runs/{run_id}/day-plan", tags=["Flexibility Optimization"])
async def get_run_day_plan(run_id: str):
    """Get day-ahead bid plan with all bidded MTUs and bid curves"""
    if run_id not in RUN_STORE:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    
    run = RUN_STORE[run_id]
    result = run.get("result")
    
    if not result:
        raise HTTPException(status_code=404, detail="Optimization result not available for this run")
    
    plan_df = result["plan_df"].copy()
    bidded = plan_df[(plan_df["bids_steps"].astype(str).str.len() > 0) & (plan_df["bid_Q_total"] > 0)].copy()
    bidded["datetime"] = bidded["datetime"].astype(str)
    
    return {
        "run_id": run_id,
        "date": run["date"],
        "model_id": run["model_id"],
        "summary": {
            "total_slots": int(len(plan_df)),
            "bidded_slots": int(len(bidded)),
            "total_bid_q": float(bidded["bid_Q_total"].sum()) if len(bidded) else 0.0,
            "avg_incentive": float(bidded["incentive_avg_pred"].mean()) if len(bidded) else 0.0,
        },
        "bidded_slots": bidded[[
            "datetime", "slot", "t_low", "mcp_price", "temp_c", "bid_Q_total", "bids_steps",
            "incentive_avg_pred", "offers_sent", "pct_zero_incentive", "target_clear"
        ]].to_dict(orient="records"),
    }

@app.get("/optimization/runs/{run_id}/dispatch-plan", tags=["Flexibility Optimization"])
async def get_run_dispatch_plan(
    run_id: str,
    slot: int = Query(..., ge=0, le=95, description="Target MTU/slot, 0-95"),
):
    """Get customer dispatch plan for a specific bidded slot"""
    if run_id not in RUN_STORE:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    
    run = RUN_STORE[run_id]
    result = run.get("result")
    
    if not result:
        raise HTTPException(status_code=404, detail="Optimization result not available for this run")
    
    dispatch_df = result["dispatch_df"].copy()
    dispatch_df = dispatch_df[dispatch_df["t_peak"] == slot].copy()
    
    if len(dispatch_df) == 0:
        raise HTTPException(status_code=404, detail=f"No dispatch plan found for run={run_id}, slot={slot}")
    
    dispatch_df = dispatch_df.sort_values(["incentive", "pred_shift_kwh"], ascending=[False, False]).reset_index(drop=True)
    
    return {
        "run_id": run_id,
        "date": run["date"],
        "slot": int(slot),
        "from_slot": int(dispatch_df["from_slot"].iloc[0]),
        "to_slot": int(dispatch_df["to_slot"].iloc[0]),
        "summary": {
            "customers_selected": int(len(dispatch_df)),
            "total_pred_shift_kwh": float(dispatch_df["pred_shift_kwh"].sum()),
            "avg_incentive": float(dispatch_df["incentive"].mean()),
        },
        "customers": dispatch_df[["customer", "incentive", "pred_shift_kwh", "from_slot", "to_slot"]].to_dict(orient="records"),
    }

@app.get("/optimization/runs/{run_id}/market-bids", tags=["Flexibility Optimization"])
async def get_market_bids(run_id: str):
    """Get market bid payload in market-friendly format: MTU, quantity and price steps"""
    if run_id not in RUN_STORE:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    
    run = RUN_STORE[run_id]
    result = run.get("result")
    
    if not result:
        raise HTTPException(status_code=404, detail="Optimization result not available for this run")
    
    plan_df = result["plan_df"].copy()
    bidded = plan_df[(plan_df["bids_steps"].astype(str).str.len() > 0) & (plan_df["bid_Q_total"] > 0)].copy()
    
    bids = []
    for _, r in bidded.iterrows():
        bids.append({
            "mtu": int(r["slot"]),
            "from_slot": int(r["t_low"]),
            "to_slot": int(r["slot"]),
            "total_quantity_kwh": float(r["bid_Q_total"]),
            "steps": parse_bid_steps(str(r["bids_steps"])),
        })
    
    return {
        "run_id": run_id,
        "date": run["date"],
        "bids": bids,
    }

@app.get("/optimization/runs/{run_id}/customer-offers", tags=["Flexibility Optimization"])
async def get_customer_offers(run_id: str):
    """Get customer-facing flexibility offers for the aggregator app/customer app integration"""
    if run_id not in RUN_STORE:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    
    run = RUN_STORE[run_id]
    result = run.get("result")
    
    if not result:
        raise HTTPException(status_code=404, detail="Optimization result not available for this run")
    
    dispatch_df = result["dispatch_df"].copy()
    offers_df = dispatch_df[dispatch_df["incentive"] > 1e-12].copy()
    offers_df = offers_df.sort_values(["t_peak", "incentive", "pred_shift_kwh"], ascending=[True, False, False])
    
    offers = []
    for _, r in offers_df.iterrows():
        offers.append({
            "customer_id": str(r["customer"]),
            "slot": int(r["t_peak"]),
            "from_slot": int(r["from_slot"]),
            "to_slot": int(r["to_slot"]),
            "incentive_eur_kwh": float(r["incentive"]),
            "expected_shift_kwh": float(r["pred_shift_kwh"]),
        })
    
    return {
        "run_id": run_id,
        "date": run["date"],
        "offers": offers,
    }

# Run FastAPI
if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)
