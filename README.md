# Stimmt die Sonnenprognose für Einsiedeln?

Vergleicht jeden Tag die angesagten Sonnenstunden mehrerer Wettermodelle mit der
Messung der MeteoSchweiz-Station Einsiedeln und mit einer KI-Auswertung der Webcam.
Läuft vollständig gratis in GitHub (Actions + Pages), ohne eigenen Computer.

## Was passiert

| Wann (Ortszeit) | Was |
|---|---|
| jede Stunde | 10-Minuten-Messwerte der Station Einsiedeln (EIN) holen |
| 6, 7, 18, 19 Uhr | Prognosen speichern: MeteoSchweiz ICON-CH1/CH2, DWD ICON-D2, ECMWF (über Open-Meteo); optional meteoblue |
| 7–18 Uhr stündlich | Webcam-Bild holen, von einer KI beurteilen lassen (Sonne? Nebel? Bewölkung?) |
| jede Stunde | Auswertung neu rechnen → `docs/data.json` → Dashboard |

## Einrichten (ca. 10 Minuten)

1. Dieses Repository auf GitHub anlegen (öffentlich, damit GitHub Pages gratis ist).
2. **Settings → Pages**: Source „Deploy from a branch“, Branch `main`, Ordner `/docs`.
3. **Settings → Actions → General → Workflow permissions**: „Read and write permissions“.
4. **Actions → „Wetter sammeln und auswerten“ → Run workflow**, bei „Vergangene Tage nachladen“ `365` eintragen.
   Danach ist das Dashboard sofort mit einem Jahr Daten gefüllt.
5. Optional für die Webcam (**Settings → Secrets and variables → Actions → New secret**):
   - **Webcam, Variante A (einfachste):** `WINDY_KEY`: Gratis-Schlüssel von https://api.windy.com/keys
     (Produkt «Webcams API», Plan «Free»). Verlangt Windy eine Domain-Beschränkung, `<dein-name>.github.io` eintragen
     (hier: `chefskisscloud.github.io`) – das Skript schickt diese Adresse automatisch mit. Standardmässig wird die Webcam «Einsiedeln: Klosterplatz»
     (Windy-Nummer 1363622353) verwendet; eine andere Kamera mit `WINDY_WEBCAM_ID` wählen.
   - **Webcam, Variante B:** `WEBCAM_URL`: direkte Adresse eines Webcam-Bildes (JPG), siehe unten. Hat Vorrang vor Windy.
   - **KI-Auswertung der Webcam:** nichts zu tun – standardmässig wird **GitHub Models** verwendet
     (gratis, mit dem eingebauten GitHub-Schlüssel, Modell `openai/gpt-4.1-mini`).
     Weitere Möglichkeiten, die automatisch als Ersatz einspringen, wenn eine andere ausfällt:
     - `GEMINI_API_KEY` (Secret): Gratis-Schlüssel von aistudio.google.com. Hinweis: Im Gratis-Tarif darf Google
       die Anfragen zur Verbesserung seiner Produkte verwenden.
     - `OLLAMA_MODEL` (Variable, z.B. `qwen2.5vl:3b`): offenes Modell direkt im Runner, ganz ohne fremde API, aber langsam.
     - `ANTHROPIC_API_KEY` (Secret): Claude, kostet wenig, am genauesten.
     Reihenfolge: Ollama → Gemini → GitHub Models → Claude.
   - `METEOBLUE_KEY`: optional, falls du einen meteoblue-API-Schlüssel hast

Das Dashboard ist dann unter `https://<dein-name>.github.io/<repo>/` erreichbar.

### Webcam-URL finden
Auf einsiedeln.ch/webcam mit der rechten Maustaste auf das Webcam-Bild → „Bildadresse kopieren“.
Endet die Adresse auf `.jpg`/`.jpeg`/`.png`, passt sie. Bei Panorama-Anbietern (Roundshot, Panomax)
gibt es meist eine „neuestes Bild“-Adresse. Bitte kurz klären, ob das Archivieren der Bilder erlaubt ist –
das Projekt speichert nur verkleinerte Bilder der letzten 30 Tage.

## Lokal ausprobieren
```
pip install -r requirements.txt
python -m tests.test_pipeline          # Test mit künstlichen Daten, ohne Internet
python -m wetter.backfill --days 60
python -m wetter.collect --force
python -m wetter.evaluate
python -m http.server -d docs          # Dashboard auf http://localhost:8000
```

## Begriffe
- **Morgen**: Prognose, die am selben Tag zwischen 4 und 9 Uhr ausgegeben wurde (wie die SRF-/meteoblue-Prognose am Morgen)
- **Vorabend**: Prognose vom Vortag, 16–21 Uhr
- **Archiv**: nachträglich geladene Kurzfristprognosen (Open-Meteo Historical Forecast API, wenige Stunden Vorlauf) – eher zu gut, weil sehr kurzfristig
- **sonnig**: mindestens 3 gemessene Sonnenstunden (einstellbar in `wetter/config.py`)
- **falsch sonnig**: sonnig angesagt, aber weniger als 1 Stunde Sonne gemessen

Gezählt werden die Sonnenstunden zwischen 5 und 20 Uhr.

## Quellen
- MeteoSchweiz Open Data, SwissMetNet-Station Einsiedeln (EIN) – data.geo.admin.ch
- Open-Meteo.com (CC BY 4.0) – Modelle von MeteoSchweiz, DWD, ECMWF
- Webcam: einsiedeln.ch, über Windy Webcams (windy.com)

SRF Meteo bietet keine offene Schnittstelle und wird darum nicht automatisch abgefragt.

## Bildmodell auf dem eigenen Rechner
Wer Ollama auf einem eigenen, dauernd laufenden Rechner hat, kann das Skript dort laufen lassen
(z.B. Windows-Aufgabenplanung, stündlich): `OLLAMA_MODEL=qwen2.5vl:7b python -m wetter.collect`,
danach `python -m wetter.evaluate` und die Ordner `data` und `docs` committen. Mit Grafikkarte
sind auch grössere, genauere Modelle möglich. Die GitHub-Variante braucht dagegen keinen eigenen Rechner.
