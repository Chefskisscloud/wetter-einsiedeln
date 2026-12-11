"""Einmalig: füllt die letzten Monate auf, damit das Dashboard sofort Aussagen machen kann.

    python -m wetter.backfill            # letzte 365 Tage
    python -m wetter.backfill --days 120

Quelle der Prognosen: Open-Meteo «Historical Forecast API». Sie setzt jeweils die ersten
Stunden jedes Modelllaufs zusammen – das entspricht ungefähr einer Prognose vom selben
Morgen (Vorlauf wenige Stunden), nicht einer Prognose vom Vortag.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta

from . import config as C
from . import sources as S
from .store import by_month, upsert


def main():
    days = 365
    if "--days" in sys.argv:
        days = int(sys.argv[sys.argv.index("--days") + 1])
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=days)

    obs = S.fetch_obs_daily(historical=True)
    obs = [r for r in obs if r["time_utc"][:10] >= start.isoformat()]
    print("Tageswerte:", upsert(C.DATA / "obs_daily.csv", obs, ("time_utc",)))

    d = start
    while d <= end:
        e = min(d + timedelta(days=30), end)
        try:
            rows = S.fetch_archive_forecasts(d.isoformat(), e.isoformat())
            rows = [r for r in rows if 5 <= int(r["target"][11:13]) <= 19]
            n = 0
            for month, rs in by_month(rows, "target").items():
                n += upsert(C.DATA / "archive_fc" / f"{month}.csv", rs, ("model", "target"))
            print(f"Archivprognosen {d} bis {e}: {n} Zeilen")
        except Exception as ex:
            print(f"Archivprognosen {d} bis {e}: FEHLER {ex}")
        d = e + timedelta(days=1)


if __name__ == "__main__":
    main()
