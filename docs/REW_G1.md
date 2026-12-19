# REW-Zugriffe in G1 (#233)

Der Architekturtest erlaubt eine HTTP-Sendestelle in rew_client.py.
Auch die Portsuche, das Warten auf REW, die Werkzeugerkennung und die
Wiederherstellung gesicherter Einstellungen laufen ?ber diese Stelle.
Der Transport bleibt lokal, ignoriert Umgebungsproxys und folgt keinen
Weiterleitungen.

| Stufe | Zulässiger Weg |
| --- | --- |
| L | `ReadOnlyRewClient` oder lesender Workspace. Der Versionsabruf ermittelt den Werkzeugstand. Alle übrigen GETs verlangen eine passende Profilkennung. |
| S1 | Import und belegte Ableitungen im Workspace. Die Notes-Ausnahme verlangt genau eine neue UUID seit Beginn des Schritts, erlaubt einmalig Titel und Notes und prüft sie durch Rücklesen. |
| S2 | Eigene Messungen und gesicherte Einstellungen des Workspace. Bei der Messkampagne muss vor dem Benennen genau eine neue UUID hinzukommen. Verwerfen ist nur für eine benannte Messung dieses Laufs möglich. |
| S3 | Gesperrt. G1 erteilt keine Freigabe für Schallerzeugung. |

Für jeden Schreibversuch prüfen die Fachmodule den Bestand oder die
Sicherung. Der Transport verbraucht eine einmalige Freigabe und prüft
Methode, Pfad, Befehl, Profil und laufende Version. Ein ungebundener
Transport besitzt keine Schreibrechte. Messungen werden per UUID
adressiert. Bei Prozessen enthält der Auftrag nur `measurementUUIDs`.
Der Ergebnisindex der REW-Antwort dient der zusätzlichen Kontrolle
der über die UUID-Differenz erkannten neuen Messung.

## Vor dem Livebetrieb

Im mitgelieferten Profil für REW 5.40 Beta 154 fehlen unter anderem
Kennungen für Messungsliste, Einzelmessung, IR-Fenster, Impulsantwort,
Frequenzgang mit `smoothing=None`, Messkette und das Rücklesen von
Einstellungen. Damit sind unter anderem Kampagne, Notes und Import
bis zum unabhängigen Profilabgleich eingeschränkt. Ein erfolgreicher
Porttest bestätigt nur die Erreichbarkeit. Für GETs mit UUID hat
`path:GET /measurements/{uuid}/…` Vorrang vor der allgemeinen
`{id}`-Kennung. Abfrageparameter gehören zur Kennung.

Die Tests verwenden synthetische Daten und simulierte Antworten.
G1 setzt keine Profilfunktion auf `belegt`. Die Sperren gelten für die
vorgesehenen Aufrufwege innerhalb von Spatial. Sie verhindern keine
Zugriffe anderer lokaler Programme. Zwischen Bestandsabfrage und
Schreiben kann sich REW ändern. Die weitergehende Bestandssicherung
und Wiederherstellung gehören zu G2.
