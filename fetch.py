#!/usr/bin/env python3
"""
RADAR // CATALUNYA -- Data fetcher
Pulls weather observations from AEMET and writes JSON to ./data/

Usage:
    python3 fetch.py               # fetch observations + stations inventory
    python3 fetch.py --watch       # fetch every 10 min continuously
    python3 fetch.py --stations    # refresh station inventory only and exit
"""

import json
import time
import argparse
import logging
from datetime import datetime, timezone
from pathlib import Path

import requests

# -- Config ------------------------------------------------------------------
DATA_DIR    = Path(__file__).parent / "data"
CONFIG_FILE = Path(__file__).parent / "config.py"

# Fallback stations used if data/monitored.json doesn't exist yet
DEFAULT_STATIONS = {
    "0367":  "Girona Aeroport",
    "0016A": "Puigcerda",
    "0034X": "Cap de Creus",
    "0200E": "Barcelona El Prat",
    "0149X": "Lleida",
}
PRIMARY_STATION  = "0367"
AEMET_BASE       = "https://opendata.aemet.es/opendata/api"
FETCH_INTERVAL   = 600  # seconds

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("fetch")


# -- Helpers -----------------------------------------------------------------

def load_api_key() -> str:
    try:
        text = CONFIG_FILE.read_text()
        for line in text.splitlines():
            if "AEMET_API_KEY" in line and "=" in line:
                val = line.split("=", 1)[1].strip().strip(";").strip("'\"")
                if val and "YOUR_" not in val:
                    return val
    except FileNotFoundError:
        pass
    raise RuntimeError("AEMET_API_KEY not found in config.py")


def load_monitored() -> dict:
    """Read monitored stations from data/monitored.json, fallback to defaults."""
    path = DATA_DIR / "monitored.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data:
                log.info("Loaded %d monitored stations from monitored.json", len(data))
                return data
        except Exception as e:
            log.warning("Could not read monitored.json: %s", e)
    log.info("Using default station list")
    return DEFAULT_STATIONS.copy()


def aemet_get(path: str, api_key: str):
    """AEMET two-step request pattern."""
    headers = {"cache-control": "no-cache"}
    try:
        r1 = requests.get(
            f"{AEMET_BASE}{path}",
            params={"api_key": api_key},
            headers=headers,
            timeout=15,
        )
        r1.raise_for_status()
        meta = r1.json()
        if "datos" not in meta:
            log.warning("No 'datos' key in AEMET response: %s", meta)
            return None
        r2 = requests.get(meta["datos"], timeout=15)
        r2.raise_for_status()
        return r2.json()
    except requests.RequestException as e:
        log.error("AEMET request failed: %s", e)
        return None


def write_json(filename: str, data):
    DATA_DIR.mkdir(exist_ok=True)
    path = DATA_DIR / filename
    tmp  = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    log.info("Wrote %s (%d bytes)", path.name, path.stat().st_size)


# -- Station inventory -------------------------------------------------------

def fetch_stations(api_key: str):
    """
    Fetch the full AEMET station inventory and write data/stations.json.
    Returns a dict keyed by station id.
    Each entry: { id, name, lat, lon, alt, province }
    """
    log.info("Fetching full station inventory from AEMET...")
    raw = aemet_get("/valores/climatologicos/inventarioestaciones/todasestaciones/", api_key)
    if not raw or not isinstance(raw, list):
        log.error("Could not fetch station inventory — got: %s", raw)
        return None

    # Debug: show first record so we can see the actual field names + format
    if raw:
        log.info("First station record keys: %s", list(raw[0].keys()))
        log.info("First station sample: %s", raw[0])

    stations = {}
    for s in raw:
        sid = s.get("indicativo") or s.get("idema")  # inventory=indicativo, obs=idema
        if not sid:
            continue

        # Lat/lon come as strings like "41.983" or with degree symbols "41 58 N"
        lat = parse_coord(s.get("latitud", ""))
        lon = parse_coord(s.get("longitud", ""))
        if lat is None or lon is None:
            continue

        stations[sid] = {
            "id":       sid,
            "name":     (s.get("nombre") or s.get("ubi") or sid or "").strip(),
            "lat":      lat,
            "lon":      lon,
            "alt":      s.get("altitud"),
            "province": s.get("provincia", ""),
        }

    log.info("Parsed %d stations with coordinates", len(stations))
    write_json("stations.json", stations)
    time.sleep(2)  # brief pause after bulk inventory call
    return stations


def parse_coord(val) -> float | None:
    """Handle AEMET coordinate formats.
    Decimal: '41.983'
    Compact DMS: '394924N' = 39deg 49min 24sec North
                 '0025309E' = 002deg 53min 09sec East (lon has leading zero)
    """
    if val is None or val == "":
        return None
    val = str(val).strip()
    # Plain decimal
    try:
        return float(val)
    except ValueError:
        pass
    # Compact DDMMSSE or DDDMMSSD format (last char is hemisphere)
    try:
        hemi = val[-1].upper()
        sign = -1 if hemi in ("S", "W") else 1
        digits = val[:-1]           # e.g. "394924" or "0025309"
        # Longitude has 7 digits (3 for deg), latitude has 6 (2 for deg)
        if len(digits) == 7:
            d, m, s = int(digits[0:3]), int(digits[3:5]), int(digits[5:7])
        elif len(digits) == 6:
            d, m, s = int(digits[0:2]), int(digits[2:4]), int(digits[4:6])
        else:
            return None
        return round(sign * (d + m / 60 + s / 3600), 6)
    except (ValueError, IndexError):
        return None


# -- Observations ------------------------------------------------------------

def parse_observation(raw: dict) -> dict:
    def f(key):
        v = raw.get(key)
        if v is None or v == "":
            return None
        try:
            return float(str(v).replace(",", "."))
        except ValueError:
            return None

    wind_dir_map = {
        "N": 0, "NNE": 22, "NE": 45, "ENE": 67,
        "E": 90, "ESE": 112, "SE": 135, "SSE": 157,
        "S": 180, "SSO": 202, "SO": 225, "OSO": 247,
        "O": 270, "ONO": 292, "NO": 315, "NNO": 337,
    }
    _dv = raw.get("dv")
    if isinstance(_dv, str) and _dv.strip():
        wind_dir_str = _dv.strip()
        wind_deg = wind_dir_map.get(wind_dir_str.upper(), None)
    elif isinstance(_dv, (int, float)):
        wind_deg = int(_dv)
        compass = ["N","NNE","NE","ENE","E","ESE","SE","SSE",
                   "S","SSO","SO","OSO","O","ONO","NO","NNO"]
        wind_dir_str = compass[int((wind_deg + 11.25) / 22.5) % 16]
    else:
        wind_dir_str = ""
        wind_deg = None

    wind_ms  = f("vv")
    wind_kmh = round(wind_ms * 3.6, 1) if wind_ms is not None else None
    gust_ms  = f("vmax")
    gust_kmh = round(gust_ms * 3.6, 1) if gust_ms is not None else None

    return {
        "station_id":      raw.get("idema"),
        "station_name":    raw.get("ubi"),
        "timestamp_utc":   raw.get("fint"),
        "temp_c":          f("ta"),
        "temp_min_c":      f("tamin"),
        "temp_max_c":      f("tamax"),
        "humidity_pct":    f("hr"),
        "pressure_hpa":    f("pres"),
        "pressure_sl_hpa": f("pres_nmar"),
        "wind_kmh":        wind_kmh,
        "wind_dir_str":    wind_dir_str or None,
        "wind_dir_deg":    wind_deg,
        "gust_kmh":        gust_kmh,
        "precip_mm":       f("prec"),
        "visibility_km":   f("vis"),
        "snow_cm":         f("nieve"),
        "dew_point_c":     f("tpr"),
    }


def fetch_conditions(api_key: str, stations: dict):
    results = {}
    for station_id, name in stations.items():
        log.info("Fetching station %s (%s)...", station_id, name)
        time.sleep(1.1)  # AEMET free tier: ~1 req/sec
        raw_list = aemet_get(
            f"/observacion/convencional/datos/estacion/{station_id}/",
            api_key,
        )
        if not raw_list:
            log.warning("No data for station %s", station_id)
            continue
        results[station_id] = parse_observation(raw_list[-1])

    if not results:
        return None

    # Primary = first station that has data, preferring 0367
    primary = PRIMARY_STATION if PRIMARY_STATION in results else next(iter(results))

    return {
        "fetched_utc": datetime.now(timezone.utc).isoformat(),
        "primary":     primary,
        "stations":    results,
    }


# -- Forecast ----------------------------------------------------------------

def fetch_forecast(api_key: str):
    log.info("Fetching forecast for Girona...")
    data = aemet_get("/prediccion/especifica/municipio/horaria/17079", api_key)
    if not data or not isinstance(data, list):
        return None
    try:
        pred  = data[0]["prediccion"]["dia"]
        today = pred[0] if pred else {}

        sky_states = today.get("estadoCielo", [])[:6]
        precip     = today.get("precipitacion", [])[:6]

        temps_list = today.get("temperatura", [])
        temp_max = temp_min = None
        if isinstance(temps_list, list):
            for t in temps_list:
                p = str(t.get("periodo", "")).lower()
                v = t.get("value")
                if p == "maxima" and v not in (None, ""):
                    try: temp_max = float(v)
                    except (ValueError, TypeError): pass
                elif p == "minima" and v not in (None, ""):
                    try: temp_min = float(v)
                    except (ValueError, TypeError): pass
        elif isinstance(temps_list, dict):
            try: temp_max = float(temps_list.get("maxima") or 0)
            except (ValueError, TypeError): pass
            try: temp_min = float(temps_list.get("minima") or 0)
            except (ValueError, TypeError): pass

        return {
            "municipality": "Girona",
            "date":         today.get("fecha"),
            "temp_max_c":   temp_max,
            "temp_min_c":   temp_min,
            "sky_states":   [
                {"period": s.get("periodo"), "desc": s.get("descripcion"), "value": s.get("value")}
                for s in sky_states if isinstance(s, dict)
            ],
            "precip_prob": [
                {"period": p.get("periodo"), "prob": p.get("value")}
                for p in precip if isinstance(p, dict)
            ],
        }
    except (KeyError, IndexError, TypeError) as e:
        log.warning("Could not parse forecast: %s", e)
        return None


# -- Main cycles -------------------------------------------------------------

def run_once(api_key: str, refresh_stations: bool = False):
    log.info("--- Fetch cycle starting ---")

    # Refresh station inventory if requested or if file is missing
    stations_path = DATA_DIR / "stations.json"
    if refresh_stations or not stations_path.exists():
        fetch_stations(api_key)

    monitored = load_monitored()
    conditions = fetch_conditions(api_key, monitored)
    if conditions:
        write_json("conditions.json", conditions)
    else:
        log.error("Could not fetch conditions -- skipping write")

    forecast = fetch_forecast(api_key)
    if forecast:
        write_json("forecast.json", forecast)
    else:
        log.warning("Forecast unavailable -- skipping write")

    write_json("status.json", {
        "last_fetch_utc": datetime.now(timezone.utc).isoformat(),
        "ok": conditions is not None,
    })
    log.info("--- Fetch cycle complete ---")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="RADAR // Catalunya data fetcher")
    parser.add_argument("--watch",    action="store_true", help="Run continuously every 10 min")
    parser.add_argument("--stations", action="store_true", help="Refresh station inventory and exit")
    parser.add_argument("--key",      type=str,            help="Override AEMET API key")
    args = parser.parse_args()

    try:
        api_key = args.key or load_api_key()
    except RuntimeError as e:
        log.error(e)
        raise SystemExit(1)

    log.info("AEMET key loaded")

    if args.stations:
        fetch_stations(api_key)
        raise SystemExit(0)

    if args.watch:
        log.info("Watch mode -- fetching every %d s. Ctrl+C to stop.", FETCH_INTERVAL)
        first = True
        while True:
            run_once(api_key, refresh_stations=first)
            first = False
            log.info("Sleeping %d s...", FETCH_INTERVAL)
            time.sleep(FETCH_INTERVAL)
    else:
        run_once(api_key, refresh_stations=True)
