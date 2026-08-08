WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


def format_weather(location, weather):
    code = weather.get("weather_code")

    condition = WEATHER_CODES.get(
        code,
        "Unknown"
    )

    return (
        f"Weather: {location['name']}, {location['country']}\n"
        f"Condition: {condition}\n"
        f"Temperature: {weather.get('temperature_2m')}°C\n"
        f"Feels like: {weather.get('apparent_temperature')}°C\n"
        f"Humidity: {weather.get('relative_humidity_2m')}%\n"
        f"Wind: {weather.get('wind_speed_10m')} km/h\n"
        f"Precipitation: {weather.get('precipitation')} mm"
    )