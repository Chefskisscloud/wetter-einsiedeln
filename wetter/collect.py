"""Läuft stündlich (GitHub Action). Sammelt Prognosen, Messwerte und Webcam-Auswertung.

    python -m wetter.collect          # normaler Lauf
    python -m wetter.collect --force  # Prognosen auch ausserhalb der Ausgabezeiten holen
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import config as C
from . import sources as S
from .store import by_month, upsert

TZ = ZoneInfo(C.TZ)
FORECAST_HOURS = {6, 7, 18, 19}   # Ortszeit: Morgen- und Abendprognose festhalten (doppelt, falls ein Lauf ausfällt)
WEBCAM_HOURS = range(7, 19)       # Ortszeit: tagsüber
KEEP_THUMBS_DAYS = 30


def collect_forecasts(now):
    rows = S.fetch_forecasts(now)
    local = now.astimezone(TZ)
    keep_until = (local + timedelta(days=2)).date().isoformat()
    # nur Tagesstunden der nächsten 2 Tage speichern (hält das Repository klein)
    rows = [r for r in rows if r["target"][:10] <= keep_until and 5 <= int(r["target"][11:13]) <= 19]
    n = 0
    for month, rs in by_month(rows, "issued").items():
        n += upsert(C.DATA / "forecasts" / f"{month}.csv", rs, ("issued", "model", "target"))
    print(f"Prognosen: {n} neue Zeilen")


def collect_obs():
    rows = S.fetch_obs_10min()
    n = 0
    for month, rs in by_month(rows, "time_utc").items():
        n += upsert(C.DATA / "obs10" / f"{month}.csv", rs, ("time_utc",))
    print(f"Messwerte (10 min): {n} neue Zeilen")


def collect_obs_daily():
    rows = S.fetch_obs_daily()
    n = upsert(C.DATA / "obs_daily.csv", rows, ("time_utc",))
    print(f"Messwerte (Tag): {n} neue Zeilen")


def collect_webcam(now):
    got = S.fetch_webcam()
    if not got:
        print("Webcam: weder WEBCAM_URL noch WINDY_KEY gesetzt, übersprungen")
        return
    img, ctype = got
    local = now.astimezone(TZ)
    stamp = local.strftime("%Y-%m-%dT%H:%M")
    rel = f"docs/webcam/{local:%Y-%m-%d_%H%M}.jpg"
    try:  # kleines Vorschaubild für das Dashboard
        from PIL import Image
        import io
        im = Image.open(io.BytesIO(img)).convert("RGB")
        im.thumbnail((640, 640))
        (C.ROOT / rel).parent.mkdir(parents=True, exist_ok=True)
        im.save(C.ROOT / rel, "JPEG", quality=70)
    except Exception as e:
        print("Vorschaubild:", e)
        rel = ""
    res = S.classify_image(img, ctype)
    # Plausibilität: kleine Modelle liefern manchmal Werte ausserhalb des erlaubten Bereichs
    for k, hi in (("bewoelkung_achtel", 8), ("blauer_himmel_anteil", 100)):
        try:
            v = float(res.get(k, ""))
            res[k] = v if 0 <= v <= hi else ""
        except (TypeError, ValueError):
            res[k] = ""
    row = {"time_local": stamp, "thumb": rel.replace("docs/", ""), **{k: res.get(k, "") for k in (
        "bild_ok", "nacht", "sonne", "blauer_himmel_anteil", "bewoelkung_achtel",
        "nebel_oder_hochnebel", "niederschlag", "sichtweite", "kommentar", "modell")}}
    upsert(C.DATA / "webcam" / f"{stamp[:7]}.csv", [row], ("time_local",))
    print("Webcam:", row)
    # alte Vorschaubilder löschen
    cutoff = (local - timedelta(days=KEEP_THUMBS_DAYS)).strftime("%Y-%m-%d")
    for p in (C.DOCS / "webcam").glob("*.jpg"):
        if p.name[:10] < cutoff:
            p.unlink()


def main():
    now = datetime.now(timezone.utc)
    local = now.astimezone(TZ)
    force = "--force" in sys.argv
    steps = [("Messwerte", collect_obs)]
    if force or local.hour in FORECAST_HOURS:
        steps.append(("Prognosen", lambda: collect_forecasts(now)))
    if force or local.hour == 6:
        steps.append(("Tageswerte", collect_obs_daily))
    if local.hour in WEBCAM_HOURS:
        steps.append(("Webcam", lambda: collect_webcam(now)))
    failed = 0
    for name, fn in steps:
        try:
            fn()
        except Exception as e:  # ein Fehler soll die anderen Schritte nicht stoppen
            failed += 1
            print(f"FEHLER {name}: {e}")
    sys.exit(1 if failed == len(steps) else 0)


if __name__ == "__main__":
    main()
