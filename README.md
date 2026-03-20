# RADAR // CATALUNYA

A local weather radar viewer for Catalonia, Spain.
Live animated radar composites + current conditions and forecast from AEMET.

## Project structure

```
radar-viewer/
├── index.html           ← the viewer (open this in a browser)
├── fetch.py             ← Python data fetcher (runs separately)
├── config.template.py   ← copy this to config.py and add your keys
├── config.py            ← your API keys (gitignored — never committed)
└── data/                ← written by fetch.py, read by index.html
    ├── conditions.json
    ├── forecast.json
    └── status.json
```

## Quick start

### 1. Add your API key

```bash
cp config.template.py config.py
# Edit config.py and paste your AEMET key
```

### 2. Install Python dependencies

```bash
pip install requests
```

### 3. Run the fetcher once

```bash
python3 fetch.py
```

This writes `data/conditions.json` and `data/forecast.json`.

### 4. Serve the app

Browsers block `file://` API calls — use a local server:

```bash
python3 -m http.server 8080
# then open http://localhost:8080
```

### 5. Keep data fresh (optional)

```bash
python3 fetch.py --watch   # fetches every 10 min, runs until Ctrl+C
```

Or add to cron for fully automatic updates:

```bash
crontab -e
# Add this line:
*/10 * * * * cd /path/to/radar-viewer && python3 fetch.py >> fetch.log 2>&1
```

## Features

- **Animated radar loop** — last ~2 hours of composite radar frames
- **Play / pause / speed control** — 1×, 2×, 5×
- **Frame scrubbing** — click any dot on the timeline
- **Opacity slider** — tune radar overlay transparency
- **Region presets** — Catalunya, Iberia, Western Mediterranean
- **Current conditions** — temp, humidity, wind (speed + direction), pressure, precipitation from 5 AEMET stations across Catalonia
- **Today's forecast** — sky state and rain probability by time period
- **Data freshness indicator** — shows how old the conditions data is
- **Reflectivity legend** — dBZ scale explained
- **Radar station coverage rings** — La Panadella + El Port (Meteocat) and Barcelona ANE (AEMET)

## AEMET stations monitored

| ID | Name | Purpose |
|----|------|---------|
| 0367 | Girona Aeroport | Primary (conditions panel) |
| 0370B | Girona Centre | Urban reference |
| 0433 | Barcelona Fabra | Southern Catalunya |
| 0016A | Puigcerdà | Mountain / Pyrenees |
| 0034X | Cap de Creus | Coastal / wind |

## API keys

| Service | Where | Cost |
|---------|-------|------|
| AEMET | opendata.aemet.es → "Solicitud de API Key" | Free |
| Meteocat | apidocs.meteocat.gencat.cat | Free (limited) |

> **Security note:** `config.py` is gitignored. Never commit API keys.
> The key lives only on your machine, not in the repository.

## Setting up on a new computer

```bash
git clone https://github.com/you/radar-viewer.git
cd radar-viewer
cp config.template.py config.py
# Paste your AEMET key into config.py
pip install requests
python3 fetch.py
python3 -m http.server 8080
```

## Deploying to the web

The `index.html` is fully static. `fetch.py` needs to run somewhere that can write `data/` and serve it.

**Home machine / Raspberry Pi:** run `fetch.py --watch` as a background process, serve with `python3 -m http.server`.

**VPS:** same as above, add nginx on port 80.

**GitHub Pages:** works for the radar animation (RainViewer tiles), but the conditions panel needs a running `fetch.py` somewhere — so conditions won't update on a purely static host.

## Coming soon
- Meteocat radar composites (higher resolution for Catalunya)
- Historical rainfall accumulation chart
- Storm alert notifications
