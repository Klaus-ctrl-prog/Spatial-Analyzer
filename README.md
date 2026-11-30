# Spatial Analyzer

Mehrpositions-Analyzer fuer REW-Messungen (Room EQ Wizard) der Wohnzimmer-Anlage
KEF LS50 Wireless Gen1 + Saxx deepSOUND DS 120 DSP. Getrennte L/R-Auswertung
ueber mehrere Messpositionen (Messplan seit Rev. 27: Sofamitte + 6 Positionen,
P01-P07; vorher 11), energetische
Mittelung, Bassresonanz- und Subwooferanalyse.

Lizenz: MIT. Eigenstaendiges Projekt, getrennt von `Klaus-ctrl-prog/KEFplayer`.

Vollstaendige fachliche Spezifikation: [`docs/SPECIFICATION.md`](docs/SPECIFICATION.md).

## Status

Phasen 1–3 abgeschlossen (siehe `docs/SPECIFICATION.md` Abschnitt 4):
Datenimport & Validierung, Frequenzraster & energetische Mittelung,
Gesamtspektrum-/Bassresonanzanalyse, Subwoofer-Optimierer,
Zielkurve/PEQ-Vorschlagslogik, Exporte/Berichte/CLI. Dazu ergaenzt:
Windows-Starterdatei (`start_analyzer.bat`), REW-Notes-Durchreichung mit
Copy-Paste-Vorlage, Schema-Validierung (`--dry-run`) und
A/B-Vergleichsmodus (`compare`).

Seit 2026-11-22 laeuft eine reine Haertungsphase ohne neue Funktionen bis
reale Messdaten ab Fruehjahr 2027 vorliegen (siehe
`docs/ROADMAP_2027.md` fuer den vollstaendigen Verlauf). Abgeschlossen:
Prioritaet 1 (Zeit-/Pegel-/Phasentreue), Prioritaet 2 (komplexe
Mehrwege-Summierung), Prioritaet 3 (Fazenda-Schwellenwert-Kalibrierung,
schliesst GitHub-Issue #2), Prioritaet 4 (`mdat.py`-Parser-Haertung,
bezieht sich auf Issue #7, schliesst es aber nicht), Prioritaet 5
(Import-/Validierungspfad-Fuzzing), Prioritaet 6 Teil 1
(Sensitivitaetsanalyse der Optimierer-Gewichtung) und Prioritaet 7
(Dokumentations-/Test-Konsistenz). Prioritaet 6 Teil 2 ist teilweise
abgeschlossen: der `validate_no_harm()`-Grenzfall ist mit dem
Drei-Stufen-Status `SAFE`/`UNSAFE`/`INCONCLUSIVE` geschlossen; offen
(nicht blockierend) bleibt nur die Sensitivitaetsanalyse fuer
`eq_solver.py`. Dazu kamen die Haertungsrunden A (PR #22: eindeutige
Positions-IDs, gemeinsames L/R-Raster, Phasen-Unwrapping) und B (PR #23:
Do-No-Harm-Statusmodell mit Kennzeichnung nicht freigegebener Exporte,
optionale reale L+R-Summenmessung `lr`); die Testsuite umfasste damals 377 Tests
(4 uebersprungen; Stand 2026-11-30: 1170 Tests, 5 uebersprungen, 12 xfail).

Bewusst zurueckgestellt bis Fruehjahr 2027 (reale Messdaten
erforderlich, offene GitHub-Issues #4, #5, #6 und #7): zu Issue #7 ist
`parse_bytes()`/`parse_bytes_all()` seit 2026-11-29 implementiert und gegen
38 echte REW-`.mdat`-Dateien sowie die REW-API validiert (IR exakt,
linearer Frequenzgang exakt; offen bleibt die Validierung mit den
Wohnzimmer-Messungen 2027), ETC-Reflexions-Schwellenwert-
Kalibrierung anhand realer Wohnzimmer-Messungen (Issue #5),
FDW-/Window-Kennzeichnung in REW-API-Metadaten (Issue #4), optionaler
Car-Audio-Export (Issue #6). `mdat.py` ist dabei bewusst noch nicht mit
`pipeline.py` verdrahtet (die CLI/Pipeline liest weiterhin ihre eigene
JSON-Zwischenform, siehe Docstring von `pipeline.py`).

Das separate, bereits abgeschlossene Smart-453-Bass-Dokumentationspaket
(`docs/SMART453_BASS_SPEC.md`) ruht ebenfalls bis zu realen
Fahrzeugmessungen ab Fruehjahr 2027 und wird von dieser Haertungsphase
nicht beruehrt.

## Lizenz-Hinweis

Keine Code-Uebernahme aus AGPL-/GPL-Projekten (SECS 2R, pierreaubert/autoeq
bzw. sotf). Alle Kernmodule sind eigene Implementierungen nach Spezifikation.
Der `.mdat`-Parser folgt der `secs-mdat`-Datenmodell-Spezifikation
(Feldnamen/-bedeutungen), enthaelt aber keinen aus SECS 2R uebernommenen Code.

## Entwicklung

```bash
pip install -e ".[dev]"
pytest
```
