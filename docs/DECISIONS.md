# Architekturentscheidungen

Entscheidungen, bei denen das Gerüst von der ersten Fassung der Spezifikation abweicht oder sie
konkretisiert.

## Sync-Cursor ist eine lokale Folgenummer, kein HLC

`GET /mesh/v1/changes?since=<seq>` fragt nach der Änderungsnummer *des befragten Peers*. Mit einem
HLC als Cursor würde ein Player Änderungen verpassen, die der Peer erst später von einem dritten
Player bekommen hat, deren HLC aber älter ist als der Cursor. Die Tabelle `changes` in
`picast/core/db.py` führt deshalb pro Datenbank eine fortlaufende Nummer. Der HLC entscheidet nur
noch, welcher Wert gewinnt.

## Eine generische Record-Tabelle statt einer Tabelle pro Entität

Synchronisierte Entitäten liegen in `records(kind, id, hlc, origin, deleted, data)` mit JSON als
Nutzdaten. Das hält das Sync-Protokoll für alle Typen gleich. Die Struktur der Nutzdaten prüfen
Pydantic-Modelle an der API-Grenze. Abfragen über Felder gehen über SQLite-JSON-Funktionen oder
den Speicher im Prozess, bei 4–20 Playern und einigen hundert Contents ist das unkritisch.

## Konfiguration pro Einstellung, nicht pro Datensatz

Die Soll-Konfiguration eines Players (`config_fields`) wird pro Einstellung nach HLC aufgelöst.
So überschreiben sich zwei Bearbeiter nicht, die verschiedene Einstellungen desselben Players
ändern.

## Migrationen über `PRAGMA user_version`

Statt Alembic: Die Migrationsliste `MIGRATIONS` in `picast/core/db.py` läuft in einer Transaktion
und setzt `user_version`. Alembic würde SQLAlchemy mitbringen, das auf einem Pi 3 unnötig
Speicher und Startzeit kostet. Das Backup der Datenbank vor jedem Update bleibt wie geplant.

## mpv-`hwdec`-Werte sind Platzhalter

`picast/player/hwprofile.py` setzt für Pi 3 `v4l2m2m-copy` und für Pi 4/5 `auto-safe`. Die
endgültigen Werte werden in Meilenstein M1 auf echter Hardware gemessen und fest eingetragen.

## HTTP zunächst ohne TLS

Das Gerüst startet auf Port 8080 ohne TLS. HTTPS mit selbst signiertem Zertifikat auf Port 443
und der Login folgen mit der Web-UI in M2.
