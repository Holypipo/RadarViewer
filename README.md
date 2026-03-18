# RADAR // CATALUNYA

A local weather radar viewer for Catalonia, Spain.
Live animated radar composites + current conditions from AEMET.

## Quick start

1. Open `config.js` and paste your AEMET API key
2. Open `index.html` in a browser — that's it

> **Note:** Some browsers block API calls from a local `file://` URL due to CORS.
> If the weather conditions panel shows an error, run a simple local server instead:
>
> ```bash
> # Python 3
> python3 -m http.server 8080
> # then open http://localhost:8080
> ```
>
> Or with Node:
> ```bash
> npx serve .
> ```

## Features

- **Animated radar loop** — last 2 hours of radar frames (10 frames, 12 min apart)
- **Play / pause / speed control** — 1×, 2×, 5×
- **Frame scrubbing** — click any dot on the timeline to jump to that frame
- **Opacity slider** — tune radar overlay transparency
- **Region presets** — Catalunya, Iberia, Western Mediterranean
- **Current conditions panel** — temperature, humidity, wind, pressure from Girona airport (AEMET station 0367)
- **Reflectivity legend** — dBZ scale with rain intensity descriptions
- **Radar station coverage rings** — La Panadella, El Port (Meteocat) + Barcelona ANE (AEMET)

## API keys

| Key | Where to get it | Cost |
|-----|----------------|------|
| AEMET | opendata.aemet.es | Free |
| Meteocat | apidocs.meteocat.gencat.cat | Free (limited) |

The radar animation works without any API key (via RainViewer).
The conditions panel requires your AEMET key.

## Deploy to the web (when ready)

This is a fully static site — no backend needed.

**Netlify (easiest):**
1. Go to netlify.com → "Add new site" → "Deploy manually"
2. Drag and drop this folder
3. Done — you get a live URL instantly

**GitHub Pages:**
1. Push this folder to a GitHub repo
2. Settings → Pages → Deploy from branch (main)
3. Live in ~1 minute

## Data sources

- **Radar composites:** [RainViewer API](https://www.rainviewer.com/api.html) — free, no key needed
- **Weather observations:** [AEMET OpenData](https://opendata.aemet.es) — free API key required
- **Meteocat:** [api.meteo.cat](https://apidocs.meteocat.gencat.cat) — Catalan met service (key pending)
