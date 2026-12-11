"""Einfache CSV-Ablage im Repository (monatliche Dateien, ohne Duplikate)."""
from __future__ import annotations

import csv
from pathlib import Path


def upsert(path: Path, rows: list[dict], key: tuple[str, ...]) -> int:
    """Fügt Zeilen hinzu bzw. ersetzt Zeilen mit gleichem Schlüssel. Gibt Anzahl neuer Zeilen zurück."""
    if not rows:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[tuple, dict] = {}
    fields = list(rows[0].keys())
    if path.exists():
        with path.open(newline="", encoding="utf-8") as f:
            rdr = csv.DictReader(f)
            for f_ in rdr.fieldnames or []:
                if f_ not in fields:
                    fields.append(f_)
            for r in rdr:
                existing[tuple(r[k] for k in key)] = r
    before = len(existing)
    for r in rows:
        for f_ in r:
            if f_ not in fields:
                fields.append(f_)
        existing[tuple(str(r[k]) for k in key)] = {k: r.get(k, "") for k in fields}
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for k in sorted(existing):
            w.writerow(existing[k])
    return len(existing) - before


def read_all(folder: Path, pattern: str = "*.csv") -> list[dict]:
    out = []
    for p in sorted(folder.glob(pattern)):
        with p.open(newline="", encoding="utf-8") as f:
            out.extend(csv.DictReader(f))
    return out


def by_month(rows: list[dict], field: str) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(str(r[field])[:7], []).append(r)
    return groups
