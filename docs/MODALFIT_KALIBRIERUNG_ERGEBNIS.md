# Paket D: Ergebnis der Kalibrierung, des Blindtests und der Diagnose (30.11.2026)

Durchgeführt nach `MODALFIT_KALIBRIERUNG_PROTOKOLL.md`. Eine Abweichung bei der Auswahlregel steht unter **Nachtrag**. Rohausgaben liegen in `kalibrierung/`:
- `listening_room_raster.txt`: Raster
- `blindtest.txt`: Blindtest
- `tiebreak_wortgetreu.txt`: Nachrechnung der Auswahlregel
- `robustheit.txt`: nachträgliche Robustheitsprüfung
- `diagnose.txt`: Diagnose

Referenzwerte für spätere Vergleiche: `tests/benchmarks/isobel_reference.json`.

## Kalibrierung (nur Listening Room, 9 Sätze, 24 Kombinationen)

- Als neuer Standard wurde committet (50dd18d, vor dem Blindtest): `max_shape_residual` 0,7, `shape_rel_tol` **0,05** (vorher 0,08), `fallback` aus. Ergebnis: 7/9 bestanden.
- Die Spitze ist flach: 19 Kombinationen bestehen 7/9.
  - Gepoolter Median über alle 69 Durchläufe: 2,03 bis 2,09 dB.
  - Median der Satz-Mediane: 2,03 bis 2,08 dB.
- Klar ist nur eines: Eine strenge Formschwelle (0,4) ohne Fallback schadet (3/9).

## Nachtrag 30.11.2026: Abweichung bei der Auswahlregel (unabhängige Prüfung)

- **Was falsch war:** Laut Protokoll entscheidet bei Gleichstand der „kleinste Median der Modellfehler über alle Durchläufe“. Der Code nahm stattdessen den Median der 9 Satz-Mediane.
- **Wortgetreu gerechnet** (gepoolt über 69 Durchläufe) hätte **0,55 / 0,12 / Fallback an** gewonnen: 2,028 dB gegen 2,085 dB für den committeten Standard.
- **Behoben:** Der Code rechnet jetzt wortgetreu (`tests/bench_isobel_suite.py`, `_score`).
- **Was nicht geändert wird:** Der Standard bleibt bei 0,7 / 0,05 / aus. Das Protokoll verbietet Änderungen nach dem Blindtest.
- **Robustheitsprüfung:** Der wortgetreue Sieger wurde einmal an den Testräumen ausgewertet, ausdrücklich nachträglich und nicht als neuer Standard:
  - Room B 0/3, VR Lab 0/3, Product Room 0/3.
  - Das Urteil „nicht übertragbar“ hängt also nicht an dieser Abweichung.

## Blindtest (je eine Ziehung, 3 Sätze je Raum)

| Raum | neuer Standard | alte Einstellung | wortgetreuer Sieger (nachträglich) |
|---|---|---|---|
| Listening Room (Einstellen) | 7/9 | 7/9 | 7/9 |
| **Room B (Haupttest)** | **0/3** | 1/3 | 0/3 |
| VR Lab | 0/3 | 0/3 | 0/3 |
| Product Room* | 0/3 | 0/3 | 0/3 |

\* Im Product Room ist `sofa0+2` in allen Fällen NICHT BEWERTBAR, weil der Gesamtfit dort keine Mode findet. Seine Werte stammen also nur aus 2 Sätzen.

Room B im Einzelnen (neuer Standard):
- `raumA0`: Modell 3,15 dB, Basislinie 4,10 dB. Das Modell ist besser als die Basislinie und scheitert nur an der 3-dB-Grenze.
- `raumB0`: Modell 5,14 dB, Basislinie 3,13 dB. Mit der alten Einstellung waren es 1,87 dB, also bestanden.
  - Zwischen 0,05 und 0,08 unterscheidet sich hier nur **ein** Durchlauf: Er hat 4 statt 5 Modenformen, der Fehler steigt von 1,73 auf 6,24 dB.
  - Bei 7 Durchläufen kippt dadurch der Median. Das Urteil je Satz ist also instabil.
- `sofa0+2`: Modell 3,03 dB, Basislinie 2,96 dB, also gleichauf mit der Basislinie.

## Bewertung nach Protokoll

- **Nicht übertragbar:** Room B besteht 0 von 3 Sätzen, nötig sind mindestens 2 von 3. Das gilt für alle drei geprüften Einstellungen.
- **Folge für die eigene Messung:** K1 gilt als voraussichtlich schwer erreichbar. Das steht im Messplan (`raum_akustik.md`, Rev. 30). Die Messung selbst ändert sich nicht.
- **Lehre:** Bei einer so flachen Spitze ist die Wahl der Stellgrößen beliebig, und die Urteile je Satz hängen an einzelnen Durchläufen. Weiteres Drehen an diesen Stellgrößen bringt nichts.

## Diagnose (Freigabe „Diagnose frei“, aus den gecachten Fits)

`tests/bench_isobel_diagnose.py`, neuer Standard, alle Sätze je Raum:

| Raum | Modenüberlappung* | gefundene / theoretische Moden 30–150 Hz | Fehler Modell / Basislinie (Moden mit Form) |
|---|---|---|---|
| Listening Room | 1,0 | 7 / 52 | 2,0 / 3,4 dB |
| Room B | 1,5 | 6 / 36 | 2,7 / 3,4 dB |
| VR Lab | 2,8 | 2 / 96 | 4,3 / 3,1 dB |
| Product Room | 3,6 | 3 / 153 | 5,2 / 3,8 dB |

\* Medianer Abstand der −3-dB-Punkte einer Mode (2,2/T60) geteilt durch den mittleren theoretischen Modenabstand.

**Befund:**

1. **Hauptursache Modenüberlappung.**
   - Der Fit erkennt nur wenige, kräftige Moden. Die Vorhersage enthält nur diese.
   - Die Energie der nicht erkannten Nachbarmoden fehlt im Modell. Der Fehler wächst gleichmäßig mit der Überlappung.
   - In Room B ist das Modell an den Moden mit Form noch besser als die Basislinie. Über 60 Hz, wo die Überlappung größer ist, ist es schlechter: 3,3 dB gegen 2,4 dB.
2. **Moden ohne passende Form:**
   - Sie bleiben Prüffrequenzen, aber das Modell sagt dort fast nichts voraus.
   - Fehler im Median: Room B 10 dB, Product Room 33 dB.
   - Bei nur etwa 6 Moden je Durchlauf reichen ein oder zwei solcher Fälle, damit der Median über 3 dB steigt.
3. **Kompensierter 20-Hz-Hochpass in Room B: widerlegt** als Ursache. In Room B wurde keine Mode unter 40 Hz gefittet.
4. **Zu wenige Positionen: teilweise.** Moden mit Restabweichung 0,3–0,5 sind in allen Räumen kaum besser als die Basislinie. Das lässt sich hier nicht von der Überlappung trennen.

**Eingrenzung:** Mit nur einem Einstellraum ist „auf hallige Räume zugeschnitten“ allein aus dem Blindtest nicht belegbar. Die Diagnose zeigt aber einen gleichmäßigen Zusammenhang mit der Modenüberlappung über alle vier Räume. Die Grenze liegt also bei der Überlappung, nicht beim einzelnen Raum.

## Hinweise ohne Einfluss auf das Urteil

- Mit `fallback` an zählen Durchläufe mit weniger als 2 geformten Moden trotzdem als unendlich (`k1_verdict`), obwohl die Basislinie dort eine Vorhersage liefert. Das hatte keinen Einfluss auf die Auswahl.
- Die Lage der Hörfläche in den Testräumen (`_zone`: mittig in x, ab 15 % der Länge in y) steht nicht im Protokoll. Sie war aber vor der Kalibrierung committet (8549520).

## Möglicher nächster Schritt (nicht freigegeben)

**Hybridmodell:** die erkannten Moden plus die nicht erklärte Restenergie aus den Trainingspositionen. Das zielt direkt auf Befund 1 und 2.

Nur mit:
- neuem, vorab committetem Protokoll;
- Test an bisher ungenutzten Daten (ISOBEL `source_2`).
