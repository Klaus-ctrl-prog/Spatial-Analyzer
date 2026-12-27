# Spatial Analyzer

### [Quellcode herunterladen](https://github.com/Klaus-ctrl-prog/Spatial-Analyzer/archive/refs/heads/main.zip) · Python ab 3.12

Nutze im entpackten Projektordner eine virtuelle Umgebung und installiere mit `python -m pip install .`. Eine fertige App gibt es bisher nicht.

[English](README.en.md) · [Handbuch und bisherige Prüfungen](HANDBUCH.md) · [Spezifikation](docs/SPECIFICATION.md)

Wie unterschiedlich klingt der Bass an verschiedenen Plätzen? Spatial Analyzer vergleicht REW-Messungen im Raum und zeigt, wo eine Korrektur helfen oder schaden könnte.

Unabhängiges Projekt ohne Verbindung zu Room EQ Wizard (REW).

## Grenzen

Ein Ergebnis für einen Platz gilt nicht automatisch für den ganzen Raum. Fehlende Kalibrierung oder unklarer Zeitbezug können die Auswertung einschränken. Eine Empfehlung ist keine Freigabe für das Gerät.

## Start in drei Schritten

1. Entpacke den Quellcode und öffne im Ordner mit `pyproject.toml` ein Terminal. Verwende Python ab 3.12 in einer eigenen virtuellen Umgebung.
2. Installiere die lokale Version mit `python -m pip install .`
3. Öffne die Befehlsübersicht mit `python -m spatial_analyzer --help`. Das startet keine Messung. Die genauen Eingabedaten und Optionen stehen im [Handbuch](HANDBUCH.md).

## Prüfstand

Die Befehlsübersicht wurde offline geöffnet. Der Archivimport wurde mit künstlichen Messungen aus REW geprüft. Eine komplette Sitzung mit echter Anlage und anschließender Nachmessung steht aus.

## Ablauf

![REW-Daten – Mehrere Hörplätze. Bass vergleichen – Abweichung je Platz. Bericht prüfen – HTML, CSV und JSON](docs/start-de.svg)

## Weiterführende Informationen

Der [Projektplan 2027](docs/ROADMAP_2027.md) dokumentiert die Arbeiten an den Fensterangaben (Issue #4), der Kalibrierung der Schwellenwerte (Issue #5) und der Prüfung von Messdateien (Issue #7). Den bisherigen Stand findest du im [Handbuch](HANDBUCH.md).

[Fehler melden](https://github.com/Klaus-ctrl-prog/Spatial-Analyzer/issues) · [Sicherheitsprobleme vertraulich melden](SECURITY.md)
