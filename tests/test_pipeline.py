"""Prüft Parser und Auswertung mit künstlichen Daten (ohne Internet).

    python -m tests.test_pipeline            # Test
    python -m tests.test_pipeline --demo DIR # schreibt Demo-data.json nach DIR (für Dashboard-Vorschau)
"""
import json
import math
import random
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from wetter import config as C
from wetter import evaluate as E
from wetter import sources as S
from wetter.store import by_month, upsert

TZ = ZoneInfo(C.TZ)


def fake_open_meteo(day0, ndays):
    times, h = [], {}
    for d in range(ndays):
        for hr in range(24):
            times.append(f"{day0 + timedelta(days=d)}T{hr:02d}:00")
    h["time"] = times
    for m in C.MODELS:
        h[f"sunshine_duration_{m}"] = [(3600 * random.random() if 8 <= int(t[11:13]) <= 16 else 0) for t in times]
        for v in ("cloud_cover", "cloud_cover_low", "precipitation", "temperature_2m"):
            h[f"{v}_{m}"] = [random.random() * 100 for _ in times]
    return {"hourly": h}


def fake_smn_csv(start_utc, n, daily=False):
    head = "station_abbr;reference_timestamp;" + (";".join(S.PARAMS_DAY) if daily else ";".join(S.PARAMS_10MIN))
    lines = [head]
    for i in range(n):
        t = start_utc + (timedelta(days=i) if daily else timedelta(minutes=10 * i))
        loc = t.astimezone(TZ)
        sun = (random.choice([0, 0, 10]) if 8 <= loc.hour <= 16 else 0) if not daily else random.choice([0, 30, 240, 420])
        vals = [sun, 50, 0.1, -3, 80][: len(S.PARAMS_DAY if daily else S.PARAMS_10MIN)]
        lines.append(f"EIN;{t:%d.%m.%Y %H:%M};" + ";".join(map(str, vals)))
    return "\n".join(lines)


def run(tmp: Path):
    C.DATA, C.DOCS = tmp / "data", tmp / "docs"
    random.seed(3)
    today = datetime.now(TZ).date()
    # Archiv + Tageswerte für 60 Tage
    rows = S.parse_open_meteo(fake_open_meteo(today - timedelta(days=60), 58), "archiv", C.MODELS)
    rows = [r for r in rows if 5 <= int(r["target"][11:13]) <= 19]
    for mo, rs in by_month(rows, "target").items():
        upsert(C.DATA / "archive_fc" / f"{mo}.csv", rs, ("model", "target"))
    d0 = datetime.combine(today - timedelta(days=60), datetime.min.time(), timezone.utc)
    upsert(C.DATA / "obs_daily.csv", S.parse_smn_csv(fake_smn_csv(d0, 58, daily=True), S.PARAMS_DAY), ("time_utc",))
    # gesammelte Prognosen + 10-min-Werte für die letzten 3 Tage
    for back in (3, 2, 1, 0):
        day = today - timedelta(days=back)
        for hh in (6, 18):
            issued = f"{day}T{hh:02d}:05"
            rs = S.parse_open_meteo(fake_open_meteo(day, 3), issued, C.MODELS)
            rs = [r for r in rs if 5 <= int(r["target"][11:13]) <= 19]
            upsert(C.DATA / "forecasts" / f"{issued[:7]}.csv", rs, ("issued", "model", "target"))
    s10 = datetime.combine(today - timedelta(days=3), datetime.min.time(), TZ).astimezone(timezone.utc)
    obs = S.parse_smn_csv(fake_smn_csv(s10, 144 * 3 + 60), S.PARAMS_10MIN)
    for mo, rs in by_month(obs, "time_utc").items():
        upsert(C.DATA / "obs10" / f"{mo}.csv", rs, ("time_utc",))
    cam = []
    for back in (3, 2, 1, 0):
        for hr in range(8, 17):
            fog = random.random() < .5
            cam.append({"time_local": f"{today - timedelta(days=back)}T{hr:02d}:17", "thumb": "", "bild_ok": True, "nacht": False,
                        "sonne": not fog and random.random() < .6, "blauer_himmel_anteil": 0 if fog else 40, "bewoelkung_achtel": 8 if fog else 3,
                        "nebel_oder_hochnebel": fog, "niederschlag": "keiner", "sichtweite": "schlecht" if fog else "gut",
                        "kommentar": "Hochnebel, grau" if fog else "teilweise sonnig"})
    upsert(C.DATA / "webcam" / f"{today:%Y-%m}.csv", cam, ("time_local",))
    E.build()
    js = json.loads((C.DATA / "auswertung.json").read_text())
    assert len(js["days"]) >= 58, len(js["days"])
    assert js["metrics"]["meteoswiss_icon_ch2"]["archiv"]["n"] > 40
    assert any("morgen" in d["fc"].get("meteoswiss_icon_ch2", {}) for d in js["days"]), "Morgenprognose fehlt"
    assert any("vorabend" in d["fc"].get("meteoswiss_icon_ch2", {}) for d in js["days"]), "Vorabendprognose fehlt"
    assert any(v is not None for v in js["recent"]["obs"])
    assert js["recent"]["cam"], "Webcam-Punkte fehlen"
    # Windy-Antwort: grösstes Bild wählen
    assert S.windy_image_url({"images": {"current": {"thumbnail": "t.jpg", "preview": "p.jpg"}}}) == "p.jpg"
    assert S.windy_image_url({}) == ""
    # JSON-Antworten kleiner Modelle (mit Kommentaren / Text drumherum)
    assert S.parse_json_answer('Hier: {"sonne": false, // keine\n "nebel_oder_hochnebel": true}') == {"sonne": False, "nebel_oder_hochnebel": True}
    assert S.parse_json_answer("kein json") == {}
    # Bildmodell-Kette: ohne Schlüssel keine Auswertung, kein Absturz
    for k in ("OLLAMA_MODEL", "GEMINI_API_KEY", "GITHUB_TOKEN", "ANTHROPIC_API_KEY"):
        setattr(C, k, "")
    assert S.classify_image(b"x", "image/jpeg") == {}
    # Upsert ohne Duplikate
    n = upsert(C.DATA / "obs_daily.csv", S.parse_smn_csv(fake_smn_csv(d0, 58, daily=True), S.PARAMS_DAY), ("time_utc",))
    assert n == 0
    return js


if __name__ == "__main__":
    if "--demo" in sys.argv:
        out = Path(sys.argv[sys.argv.index("--demo") + 1])
        with tempfile.TemporaryDirectory() as t:
            run(Path(t))
            out.mkdir(parents=True, exist_ok=True)
            (out / "data.json").write_text((Path(t) / "data" / "auswertung.json").read_text())
        print("Demo geschrieben:", out / "data.json")
    else:
        with tempfile.TemporaryDirectory() as t:
            js = run(Path(t))
        print("OK –", len(js["days"]), "Tage,", js["metrics"]["meteoswiss_icon_ch2"]["archiv"])
