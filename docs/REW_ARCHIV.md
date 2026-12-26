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

## Abnahme vor Merge

Stand 27.12.2026, vorbereitet für 5.40 Beta 156 API 0.9.9. [Konventionen](REW_KONVENTIONEN.md), [API-Hilfe](https://roomeqwizard.com/betahelp/help/html/api.html), [Versionshinweise](https://www.roomeqwizard.com/beta.html) einschließlich Beta 157 und [Entwicklerforum](https://www.avnirvana.com/threads/rew-api-beta-releases.12981/page-31) geprüft. Für Beta 157 folgt daraus keine Profilfreigabe. Die Dateitests in test_rew_archiv.py simulieren keine REW-Antworten.

Offen bleibt die unabhängige Live-Prüfung mit bekannten künstlichen Impulsen unter den Projektregeln. In derselben ruhenden Sitzung eine importierbare Messreihe mit unterschiedlichem L und R, Prüfwerten für Phase, Fenster und EQ sowie einem übersprungenen Eintrag verwenden. Mit gleichen Optionen direkt und aus dem Archiv importieren. Beide JSON-Ausgaben byteweise vergleichen, zusätzlich Rohimpulse und Kurven gegen die bekannten Eingänge prüfen. Nach Beenden von REW den Offlineimport wiederholen. Vorher und nachher Version, doc.json, Messungsbestand, Signalweg, Einstellungen, Meldungen und Messdaten belegen. Getrennte Negativproben mit einer geänderten und einer verschwundenen eigenen Testmessung, unterbrochener Sicherung, geändertem Paket, erneutem Zielordner und falschem Indexhash durchführen. Bei Fehlschlag kein fertiges Archiv bzw. keine neue Ausgabe erwarten. Live-Beleg und unabhängige Prüfung vor Veröffentlichung erforderlich.
