"""Zentrale Einstellungen. Alles, was man anpassen will, steht hier."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DOCS = ROOT / "docs"

# Ort: MeteoSchweiz-Messstation Einsiedeln (EIN)
STATION = "ein"
LAT, LON, ELEV = 47.133042, 8.756556, 910
TZ = "Europe/Zurich"

# Prognosemodelle bei Open-Meteo (kostenlos, ohne Schlüssel)
MODELS = {
    "meteoswiss_icon_ch1": "MeteoSchweiz ICON-CH1",
    "meteoswiss_icon_ch2": "MeteoSchweiz ICON-CH2",
    "icon_d2": "DWD ICON-D2",
    "ecmwf_ifs025": "ECMWF IFS",
}
HOURLY_VARS = ["sunshine_duration", "cloud_cover", "cloud_cover_low", "precipitation", "temperature_2m"]

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_ARCHIVE = "https://historical-forecast-api.open-meteo.com/v1/forecast"
SMN_BASE = f"https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/{STATION}/ogd-smn_{STATION}"

# Optional (als GitHub-Secrets setzen):
WEBCAM_URL = os.environ.get("WEBCAM_URL", "").strip()          # direkte URL zu einem JPG/PNG der Webcam
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5")
# Gratis-Alternative: lokales Bildmodell über Ollama (läuft im GitHub-Runner oder auf einem eigenen Rechner)
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "").strip()          # z.B. qwen2.5vl:3b
OLLAMA_URL = os.environ.get("OLLAMA_URL", "").strip() or "http://localhost:11434"
# Gratis-APIs (OpenAI-kompatibel):
#  - GitHub Models: braucht in der GitHub Action keinen eigenen Schlüssel (GITHUB_TOKEN mit "models: read")
#  - Google Gemini: Gratis-Schlüssel von aistudio.google.com
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
GITHUB_MODEL = os.environ.get("GITHUB_MODEL", "").strip() or "openai/gpt-4.1-mini"
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-flash-latest"
METEOBLUE_KEY = os.environ.get("METEOBLUE_KEY", "").strip()    # optional, meteoblue-API
# Alternative zur WEBCAM_URL: Windy Webcams API (Gratis-Schlüssel auf api.windy.com/keys)
WINDY_KEY = (os.environ.get("WINDY_KEY", "") or os.environ.get("WIND_KEY", "")).strip()  # WIND_KEY: Tippfehler-Variante
WINDY_WEBCAM_ID = os.environ.get("WINDY_WEBCAM_ID", "").strip() or "1363622353"  # Einsiedeln: Klosterplatz
# Falls der Windy-Schlüssel auf eine Domain beschränkt ist: diese Adresse wird als Referer mitgeschickt
_owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "").strip().lower()
WINDY_REFERER = os.environ.get("WINDY_REFERER", "").strip() or (f"https://{_owner}.github.io/" if _owner else "")

# Ein Tag gilt als "sonnig", wenn mindestens so viele Sonnenstunden gemessen werden
SUNNY_HOURS = 3.0
# Prognose-Zeitfenster (Ortszeit): "am Morgen" und "am Vorabend"
MORNING_WINDOW = (4, 9)     # Ausgabe zwischen 04:00 und 08:59
EVENING_WINDOW = (16, 21)   # Ausgabe am Vortag zwischen 16:00 und 20:59
