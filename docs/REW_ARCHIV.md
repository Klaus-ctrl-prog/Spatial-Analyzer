# REW-Archiv-1 · vollständige Antwortdaten

```powershell
python -m spatial_analyzer archive-rew session_manifest.json Block01
python -m spatial_analyzer import-rew Block01 offline.json --archiv-sha256 <SHA256>
```

Den Platzhalter durch die separat gesicherte Prüfsumme von Archiv.json ersetzen. Jeder Durchgang braucht einen **neuen Ordner**. Der zweite Befehl funktioniert bei beendetem REW. Raum, Mikrofon, Koordinaten, Geometrie und ABA-Zustand wie beim Direktimport angeben. Ziel der Auswertung außerhalb des Archivs wählen. Das Archiv kann private Namen, Notizen und Geräteangaben enthalten. Nur lokal aufbewahren.

## Was „gesichert“ bedeutet

Der erste Befehl hält die gemeinsame REW-Sperre. Alle Abrufe gehen über den GET-Client und das Werkzeugprofil. Er vergleicht die Schnittstelle mit dem Profil und den Zustand vor und nach der Sicherung. Bei konkurrierender Bedienung die Sicherung verwerfen. Das API liefert keinen atomaren Schnappschuss. Eine zwischen zwei Abrufen zurückgenommene Änderung oder ein Eingriff nach der letzten Kontrolle kann unerkannt bleiben.

Der Index erscheint nach vollständigem Rücklesen und zwei identischen Durchläufen. Jeder abgeschlossene Eintrag muss eine eindeutige UUID und den erwarteten Titel besitzen. Ausgelassene Einträge bleiben im Originalmanifest erhalten. Vorhandene IR-Fingerabdrücke und Messdaten werden geprüft. Bei Abbruch bleiben Teildateien im neuen Ordner. Nur Archiv.json mit passender externer SHA-256, passendem Inhalt und fertig=true gilt. Die Prüfsumme ist kein Herkunftsnachweis. Ein fehlender Integritätsnachweis des Manifests bleibt auch beim Import fehlend.

* Manifest.json, optional Nachweis.json und Version.json enthalten die unveränderten Originale. Der Index enthält den ursprünglichen Manifestnamen, SHA-256 der Dateien, Stand, GET-Suffixe und die Zuordnung daten von UUID zum SHA-256 des Pakets.
* Jede Datei <SHA-256>.json enthält ort und kanal aus dem Manifest. Die Felder meta, fr, ir, ir_roh, windows, filters und equaliser enthalten die unverändert eingebetteten JSON-Antwortkörper. Unter GET /measurements/{uuid} sind dies die Messung selbst, /frequency-response?smoothing=None ohne ppo, /impulse-response?normalised=true sowie ?normalised=false, /ir-windows, /filters und /equaliser. Leere Filterplätze bleiben erhalten. Version über GET /version. Bestand, Meldungen, Einstellungen, Befehlslisten und GET /doc.json dienen der Gegenkontrolle.
* Die Messkurve ist der von REW gelieferte gefensterte lineare SPL-Frequenzgang mit Phase. Das Archiv verändert Pegel, Fenster und Raster nicht. Für die Übernahme gelten die üblichen Importprüfungen einschließlich Startfrequenz, Kalibrierung, Fenster und Zeitbasis. Eine gemessene Kurve wird nicht durch die Filterliste korrigiert. Ein Filtereintrag belegt keine hörbare Anwendung.
* Der Import prüft vor der Auswahl alle Pakete. Er nutzt die reguläre Auswertung mit dem normierten Impuls. Der Rohimpuls bleibt als zusätzlicher Beleg erhalten. Die Datei ersetzt weder eine .mdat-Sicherung noch einen Mess- oder Exportnachweis.

## Live-Abnahme

27.12.2026 · REW 5.40 Beta 156 API 0.9.9, eigene leere Instanz, Code a3325655. 18 künstliche Impulsantworten (drei Orte, L und R, drei Durchgänge) über die API eingelesen, Fenster gesetzt, in zwölf Messungen ein PK-Filter. Kein Ton, keine echte Messung. [Beleg](belege/rew_archiv_b156_20261227.json)

* Direktimport, Import aus dem Archiv und Import nach dem Beenden von REW ergeben bytegleiche Dateien.
* Alle 18 Rohimpulse exakt gleich float32(Eingang) × 100. REW füllt die 288000 Werte mit Nullen auf 524288 auf.
* Frequenzgang von 30 bis 160 Hz gegen die eigene FFT des Eingangs, konstanter Pegelversatz, Spanne höchstens 0,013 dB.
* Einstellungen, Messdaten und Meldungen vor und nach der Sicherung gleich.
* Abgelehnt ohne fertiges Archiv bzw. ohne Ausgabe · vorhandener Zielordner, falsche Indexprüfsumme, ein verändertes Byte im Paket, geändertes Manifest, abgebrochener Prozess, Filteränderung und gelöschte Messung zwischen beiden Durchläufen.
* Dauer rund 17 s und 37 MB für sechs Messungen zu je 6 s.

Nicht geprüft sind eine echte UMIK-Messung und Beta 157. Hintergrund in [Konventionen](REW_KONVENTIONEN.md) und [API-Hilfe](https://roomeqwizard.com/betahelp/help/html/api.html). Die Dateitests in test_rew_archiv.py simulieren keine REW-Antworten.
