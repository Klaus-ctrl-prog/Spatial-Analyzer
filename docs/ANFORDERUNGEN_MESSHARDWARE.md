# Anforderungen an Mess-Hardware (technologieoffen)

Status: Anforderungsabschnitt, keine Hardware-Festlegung, keine Implementierung
daraus abgeleitet. Gilt ab Datum der Aufnahme (2026-12-04); bis zur Heimmessung
(April 2027) gilt weiterhin der Feature-Freeze.

## Grundsatz

Der Analyzer-Kern setzt kein bestimmtes Gerät voraus. Geräte (z. B. UMIK-X)
sind Adapter, nicht Fundament. Der Kern wertet beschriebene Eigenschaften aus.

## Stufen

**Stufe 1 - Einzelmikrofon, sequenziell (Ist-Stand, UMIK-1 / REW)**
- Ein Mikrofon, mehrere Positionen nacheinander, gleicher Stimulus.
- Gültig für Pegel und Frequenzgang. Phase/Laufzeit zwischen Positionen nur
  mit Timing-Referenz (siehe TIMING_REF_MESSUNG.md).

**Stufe 2 - synchronisierte Mehrkanalmessung (z. B. UMIK-X)**
- Mehrere Mikrofonkanäle gleichzeitig über ein gemeinsames Mehrkanalsystem.
- Gemeinsame Sample-Clock und dokumentierte Kanalzuordnung.
- Separate Referenzierung des Wiedergabestimulus: akustische oder elektrische
  Timing-Referenz, sofern die Hardware dies ermöglicht.
- Individuelle Kanal- und Mikrofonkalibrierung sowie Prüfung der relativen
  Laufzeit und Phase.
- Kalibrierzustand, Mikrofonpositionen, Kanalzuordnung und Unsicherheiten
  werden mit den Messdaten gespeichert.

**Stufe 3 - offene Forschungsarchitektur**
- Unterstützung beliebiger synchronisierter Mehrkanalinterfaces.
- Geräteadapter liefern Messdaten sowie beschriebene Synchronisations- und
  Kalibriereigenschaften.
- Der Kern wertet diese Eigenschaften aus, ohne ein bestimmtes Gerät
  vorauszusetzen.
- Fehlende oder nicht nachgewiesene Synchronität wird explizit ausgewiesen;
  sie darf nicht stillschweigend angenommen werden (fail-closed).

## Konsequenz für das Datenmodell

Drei Eigenschaften werden getrennt geführt:

| Eigenschaft | Bedeutung |
|---|---|
| `channel_synchronization` | Synchronität der Aufnahmekanäle untereinander |
| `stimulus_time_reference` | Zeitbezug zum abgespielten Messsignal |
| `calibration_status` | Nachweis und Qualität der Kanal-/Mikrofonkalibrierung |

Begründung: Ein Gerät kann intern synchronisierte Kanäle haben, ohne eine
elektrische Referenz zum Wiedergabesignal bereitzustellen. Ein gemeinsamer
Schalter "synchron" wäre ein Architekturfehler.

Wertebereich je Eigenschaft (Vorschlag, bei Umsetzung zu bestätigen):
`nachgewiesen` / `behauptet` / `unbekannt` / `nicht vorhanden`, jeweils mit
Quelle und Unsicherheit. Nur `nachgewiesen` darf Phase-/Laufzeitaussagen
freischalten; alles andere blockiert oder wird als Hinweis ausgewiesen.

## Nicht-Ziele

- Keine Hardwarekauf-Empfehlung, keine Festlegung auf UMIK-X.
- Keine Codeänderung vor der Heimmessung (April 2027) und ohne ausdrücklichen
  Auftrag.
