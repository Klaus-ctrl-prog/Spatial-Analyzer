# Paket D: Protokoll der Methodenkalibrierung an ISOBEL (vor der Durchführung festgelegt)

Festgelegt am 30.11.2026 (Freigabe Nutzer „Kalibrierung frei“), **bevor** irgendein Parameter eingestellt oder ein Testraum ausgewertet wurde. Dieses Dokument wird vor dem ersten Kalibrierlauf committet. Spätere Änderungen sind nur als datierter Nachtrag mit Grund erlaubt.

## Ziel

Die Leave-One-Out-Methode (`spatial_analyzer/modal_loo.py`) wird an fremden Daten eingestellt, damit sie in der eigenen Wohnzimmer-Messung (März 2027) nicht an diesen Daten nachjustiert werden muss. **K1 selbst (Kontrollinstanz 3a) wird nicht verändert.**

## Räume (ISOBEL Sound Field Dataset, CC BY 4.0)

| Rolle | Raum | Maße | Charakter | Höhe |
|---|---|---|---|---|
| **Einstellen** | Listening Room | 4,14 × 7,80 × 2,78 m | hallig (Absorber entfernt) | 1,0 m |
| **Blindtest 1 (Haupttest)** | Room B | 4,16 × 6,46 × 2,30 m | bedämpft; Größe und Höhe am nächsten am eigenen Wohnzimmer (5,72 × 3,72 × 2,40 m) | 1,0 m |
| Blindtest 2 | VR Lab | 6,98 × 8,12 × 3,03 m | stark bedämpft (Stresstest: breite, überlappende Moden) | 1,0 m |
| Blindtest 3 | Product Room | 9,13 × 12,03 × 2,60 m | groß, Störgeräusche | 1,3 m (1,0 m nicht gemessen) |

- Quelle jeweils `source_1`. Koordinaten: Rasterindex 1–32, Schritt Raummaß/31, Ränder an den Wänden (Messberichte).
- Room B: In einer Raumhälfte wurde ein 20-Hz-Hochpass kompensiert. Das kann unter ca. 40 Hz die Phase beeinflussen. Es wird berichtet, nicht korrigiert.
- **Grenze:** Alle vier Räume sind rechteckig. Ob die Methode in einem unregelmäßigen Raum (Nischen, Flur) funktioniert, kann ISOBEL nicht zeigen. Das bleibt OFFEN.

## Positionssätze (deterministisch, Seed fest)

- Je Raum zwei unabhängige Sätze mit je 7 Positionen, über den Raum verteilt, mindestens 0,5 m Wandabstand.
- Dazu ein Satz mit 7 Positionen in einer 1,2 × 1,0 m großen Hörfläche plus 2 Raumpositionen (Messplan Rev. 28).
- Im Einstell-Raum gilt das für alle drei bestehenden Ziehungen (9 Sätze, wie bisher), in jedem Testraum für eine Ziehung (3 Sätze).

## Stellgrößen (abschließende Liste, grobes Raster)

Nur Größen, die **nach** dem Modalfit wirken; der Fit selbst (ESPRIT, Gates, Bänder) bleibt unverändert.

1. `max_shape_residual`: Grenze, ab der eine Modenform als unpassend gilt: {0,4; 0,55; 0,7; 1,0}.
2. `shape_rel_tol`: Frequenztoleranz bei der Suche nach Rechteckraum-Kandidaten: {0,05; 0,08; 0,12}.
3. `fallback`: Für bestätigte Moden ohne passende Form an deren Frequenz die Basislinie (energetischer Mittelwert der Trainingspositionen) statt des Modells verwenden: {aus, an}.

Das sind 24 Kombinationen. Die heutige Einstellung (0,7 / 0,08 / aus) ist eine davon.

## Methodenkorrektur vor der Kalibrierung (Spezifikationstreue)

Laut K1 sind die Prüffrequenzen **alle** vom Modalfit bestätigten Moden. Die bisherige Umsetzung prüfte nur Moden mit passender Form. Damit würde eine strengere Formschwelle schwierige Moden aus der Prüfung entfernen und besser aussehen, ohne besser zu sein. Ab jetzt sind die Prüffrequenzen alle bestätigten Moden des Durchlaufs, unabhängig von den Stellgrößen. Die bisherigen ISOBEL-Zahlen (`MODALFIT_ISOBEL.md`) gelten für die alte Fassung.

## Auswahlregel

1. Nur im Einstell-Raum, über dessen 9 Sätze: Für jede Kombination den K1-Wert je Satz berechnen (Median Modellfehler, Median Basislinienfehler, Urteil).
2. Gewählt wird die Kombination mit den **meisten bestandenen Sätzen**. Bei Gleichstand gewinnt der kleinste Median der Modellfehler über alle Durchläufe. Bleibt danach noch Gleichstand, gewinnt die Kombination, die der heutigen Einstellung am nächsten liegt.
3. Die gewählte Kombination wird als neuer Standard in `modal_loo.py` eingetragen und committet, **bevor** ein Testraum ausgewertet wird.
4. Die Testräume werden genau einmal mit dem neuen Standard ausgewertet, dazu zum Vergleich einmal mit der heutigen Einstellung. Berichtet wird beides, wie es ausfällt; keine weitere Anpassung anhand der Testräume.

## Bewertung des Ergebnisses

- **Übertragbar:** Room B besteht K1 mit dem neuen Standard in mindestens 2 von 3 Sätzen.
- Fällt Room B deutlich schlechter aus als der Einstell-Raum, ist die Methode auf hallige Räume zugeschnitten. Für die eigene Messung gilt K1 dann als voraussichtlich schwer erreichbar, und das wird vor März im Messplan vermerkt.
- VR Lab und Product Room zeigen Grenzen (starke Dämpfung, Raumgröße, Störgeräusch), sie sind kein Bestehen-Kriterium.

## Benchmark-Suite

`tests/bench_isobel_suite.py`:
- Lokaler Cache außerhalb des Repos (`download`, nur die benötigten Dateien per HTTP-Range).
- Zwischengespeicherte Modalfits je Durchlauf (`fit`).
- Auswertung je Parameterkombination ohne neuen Fit (`eval`, `calibrate`).
- Vergleich gegen gespeicherte Referenzwerte (`tests/benchmarks/isobel_reference.json`), damit spätere Änderungen an Paket D sofort als besser oder schlechter erkennbar sind.

Gestartet wird die Suite von Hand, nicht in CI, wegen Netzwerk, Laufzeit und Speicherbedarf. Die Parallelität ist begrenzt.
