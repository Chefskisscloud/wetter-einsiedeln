"""Vergleicht Prognosen mit Messwerten und Webcam und schreibt docs/data.json fürs Dashboard."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import config as C
from .store import read_all

TZ = ZoneInfo(C.TZ)
LEADS = ("morgen", "vorabend", "archiv")
DAY_HOURS = range(5, 20)  # 05:00–19:59 Ortszeit (enthält im ganzen Jahr die Sonnenstunden fast vollständig)


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def local_of(utc_str):
    return datetime.fromisoformat(utc_str).replace(tzinfo=timezone.utc).astimezone(TZ)


def observed():
    """Gemessene Sonnenstunden pro Tag (+ stündlich für die letzten Tage)."""
    days = {}
    for r in read_all(C.DATA, "obs_daily.csv"):
        s = fnum(r.get("sun_min"))
        if s is not None:
            days[r["time_utc"][:10]] = {"sun": s / 60, "precip": fnum(r.get("precip")), "temp": fnum(r.get("temp"))}
    tenmin = defaultdict(list)
    hourly = defaultdict(float)
    for r in read_all(C.DATA / "obs10"):
        s = fnum(r.get("sun_min"))
        if s is None:
            continue
        loc = local_of(r["time_utc"])
        tenmin[loc.date().isoformat()].append((s, fnum(r.get("precip")) or 0, fnum(r.get("temp"))))
        hourly[loc.strftime("%Y-%m-%dT%H")] += s
    for d, vals in tenmin.items():
        if len(vals) >= 130 or d not in days:  # Tag (fast) vollständig
            temps = [v[2] for v in vals if v[2] is not None]
            days[d] = {"sun": sum(v[0] for v in vals) / 60, "precip": sum(v[1] for v in vals),
                       "temp": sum(temps) / len(temps) if temps else None, "partial": len(vals) < 130}
    return days, hourly


def forecasts():
    """Prognostizierte Sonnenstunden pro Tag, je Modell und Vorlauf."""
    out = defaultdict(lambda: defaultdict(dict))   # out[date][model][lead] = Stunden
    hourly = defaultdict(dict)                     # hourly[model][YYYY-MM-DDTHH] = Minuten (Morgenprognose)
    # gesammelte Prognosen: (issued, model, date) -> {stunde: minuten}
    runs = defaultdict(dict)
    for r in read_all(C.DATA / "forecasts"):
        s = fnum(r.get("sun_min"))
        if s is None:
            continue
        h = int(r["target"][11:13])
        if h in DAY_HOURS:
            runs[(r["issued"], r["model"], r["target"][:10])][h] = s
    best = {}
    for (issued, model, day), hrs in runs.items():
        if len(hrs) < len(DAY_HOURS):
            continue
        it = datetime.fromisoformat(issued)
        lead = None
        if it.date().isoformat() == day and C.MORNING_WINDOW[0] <= it.hour < C.MORNING_WINDOW[1]:
            lead = "morgen"
        elif (it.date() + timedelta(days=1)).isoformat() == day and C.EVENING_WINDOW[0] <= it.hour < C.EVENING_WINDOW[1]:
            lead = "vorabend"
        if not lead:
            continue
        k = (day, model, lead)
        if k not in best or issued > best[k][0]:   # jeweils die späteste Ausgabe im Fenster
            best[k] = (issued, hrs)
    for (day, model, lead), (_, hrs) in best.items():
        out[day][model][lead] = sum(hrs.values()) / 60
        if lead == "morgen":
            for h, m in hrs.items():
                hourly[model][f"{day}T{h:02d}"] = m
    # Archiv (Kurzfrist-Prognosen)
    arch = defaultdict(dict)
    for r in read_all(C.DATA / "archive_fc"):
        s = fnum(r.get("sun_min"))
        if s is not None and int(r["target"][11:13]) in DAY_HOURS:
            arch[(r["model"], r["target"][:10])][int(r["target"][11:13])] = s
    for (model, day), hrs in arch.items():
        if len(hrs) == len(DAY_HOURS):
            out[day][model]["archiv"] = sum(hrs.values()) / 60
    return out, hourly


def webcam():
    days = defaultdict(lambda: {"n": 0, "sun": 0, "fog": 0, "snow": 0, "rain": 0})
    points = []
    truthy = lambda v: str(v).strip().lower() in ("true", "1", "ja", "yes")
    for r in read_all(C.DATA / "webcam"):
        if not truthy(r.get("bild_ok")) or truthy(r.get("nacht")):
            continue
        d = days[r["time_local"][:10]]
        d["n"] += 1
        d["sun"] += truthy(r.get("sonne"))
        d["fog"] += truthy(r.get("nebel_oder_hochnebel"))
        d["snow"] += r.get("niederschlag") == "schnee"
        d["rain"] += r.get("niederschlag") == "regen"
        points.append({"t": r["time_local"], "sonne": truthy(r.get("sonne")), "nebel": truthy(r.get("nebel_oder_hochnebel")),
                       "blau": fnum(r.get("blauer_himmel_anteil")), "okta": fnum(r.get("bewoelkung_achtel")),
                       "thumb": r.get("thumb", ""), "txt": r.get("kommentar", "")})
    return days, points


def metrics(rows, model, lead):
    pairs = [(d["fc"][model][lead], d["obs"]) for d in rows
             if d.get("obs") is not None and lead in d["fc"].get(model, {})]
    if not pairs:
        return None
    err = [f - o for f, o in pairs]
    hit = sum((f >= C.SUNNY_HOURS) == (o >= C.SUNNY_HOURS) for f, o in pairs)
    false_sun = sum(f >= C.SUNNY_HOURS and o < 1 for f, o in pairs)
    missed_sun = sum(f < 1 and o >= C.SUNNY_HOURS for f, o in pairs)
    return {"n": len(pairs), "mae": sum(map(abs, err)) / len(err), "bias": sum(err) / len(err),
            "treffer": hit / len(pairs), "falsch_sonnig": false_sun, "sonne_verpasst": missed_sun}


def build():
    obs_days, obs_hourly = observed()
    fc_days, fc_hourly = forecasts()
    cam_days, cam_points = webcam()
    dates = sorted(set(obs_days) | set(fc_days) | set(cam_days))
    rows = []
    for d in dates:
        o = obs_days.get(d, {})
        c = cam_days.get(d)
        rows.append({
            "date": d, "obs": None if o.get("partial") else o.get("sun"), "obs_partial": o.get("sun") if o.get("partial") else None,
            "precip": o.get("precip"), "temp": o.get("temp"),
            "fc": {m: {k: round(v, 2) for k, v in leads.items()} for m, leads in fc_days.get(d, {}).items()},
            "cam": None if not c else {"n": c["n"], "sun": c["sun"] / c["n"], "fog": c["fog"] / c["n"],
                                       "snow": c["snow"] / c["n"], "rain": c["rain"] / c["n"]},
        })
    models = {m: C.MODELS.get(m, m) for d in rows for m in d["fc"]}
    met = {m: {l: metrics(rows, m, l) for l in LEADS} for m in models}
    # grösste Fehlprognosen ("Sonne angesagt, grau geblieben")
    misses = []
    for d in rows:
        if d["obs"] is None:
            continue
        for lead in LEADS:
            vals = [(m, v[lead]) for m, v in d["fc"].items() if lead in v]
            ms = [x for x in vals if x[0].startswith("meteoswiss")]
            vals = ms or vals   # MeteoSchweiz-Modelle bevorzugen (andere Modelle sind hier systematisch zu sonnig)
            if not vals:
                continue
            mean = sum(v for _, v in vals) / len(vals)
            if mean - d["obs"] >= 2.5:
                misses.append({"date": d["date"], "lead": lead, "fc_mean": round(mean, 2), "obs": round(d["obs"], 2),
                               "fog": d["cam"]["fog"] if d["cam"] else None})
                break
    misses.sort(key=lambda x: x["obs"] - x["fc_mean"])
    # stündlicher Verlauf der letzten 3 Tage
    now = datetime.now(TZ)
    keys = [(now - timedelta(hours=i)).strftime("%Y-%m-%dT%H") for i in range(72, -1, -1)]
    recent = {"hours": keys, "obs": [round(obs_hourly[k], 1) if k in obs_hourly else None for k in keys],
              "fc": {m: [hv.get(k) for k in keys] for m, hv in fc_hourly.items()},
              "cam": [p for p in cam_points if p["t"][:13] >= keys[0]]}
    out = {"updated": now.strftime("%Y-%m-%d %H:%M"), "station": "Einsiedeln (MeteoSchweiz EIN, 910 m)",
           "sunny_hours": C.SUNNY_HOURS, "models": models, "days": rows, "metrics": met,
           "misses": misses[:25], "recent": recent, "cam_latest": cam_points[-1] if cam_points else None}
    C.DATA.mkdir(exist_ok=True)
    (C.DATA / "auswertung.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"data.json: {len(rows)} Tage, {len(models)} Modelle, {len(misses)} Fehlprognosen")


if __name__ == "__main__":
    build()
