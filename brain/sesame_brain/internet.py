"""Optional internet lookups: Wikipedia and the weather. Off unless --internet.

Only the search words the AI chose (e.g. "octopus" or "Paris") are sent:
- Wikipedia: simple.wikipedia.org (written for children and learners),
  falling back to en.wikipedia.org.
- Weather: Open-Meteo (open-meteo.com), free and without an account.
Nothing about the family, the conversation or this PC is sent.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "SesameBrain/1.0 (home robot; https://github.com/dorianborian/sesame-robot)"
MAX_RESULT_CHARS = 1200
SOURCES = ("none", "wikipedia", "weather")

# WMO weather codes used by Open-Meteo.
WEATHER_CODES = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "cloudy",
    45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain",
    66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light showers", 81: "showers", 82: "heavy showers",
    85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail",
}


class LookupFailed(Exception):
    """A lookup failed; the message is safe to show."""


def _get_json(url: str, timeout: float) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {}
        raise LookupFailed(f"the website answered {e.code}") from e
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise LookupFailed(f"no internet connection ({e})") from e


def _shorten(text: str, limit: int = MAX_RESULT_CHARS) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = cut.rfind(". ")
    return cut[: end + 1] if end > limit // 2 else cut + "..."


class Internet:
    def __init__(self, default_city: str | None = None, timeout: float = 8.0, get_json=None):
        self.default_city = default_city
        self.timeout = timeout
        self._get_json = get_json or _get_json

    def lookup(self, source: str, query: str) -> str:
        """Returns reference text for the AI, or raises LookupFailed."""
        query = " ".join(str(query or "").split())[:100]
        if source == "wikipedia":
            if not query:
                raise LookupFailed("nothing to look up")
            return self.wikipedia(query)
        if source == "weather":
            city = query or self.default_city
            if not city:
                raise LookupFailed("no town given (start with --city YourTown)")
            return self.weather(city)
        raise LookupFailed(f"unknown source {source!r}")

    # -- Wikipedia --------------------------------------------------------

    def wikipedia(self, query: str) -> str:
        for site in ("simple.wikipedia.org", "en.wikipedia.org"):
            title = self._wiki_search(site, query)
            if not title:
                continue
            page = self._get_json(
                f"https://{site}/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_"), safe=""),
                self.timeout,
            )
            extract = page.get("extract") or ""
            if extract and page.get("type") != "disambiguation":
                return f"Wikipedia, \"{page.get('title', title)}\": {_shorten(extract)}"
        raise LookupFailed(f"nothing found on Wikipedia for {query!r}")

    def _wiki_search(self, site: str, query: str) -> str | None:
        params = urllib.parse.urlencode({
            "action": "query", "list": "search", "srsearch": query,
            "srlimit": 1, "format": "json", "srprop": "",
        })
        data = self._get_json(f"https://{site}/w/api.php?{params}", self.timeout)
        hits = (data.get("query") or {}).get("search") or []
        return hits[0].get("title") if hits else None

    # -- Weather ----------------------------------------------------------

    def weather(self, city: str) -> str:
        geo = self._get_json(
            "https://geocoding-api.open-meteo.com/v1/search?"
            + urllib.parse.urlencode({"name": city, "count": 1, "language": "en", "format": "json"}),
            self.timeout,
        )
        places = geo.get("results") or []
        if not places:
            raise LookupFailed(f"town {city!r} not found")
        place = places[0]
        params = urllib.parse.urlencode({
            "latitude": place["latitude"], "longitude": place["longitude"],
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,precipitation",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": "auto", "forecast_days": 3,
        })
        data = self._get_json("https://api.open-meteo.com/v1/forecast?" + params, self.timeout)
        cur = data.get("current") or {}
        daily = data.get("daily") or {}
        name = ", ".join(x for x in (place.get("name"), place.get("country")) if x)
        lines = [f"Weather in {name}, now: {_describe(cur.get('weather_code'))}, "
                 f"{_num(cur.get('temperature_2m'))} C (feels like {_num(cur.get('apparent_temperature'))} C), "
                 f"wind {_num(cur.get('wind_speed_10m'))} km/h."]
        days = daily.get("time") or []
        labels = ["Today", "Tomorrow", "The day after"]
        for i, _day in enumerate(days[:3]):
            lines.append(
                f"{labels[i]}: {_describe(_at(daily, 'weather_code', i))}, "
                f"{_num(_at(daily, 'temperature_2m_min', i))} to {_num(_at(daily, 'temperature_2m_max', i))} C, "
                f"{_num(_at(daily, 'precipitation_probability_max', i))}% chance of rain."
            )
        return " ".join(lines)


def _at(daily: dict, key: str, i: int):
    values = daily.get(key) or []
    return values[i] if i < len(values) else None


def _num(v) -> str:
    return "?" if v is None else f"{round(v):g}"


def _describe(code) -> str:
    return WEATHER_CODES.get(code, "unknown weather")
