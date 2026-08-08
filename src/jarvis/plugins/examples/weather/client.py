import json
from urllib.parse import quote
from urllib.request import Request, urlopen


GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"


def get_json(url):
    request = Request(
        url,
        headers={
            "User-Agent": "JARVIS/0.4"
        },
    )

    with urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def find_location(location):
    url = (
        f"{GEOCODING_URL}"
        f"?name={quote(location)}"
        f"&count=1"
        f"&language=en"
        f"&format=json"
    )

    data = get_json(url)

    results = data.get("results", [])

    if not results:
        return None

    result = results[0]

    return {
        "name": result["name"],
        "country": result.get("country", ""),
        "latitude": result["latitude"],
        "longitude": result["longitude"],
    }


def get_weather(latitude, longitude):
    url = (
        f"{WEATHER_URL}"
        f"?latitude={latitude}"
        f"&longitude={longitude}"
        f"&current="
        f"temperature_2m,"
        f"relative_humidity_2m,"
        f"apparent_temperature,"
        f"is_day,"
        f"precipitation,"
        f"weather_code,"
        f"wind_speed_10m"
    )

    data = get_json(url)

    return data.get("current", {})
