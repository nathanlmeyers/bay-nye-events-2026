"""City polygons (point-in-polygon) and cached geocoding."""
import json
import os
import re
import sys
import time
import urllib.parse

from .http import fetch_json

HERE = os.path.dirname(__file__)
CACHE_PATH = os.path.join(HERE, "data", "geocache.json")
_cities = None
_cache = None


def _load_cities():
    global _cities
    if _cities is None:
        with open(os.path.join(HERE, "data", "cities.geojson")) as f:
            fc = json.load(f)
        _cities = []
        for feat in fc["features"]:
            g = feat["geometry"]
            polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
            _cities.append((feat["properties"]["name"], polys))
    return _cities


def _in_ring(x, y, ring):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def city_for(lat, lng):
    """Return 'San Francisco' / 'Oakland' if the point is inside that city, else None."""
    if lat is None or lng is None:
        return None
    for name, polys in _load_cities():
        for poly in polys:
            if _in_ring(lng, lat, poly[0]) and not any(_in_ring(lng, lat, h) for h in poly[1:]):
                return name
    return None


def _load_cache():
    global _cache
    if _cache is None:
        try:
            with open(CACHE_PATH) as f:
                _cache = json.load(f)
        except FileNotFoundError:
            _cache = {}
    return _cache


def save_cache():
    if _cache is not None:
        with open(CACHE_PATH, "w") as f:
            json.dump(_cache, f, indent=1, sort_keys=True)


def _nominatim(q):
    url = ("https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&countrycodes=us"
           "&viewbox=-122.53,37.86,-122.11,37.70&bounded=1&q=" + urllib.parse.quote(q))
    time.sleep(1.1)  # Nominatim usage policy: max 1 req/s
    res = fetch_json(url, headers={"User-Agent": "nye-event-map-builder/1.0"})
    if res:
        return float(res[0]["lat"]), float(res[0]["lon"])
    return None


def _census(address):
    url = ("https://geocoding.geo.census.gov/geocoder/locations/onelineaddress?benchmark=Public_AR_Current"
           "&format=json&address=" + urllib.parse.quote(address))
    res = fetch_json(url)["result"]["addressMatches"]
    # Census happily matches "1000 Van Ness Ave" to "1000 S Van Ness Ave"; require the matched address to
    # start with the same house number + first street word we asked for.
    m = re.match(r"\s*(\d+[a-z]?)\s+([a-z0-9]+)", address.lower())
    for r in res:
        if m and not r["matchedAddress"].lower().startswith(f"{m.group(1)} {m.group(2)}"):
            continue
        c = r["coordinates"]
        return float(c["y"]), float(c["x"])
    return None


def geocode(venue_name, address=None, city=None):
    """Best-effort geocode. Returns (lat, lng) or None. Results (incl. misses) are cached."""
    city = city or ""
    key = f"{(venue_name or '').lower().strip()}|{(address or '').lower().strip()}|{city.lower()}"
    cache = _load_cache()
    if key in cache:
        return tuple(cache[key]) if cache[key] else None
    result = None
    attempts = []
    if address and re.search(r"\d", address):
        full = address if city.lower() in address.lower() else f"{address}, {city}, CA"
        attempts += [("census", full), ("nominatim", full)]
    if venue_name:
        attempts.append(("nominatim", f"{venue_name}, {city or 'San Francisco'}, CA"))
    for kind, q in attempts:
        try:
            result = _census(q) if kind == "census" else _nominatim(q)
        except Exception as e:  # noqa: BLE001
            print(f"  geocode {kind} {q!r}: {e}", file=sys.stderr)
        if result:
            break
    cache[key] = list(result) if result else None
    return result
