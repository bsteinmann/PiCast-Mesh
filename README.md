# PiCast Mesh

Digital Signage für Raspberry Pi ohne zentralen Server. Jeder Player ist vollständig, hat eine
eigene Web-Oberfläche und gleicht sich mit den anderen Playern im Mesh ab. Jede Oberfläche
verwaltet das ganze Mesh, es fühlt sich an wie Server und Clients.

> **Status: Meilenstein M1 (Pre-Alpha).** Wiedergabe-Prototyp mit Logo, Uhr und Laufschrift,
> noch ohne Web-UI und Mesh. Test auf echter Hardware: [docs/M1-TEST.md](docs/M1-TEST.md).

## Ziele für v1.0

- Bild und Video im Vollbild auf Raspberry Pi 3, 4 und 5 (1080p überall, 4K mit HEVC auf Pi 4/5)
- Overlays: Laufschrift/RSS, Uhr/Datum/Wetter, Logo, Live-Werte aus Home Assistant
- Pro Content: Start- und Ablaufdatum, Wochentage, Uhrzeitfenster, Lautstärke
- Display-Zeitplan pro Player (HDMI-CEC oder Blanking)
- Mesh ohne Server: gemeinsamer Medien-Pool, Playlists pro Gruppe, Konfiguration aller Player aus
  einer Oberfläche, Mesh-Name `picast.local` mit Failover
- Eigene Home-Assistant-Integration (separates Repo)
- Auslieferung als fertiges Image und als Installationsskript

## Aufbau

```text
picast/
├── api/          REST-API (FastAPI)
├── core/         Datenbank, Hybrid Logical Clock, Einstellungen
├── scheduler/    Zeitplan-Regeln, Abspiel-Logik
├── player/       mpv-Steuerung, Hardware-Profile, Display-Steuerung
├── overlay/      Overlays in mpv
├── mesh/         Erkennung, Sync, Mesh-Name
└── media/        Upload-Prüfung, Thumbnails
mpv-scripts/      Lua-Skripte für mpv (Laufschrift)
web/              Web-UI (kommt in M2)
system/           systemd-Unit, sudoers
docs/             Architekturentscheidungen
```

## Ausprobieren (M1)

```bash
picastd diag             # beste mpv-Einstellungen auf diesem Pi messen
picastd demo ~/media --logo logo.png --clock --ticker "Hallo"
```

## Entwicklung

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check . && mypy
```

Python 3.11 oder neuer. Raspberry Pi OS Bookworm liefert 3.11.

## Lizenz

GPL-3.0-or-later, siehe [LICENSE](LICENSE).
