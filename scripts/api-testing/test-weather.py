import requests
import json

url = "https://archive-api.open-meteo.com/v1/archive"

params = {
    "latitude": 35.6762,
    "longitude": 139.6503,
    "start_date": "2025-05-10",
    "end_date": "2025-05-20",
    "timezone": "Asia/Tokyo",
    "models": "era5",
    "daily": [
        "temperature_2m_mean",
        "temperature_2m_max",
        "temperature_2m_min",
        "apparent_temperature_max",
        "precipitation_sum",
        "rain_sum",
        "snowfall_sum",
        "precipitation_hours",
        "sunshine_duration",
        "wind_speed_10m_max"
    ]
}

response = requests.get(url, params=params, timeout=30)
response.raise_for_status()

data = response.json()

print(json.dumps(data, indent=2))