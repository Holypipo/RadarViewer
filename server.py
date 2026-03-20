#!/usr/bin/env python3
"""
RADAR // CATALUNYA -- Local server

Usage:
    python3 server.py
"""

import argparse
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from flask import Flask, send_from_directory, jsonify, abort

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
CONFIG_FILE = BASE_DIR / "config.py"
AEMET_BASE = "https://opendata.aemet.es/opendata/api"

app = Flask(__name__, static_folder=str(BASE_DIR))
log = logging.getLogger("server")

# Simple in-memory cache: station_id -> {data, fetched_at}
_cache = {}
CACHE_TTL = 300  # seconds — don't re-fetch same station within 5 min


def load_api_key() -> str:
    try:
        text = CONFIG_FILE.read_text(encoding="utf-8")
        for line in text.splitlines():
            if "AEMET_API_KEY" in line and "=" in line:
                val = line.split("=", 1)[1].strip().strip(";").strip("'\"")
                if val and "YOUR_" not in val:
                    return val
    except FileNotFoundError:
        pass
    raise RuntimeError("AEMET_API_KEY not found in config.py")


def aemet_get(path: str, api_key: str, _retry: bool = True):
    """
    AEMET two-step request.
    Returns:
      list/dict  — success
      "429"      — rate limited (caller should tell client to back off)
      "500"      — AEMET server error (transient, worth retrying later)
      None       — no data / 404
    """
    try:
        r1 = requests.get(
            f"{AEMET_BASE}{path}",
            params={"api_key": api_key},
            headers={"cache-control": "no-cache"},
            timeout=8,
        )
        if r1.status_code == 429:
            if _retry:
                log.warning("429 on step 1 — waiting 2s then retrying once")
                time.sleep(2)
                return aemet_get(path, api_key, _retry=False)
            log.error("429 persisted after retry for %s", path)
            return "429"
        if r1.status_code >= 500:
            log.error("AEMET step 1 server error %d for %s", r1.status_code, path)
            return "500"
        if r1.status_code == 404:
            return None
        r1.raise_for_status()
        meta = r1.json()
        if "datos" not in meta:
            log.warning("No datos key: %s", meta.get("descripcion", ""))
            return None
        time.sleep(0.4)
        r2 = requests.get(meta["datos"], timeout=8)
        if r2.status_code == 429:
            if _retry:
                log.warning("429 on step 2 — waiting 2s then retrying once")
                time.sleep(2)
                return aemet_get(path, api_key, _retry=False)
            log.error("429 persisted on step 2 for %s", path)
            return "429"
        if r2.status_code >= 500:
            log.error("AEMET step 2 server error %d for %s", r2.status_code, path)
            return "500"
        r2.raise_for_status()
        return r2.json()
    except requests.RequestException as e:
        log.error("AEMET error: %s", e)
        return None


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
        "N":0,"NNE":22,"NE":45,"ENE":67,"E":90,"ESE":112,"SE":135,"SSE":157,
        "S":180,"SSO":202,"SO":225,"OSO":247,"O":270,"ONO":292,"NO":315,"NNO":337,
    }
    _dv = raw.get("dv")
    if isinstance(_dv, str) and _dv.strip():
        wind_dir_str = _dv.strip()
        wind_deg = wind_dir_map.get(wind_dir_str.upper())
    elif isinstance(_dv, (int, float)):
        wind_deg = int(_dv)
        compass = ["N","NNE","NE","ENE","E","ESE","SE","SSE",
                   "S","SSO","SO","OSO","O","ONO","NO","NNO"]
        wind_dir_str = compass[int((wind_deg + 11.25) / 22.5) % 16]
    else:
        wind_dir_str, wind_deg = "", None

    wind_ms  = f("vv")
    gust_ms  = f("vmax")

    return {
        "station_id":      raw.get("idema"),
        "station_name":    raw.get("ubi"),
        "timestamp_utc":   raw.get("fint"),
        "temp_c":          f("ta"),
        "humidity_pct":    f("hr"),
        "pressure_hpa":    f("pres"),
        "wind_kmh":        round(wind_ms * 3.6, 1) if wind_ms is not None else None,
        "wind_dir_str":    wind_dir_str or None,
        "wind_dir_deg":    wind_deg,
        "gust_kmh":        round(gust_ms * 3.6, 1) if gust_ms is not None else None,
        "precip_mm":       f("prec"),
        "dew_point_c":     f("tpr"),
        "visibility_km":   f("vis"),
    }


# ── Static files ─────────────────────────────────────────────────────────────

@app.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

@app.route("/")
def index():
    path = BASE_DIR / "index.html"
    log.info("Serving index.html from %s (size: %d bytes)", path, path.stat().st_size)
    return send_from_directory(BASE_DIR, "index.html")

@app.route("/<path:filename>")
def static_files(filename):
    return send_from_directory(BASE_DIR, filename)


# ── API ───────────────────────────────────────────────────────────────────────

@app.route("/api/station/<station_id>")
def get_station(station_id):
    """
    Fetch live observation for a single station.
    Cached for CACHE_TTL seconds so rapid re-clicks don't hammer AEMET.
    """
    # Check cache
    cached = _cache.get(station_id)
    if cached and (time.time() - cached["fetched_at"]) < CACHE_TTL:
        log.info("Cache hit for %s (age %.0fs)", station_id, time.time() - cached["fetched_at"])
        return jsonify(cached["data"])

    try:
        api_key = load_api_key()
    except RuntimeError as e:
        abort(500, str(e))

    log.info("Fetching %s from AEMET...", station_id)
    raw_list = aemet_get(f"/observacion/convencional/datos/estacion/{station_id}/", api_key)

    if raw_list == "429":
        return jsonify({
            "error": "rate_limited",
            "message": "AEMET rate limit — please wait 10–15 seconds before trying again."
        }), 429
    if raw_list == "500":
        return jsonify({
            "error": "server_error",
            "message": "AEMET server error — this is temporary, try again in a moment."
        }), 503
    if not raw_list:
        return jsonify({
            "error": "no_data",
            "message": f"No live observations for station {station_id}."
        }), 404

    obs = parse_observation(raw_list[-1])
    result = {
        "fetched_utc": datetime.now(timezone.utc).isoformat(),
        "station":     obs,
    }

    # Also write to conditions.json so fetch.py history still accumulates
    _cache[station_id] = {"data": result, "fetched_at": time.time()}
    _persist_conditions(station_id, obs)

    return jsonify(result)


@app.route("/api/forecast")
def get_forecast():
    """Serve cached forecast.json."""
    path = DATA_DIR / "forecast.json"
    if path.exists():
        text = path.read_text(encoding="utf-8").strip()
        if text:
            return jsonify(json.loads(text))
    abort(404, "No forecast data — run fetch.py once first")


def _persist_conditions(station_id: str, obs: dict):
    """Merge this observation into conditions.json so the frontend history works."""
    try:
        DATA_DIR.mkdir(exist_ok=True)
        path = DATA_DIR / "conditions.json"
        if path.exists():
            existing = json.loads(path.read_text(encoding="utf-8"))
        else:
            existing = {"stations": {}, "primary": station_id}
        existing["stations"][station_id] = obs
        existing["fetched_utc"] = datetime.now(timezone.utc).isoformat()
        existing["primary"] = station_id
        path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        log.warning("Could not persist conditions: %s", e)


@app.route("/api/active-stations")
def get_active_stations():
    """
    Returns the set of station IDs that currently have live observations.
    Cached for 30 min — active set changes slowly.
    """
    cached = _cache.get("__active_stations__")
    if cached and (time.time() - cached["fetched_at"]) < 1800:
        return jsonify(cached["data"])

    try:
        api_key = load_api_key()
    except RuntimeError as e:
        abort(500, str(e))

    log.info("Fetching active station list from AEMET...")
    raw = aemet_get("/observacion/convencional/todas/", api_key)
    if not raw:
        abort(503, "Could not fetch active stations from AEMET")

    active_ids = list({r["idema"] for r in raw if r.get("idema")})
    log.info("Found %d stations with live data", len(active_ids))

    result = {"active_ids": active_ids, "count": len(active_ids)}
    _cache["__active_stations__"] = {"data": result, "fetched_at": time.time()}
    return jsonify(result)


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--host", type=str, default="127.0.0.1")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )
    DATA_DIR.mkdir(exist_ok=True)
    log.info("Serving at http://%s:%d", args.host, args.port)
    app.run(host=args.host, port=args.port, debug=False)