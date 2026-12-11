"""Datenquellen: Open-Meteo-Prognosen, MeteoSchweiz-Messwerte, meteoblue (optional), Webcam + KI."""
from __future__ import annotations

import base64
import csv
import io
import json
import re
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests

from . import config as C

TZ = ZoneInfo(C.TZ)
UA = {"User-Agent": "wetter-einsiedeln/1.0 (Prognose-Vergleich, privat)"}


# ---------------------------------------------------------------- Prognosen
def parse_open_meteo(js: dict, issued: str, models: dict, suffix: str = "") -> list[dict]:
    """Wandelt eine Open-Meteo-Antwort (mehrere Modelle) in Zeilen um.
    Bei mehreren Modellen haben die Felder den Modellnamen als Endung (z.B. sunshine_duration_icon_d2)."""
    h = js.get("hourly", {})
    times = h.get("time", [])
    rows = []
    for model in models:
        def col(var):
            v = h.get(f"{var}_{model}")
            if v is None and len(models) == 1:
                v = h.get(var)
            return v
        sun = col("sunshine_duration")
        if sun is None or all(x is None for x in sun):
            continue
        cc, ccl, pr, t2 = (col(v) for v in ("cloud_cover", "cloud_cover_low", "precipitation", "temperature_2m"))
        for i, t in enumerate(times):
            if sun[i] is None:
                continue
            rows.append({
                "issued": issued, "model": model + suffix, "target": t,
                "sun_min": round(sun[i] / 60, 1),
                "cloud": cc[i] if cc else "", "cloud_low": ccl[i] if ccl else "",
                "precip": pr[i] if pr else "", "temp": t2[i] if t2 else "",
            })
    return rows


def fetch_forecasts(now: datetime) -> list[dict]:
    params = {
        "latitude": C.LAT, "longitude": C.LON, "elevation": C.ELEV, "timezone": C.TZ,
        "hourly": ",".join(C.HOURLY_VARS), "models": ",".join(C.MODELS), "forecast_days": 3,
    }
    r = requests.get(C.OPEN_METEO, params=params, headers=UA, timeout=60)
    r.raise_for_status()
    issued = now.astimezone(TZ).strftime("%Y-%m-%dT%H:%M")
    rows = parse_open_meteo(r.json(), issued, C.MODELS)
    if C.METEOBLUE_KEY:
        try:
            rows += fetch_meteoblue(issued)
        except Exception as e:  # optional, darf scheitern
            print("meteoblue:", e)
    return rows


def fetch_meteoblue(issued: str) -> list[dict]:
    url = "https://my.meteoblue.com/packages/basic-1h_clouds-1h_sunmoon"
    p = {"lat": C.LAT, "lon": C.LON, "asl": C.ELEV, "tz": C.TZ, "format": "json", "apikey": C.METEOBLUE_KEY}
    js = requests.get(url, params=p, headers=UA, timeout=60).json()
    d1 = js.get("data_1h", {})
    rows = []
    for i, t in enumerate(d1.get("time", [])):
        sun = (d1.get("sunshinetime") or [None] * (i + 1))[i]
        if sun is None:
            continue
        rows.append({"issued": issued, "model": "meteoblue", "target": t.replace(" ", "T"),
                     "sun_min": sun, "cloud": (d1.get("totalcloudcover") or [""] * (i + 1))[i],
                     "cloud_low": (d1.get("lowclouds") or [""] * (i + 1))[i],
                     "precip": (d1.get("precipitation") or [""] * (i + 1))[i],
                     "temp": (d1.get("temperature") or [""] * (i + 1))[i]})
    return rows


def fetch_archive_forecasts(start: str, end: str) -> list[dict]:
    """Archivierte Kurzfrist-Prognosen (Open-Meteo Historical Forecast API) zum Auffüllen."""
    params = {
        "latitude": C.LAT, "longitude": C.LON, "elevation": C.ELEV, "timezone": C.TZ,
        "hourly": ",".join(C.HOURLY_VARS), "models": ",".join(C.MODELS),
        "start_date": start, "end_date": end,
    }
    last = None
    for attempt in range(4):  # die Archiv-API ist manchmal langsam -> mehrere Versuche
        try:
            r = requests.get(C.OPEN_METEO_ARCHIVE, params=params, headers=UA, timeout=300)
            r.raise_for_status()
            return parse_open_meteo(r.json(), "archiv", C.MODELS)
        except requests.RequestException as e:
            last = e
            time.sleep(20 * (attempt + 1))
    raise last


# ---------------------------------------------------------------- Messwerte MeteoSchweiz
PARAMS_10MIN = {"sre000z0": "sun_min", "gre000z0": "radiation", "rre150z0": "precip", "tre200s0": "temp", "ure200s0": "humidity"}
PARAMS_DAY = {"sre000d0": "sun_min", "gre000d0": "radiation", "rre150d0": "precip", "tre200d0": "temp"}


def parse_smn_csv(text: str, mapping: dict) -> list[dict]:
    """MeteoSchweiz Open Data: Semikolon-CSV, Zeitstempel 'dd.mm.yyyy HH:MM' in UTC."""
    rdr = csv.DictReader(io.StringIO(text), delimiter=";")
    out = []
    for row in rdr:
        ts = (row.get("reference_timestamp") or "").strip()
        m = re.match(r"(\d{2})\.(\d{2})\.(\d{4}) (\d{2}):(\d{2})", ts)
        if not m:
            continue
        d, mo, y, hh, mi = map(int, m.groups())
        utc = datetime(y, mo, d, hh, mi, tzinfo=timezone.utc)
        rec = {"time_utc": utc.strftime("%Y-%m-%dT%H:%M")}
        for k, name in mapping.items():
            v = (row.get(k) or "").strip()
            try:
                rec[name] = float(v)
            except ValueError:
                rec[name] = ""
        out.append(rec)
    return out


def _get_text(url: str) -> str:
    r = requests.get(url, headers=UA, timeout=120)
    r.raise_for_status()
    for enc in ("utf-8", "cp1252"):
        try:
            return r.content.decode(enc)
        except UnicodeDecodeError:
            pass
    return r.content.decode("latin-1")


def fetch_obs_10min() -> list[dict]:
    return parse_smn_csv(_get_text(C.SMN_BASE + "_t_now.csv"), PARAMS_10MIN) + \
        parse_smn_csv(_get_text(C.SMN_BASE + "_t_recent.csv"), PARAMS_10MIN)


def fetch_obs_daily(historical: bool = False) -> list[dict]:
    rows = parse_smn_csv(_get_text(C.SMN_BASE + "_d_recent.csv"), PARAMS_DAY)
    if historical:
        rows = parse_smn_csv(_get_text(C.SMN_BASE + "_d_historical.csv"), PARAMS_DAY) + rows
    return rows


# ---------------------------------------------------------------- Webcam + KI
PROMPT = """Du siehst ein aktuelles Webcam-Bild aus Einsiedeln (Schweiz, 900 m ü. M.).
Beurteile das Wetter, so wie es ein Beobachter vor Ort melden würde. Antworte NUR mit JSON:
{"bild_ok": true/false,          // false bei schwarzem, eingefrorenem oder unbrauchbarem Bild
 "nacht": true/false,
 "sonne": true/false,            // scheint die Sonne gerade (Schatten, direktes Licht)?
 "blauer_himmel_anteil": 0-100,  // Anteil sichtbarer blauer Himmel in %
 "bewoelkung_achtel": 0-8,
 "nebel_oder_hochnebel": true/false,
 "niederschlag": "keiner"|"regen"|"schnee",
 "sichtweite": "gut"|"maessig"|"schlecht",
 "kommentar": "max. 12 Wörter"}"""


def windy_image_url(js: dict) -> str:
    """Wählt aus der Antwort der Windy-API die grösste verfügbare aktuelle Bildadresse."""
    cur = (js.get("images") or {}).get("current") or {}
    for size in ("full", "preview", "thumbnail", "icon"):
        if cur.get(size):
            return cur[size]
    return ""


def fetch_webcam() -> tuple[bytes, str] | None:
    url = C.WEBCAM_URL
    if not url and C.WINDY_KEY:
        api = f"https://api.windy.com/webcams/api/v3/webcams/{C.WINDY_WEBCAM_ID}"
        js = requests.get(api, params={"include": "images"}, headers={**UA, "x-windy-api-key": C.WINDY_KEY, **({"Referer": C.WINDY_REFERER, "Origin": C.WINDY_REFERER.rstrip("/")} if C.WINDY_REFERER else {})}, timeout=60)
        js.raise_for_status()
        url = windy_image_url(js.json())   # Adressen laufen nach kurzer Zeit ab -> sofort herunterladen
        if not url:
            raise ValueError("Windy-API lieferte kein aktuelles Bild")
    if not url:
        return None
    r = requests.get(url, headers=UA, timeout=60)
    r.raise_for_status()
    ctype = r.headers.get("content-type", "image/jpeg").split(";")[0]
    if not ctype.startswith("image/"):
        raise ValueError(f"WEBCAM_URL liefert kein Bild, sondern {ctype}")
    return r.content, ctype


def parse_json_answer(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {}
    raw = re.sub(r"//[^\n]*", "", m.group(0))  # Kommentare entfernen, falls das Modell sie kopiert
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}


def classify_image(img: bytes, media_type: str) -> dict:
    """Probiert die eingerichteten Bildmodelle der Reihe nach; das erste, das antwortet, gewinnt.
    Reihenfolge: Gemini (gratis, Schlüssel) -> Claude (kostet wenig) -> Ollama im Runner (gratis, ohne Schlüssel)."""
    tries = []
    if C.GEMINI_API_KEY:
        tries.append(("gemini", lambda: classify_openai_compatible(
            img, media_type, "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            C.GEMINI_API_KEY, C.GEMINI_MODEL)))
    if C.ANTHROPIC_API_KEY:
        tries.append(("claude", lambda: classify_claude(img, media_type)))
    if C.OLLAMA_MODEL:
        tries.append(("ollama", lambda: classify_ollama(img)))
    if C.GITHUB_TOKEN:
        tries.append(("github", lambda: classify_openai_compatible(
            img, media_type, "https://models.github.ai/inference/chat/completions", C.GITHUB_TOKEN, C.GITHUB_MODEL)))
    for name, fn in tries:
        try:
            res = fn()
            if res:
                res["modell"] = name
                return res
        except Exception as e:
            print(f"Bildmodell {name}: {e}")
    return {}


def classify_openai_compatible(img: bytes, media_type: str, url: str, key: str, model: str) -> dict:
    data_url = f"data:{media_type};base64,{base64.b64encode(img).decode()}"
    body = {"model": model, "temperature": 0, "max_tokens": 300, "messages": [{"role": "user", "content": [
        {"type": "text", "text": PROMPT}, {"type": "image_url", "image_url": {"url": data_url}}]}]}
    r = requests.post(url, json=body, timeout=90, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                                         "Accept": "application/json"}, allow_redirects=False)
    try:
        js = r.json()
    except ValueError:
        raise RuntimeError(f"HTTP {r.status_code}, keine JSON-Antwort: {r.headers.get('content-type')} {r.text[:200]!r}")
    if r.status_code >= 400 or "choices" not in js:
        raise RuntimeError(f"HTTP {r.status_code}: {str(js)[:300]}")
    return parse_json_answer(js["choices"][0]["message"]["content"] or "")


def classify_ollama(img: bytes) -> dict:
    body = {"model": C.OLLAMA_MODEL, "prompt": PROMPT, "images": [base64.b64encode(img).decode()],
            "stream": False, "format": "json", "options": {"temperature": 0}}
    r = requests.post(C.OLLAMA_URL.rstrip("/") + "/api/generate", json=body, timeout=600)
    r.raise_for_status()
    res = parse_json_answer(r.json().get("response", ""))
    return res


def classify_claude(img: bytes, media_type: str) -> dict:
    body = {
        "model": C.CLAUDE_MODEL, "max_tokens": 300,
        "messages": [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                         "data": base64.b64encode(img).decode()}},
            {"type": "text", "text": PROMPT}]}],
    }
    r = requests.post("https://api.anthropic.com/v1/messages", json=body, timeout=90, headers={
        "x-api-key": C.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    r.raise_for_status()
    text = "".join(b.get("text", "") for b in r.json().get("content", []))
    return parse_json_answer(text)
