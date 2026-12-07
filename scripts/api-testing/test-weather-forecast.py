import requests
import json

url = "https://api.open-meteo.com/v1/forecast"

params = {
    "latitude": 35.6762,
    "longitude": 139.6503,
    "timezone": "Asia/Tokyo",
    "forecast_days": 14,
    "daily": [
        "temperature_2m_max",
        "temperature_2m_min",
        "apparent_temperature_max",
        "precipitation_probability_max",
        "precipitation_sum",
        "sunshine_duration",
        "weather_code"
    ]
}

response = requests.get(url, params=params, timeout=30)
response.raise_for_status()

data = response.json()

print(json.dumps(data, indent=2))