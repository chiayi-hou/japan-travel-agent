import requests
import json

url = "https://geocoding-api.open-meteo.com/v1/search"

locations = [
    "Tokyo",
    "Ikebukuro",
    "Shibuya",
    "Chiba",
    "Kawaguchiko",
    "Hakone",
    "東京",
    "札幌"
]

for location in locations:

    params = {
        "name": location,
        "count": 5,
        "language": "en",
        "countryCode": "JP"
    }

    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()

    data = response.json()

    print(f"\n========== {location} ==========")
    print(json.dumps(data, indent=2, ensure_ascii=False))