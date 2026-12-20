# M1-Test auf dem Raspberry Pi 3

Ziel: herausfinden, welche mpv-Einstellungen auf dem Pi 3 flüssig laufen, und prüfen, ob Bild-
und Videowechsel ohne schwarze Lücken klappen. Dauer: etwa 30 Minuten.

## Voraussetzungen

- Raspberry Pi 3 (B oder B+) mit **Raspberry Pi OS Lite 64-Bit** (Bookworm), ohne Desktop
- Bildschirm an HDMI, eingeschaltet, bevor der Pi startet
- SSH-Zugang (alle Befehle unten laufen per SSH, der Bildschirm zeigt das Ergebnis)

## 1. Installieren

```bash
sudo apt update
sudo apt install -y git mpv ffmpeg python3-venv
git clone https://github.com/bsteinmann/PiCast-Mesh.git
cd PiCast-Mesh
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
```

Ist das Repo privat, fragt `git clone` nach Benutzername und Passwort. Als Passwort dient ein
Personal Access Token von GitHub (Settings → Developer settings → Tokens), nicht das Kontopasswort.

`pip install` kann auf dem Pi 3 einige Minuten dauern.

## 2. Diagnose: beste mpv-Einstellungen messen

```bash
picastd diag --quick
```

Das erzeugt einen Testclip (dauert auf dem Pi 3 etwa eine Minute) und spielt ihn mit zwei
Decodern auf dem Bildschirm ab. Läuft das durch, den vollständigen Test starten:

```bash
picastd diag
```

Er probiert zwei Clips (1080p und 720p), zwei Videoausgaben und vier Decoder, also 16 Durchläufe
zu je etwa 10 Sekunden. Am Ende steht eine Empfehlung im Terminal und der Bericht in
`picast-diag.json`.

**Bitte schick mir:** den Inhalt von `picast-diag.json` (`cat picast-diag.json`).

## 3. Demo: Wiedergabe mit Overlays

Einen Ordner mit Testmedien anlegen. Gut geeignet: 3–4 Bilder (JPG/PNG) und 1–2 kurze Videos
(H.264, höchstens 1080p mit 30 Bildern/s). Die Testclips aus Schritt 2 kannst du mitbenutzen:

```bash
mkdir -p ~/media
cp /run/user/$(id -u)/picast/clips/h264-720p30.mkv ~/media/
# eigene Bilder z. B. per scp nach ~/media kopieren
```

Für das Logo eine PNG-Datei mit transparentem Hintergrund nach `~/logo.png` kopieren.

Dann starten (die Werte für `--vo` und `--hwdec` aus der Empfehlung von Schritt 2 eintragen):

```bash
picastd demo ~/media --image-seconds 5 --logo ~/logo.png --clock \
    --ticker "PiCast Mesh Test – Laufschrift auf dem Raspberry Pi 3" \
    --vo gpu --hwdec v4l2m2m-copy --seconds 180 --report demo.json
```

Das Terminal zeigt jeden Wechsel mit der gemessenen Zeit bis zum ersten Bild. Nach 3 Minuten
endet die Demo von selbst (vorher abbrechen mit Strg+C).

**Bitte achte am Bildschirm auf:**

1. Schwarzes Aufblitzen zwischen zwei Inhalten: nie, manchmal, immer? Bei Bild → Video,
   Video → Bild oder Bild → Bild?
2. Ruckelt das Video?
3. Sitzt das Logo oben rechts, ist es scharf und die Transparenz korrekt?
4. Uhr und Datum oben links: lesbar, richtige Uhrzeit?
5. Laufschrift unten: flüssig oder ruckelig? Läuft sie vollständig durch, bevor sie neu beginnt?

**Bitte schick mir:** `cat demo.json` und deine Beobachtungen zu den fünf Punkten.

## Wenn etwas nicht klappt

- **Schwarzer Bildschirm oder Fehler beim Start:** Mit `--vo drm` statt `--vo gpu` probieren.
- **„cannot connect to mpv“ oder mpv beendet sich sofort:** Das mpv-Protokoll liegt unter
  `/run/user/$(id -u)/picast/mpv.log`. Bitte die letzten 40 Zeilen schicken:
  `tail -40 /run/user/$(id -u)/picast/mpv.log`
- **„permission denied“ auf `/dev/dri`:** `groups` muss `video` und `render` enthalten,
  sonst `sudo usermod -aG video,render $USER` und neu anmelden.
- **Ein anderes Programm belegt den Bildschirm** (z. B. ein Desktop): Der Test braucht Raspberry
  Pi OS **Lite** oder einen gestoppten Desktop (`sudo systemctl stop lightdm`).
