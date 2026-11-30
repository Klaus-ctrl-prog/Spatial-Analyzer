# Paket D an echten Raumdaten: ISOBEL Listening Room

Stand 30.11.2026, Prototyp `modal_fit.py` nach Korrektur a–d (Commit `cffe8e6`), ohne jede Anpassung an diese Daten.
Reproduktion: `python -m tests.bench_isobel_realroom download <dir>` und anschließend `... eval <dir>`.

**Daten:**
- Quelle: ISOBEL Sound Field Dataset, Kristoffersen et al. (2021), arXiv:2102.06455, DOI 10.5281/zenodo.4501339, Lizenz CC BY 4.0.
- Geladen wurden nur 65 Impulsantworten (ca. 33 MB, per HTTP-Range aus der 39-GB-ZIP), nicht im Repo.
- Raum: rechteckig, 4,14 × 7,80 × 2,78 m, Wandabsorber entfernt.
- Quelle: 10-Zoll-Tieftöner in der Ecke. Mikrofonhöhe 1,0 m.

**Aufbau:** Drei Ziehungen mit je vier Positionssätzen:
- zwei unabhängige Sätze mit je 7 Positionen, über den Raum verteilt (A, B), mindestens 0,5 m Wandabstand;
- 7 Positionen in einer 1,2 × 1,0 m großen „Sofa“-Fläche auf der der Quelle gegenüberliegenden Raumseite;
- dieselbe Sofa-Fläche plus 2 Raumpositionen (wie Rev. 28).

Ausgewertet werden gleitende Bänder alle 4 Hz von 20 bis 120 Hz (±6 Hz, `auto_band`). Doppelte Treffer innerhalb von 0,4 Hz werden zusammengefasst.

Eine Wahrheit gibt es bei echten Daten nicht. Geprüft werden deshalb drei Dinge: Reproduzierbarkeit zwischen unabhängigen Positionssätzen, Lage gegenüber den Rechteckraum-Moden und Ähnlichkeit des Amplitudenmusters mit der Modenform.

## Ergebnisse

| Frage | Ergebnis |
|---|---|
| Findet der Fit echte Moden? | Ja. In den Raum-Sätzen liegen die bestätigten Moden 0,0–0,7 Hz neben Rechteckraum-Moden, z. B. 22,0 (0,1,0), 41,2 (1,0,0), 44,2 (0,2,0), 46,7 (1,1,0), 60,4 (1,2,0), 65,5 (0,3,0), 77,6 (1,3,0), 93,8 (2,2,0) und 97,2 Hz (1,4,0). |
| Passt das Muster über die Positionen? | 45 von 53 bestätigten Moden korrelieren mit r ≥ 0,8 mit der Modenform der nächsten Rechteckmode. Unter 100 Hz ist die Zuordnung eindeutig. Um 110–118 Hz wird sie mehrdeutig (r 0,69–0,94, wechselnde Kandidaten), weil die Modendichte steigt. |
| Ist T60 reproduzierbar? | Ja, über unabhängige Positionssätze nur wenige Prozent Streuung, z. B. 41,2 Hz 1,02–1,10 s, 60,4 Hz 0,94–0,97 s, 77,6 Hz 0,59–0,67 s, 93,8 Hz 0,44–0,48 s. |
| Reproduzierbarkeit A ↔ B | 7/9, 8/10 und 5/9 Moden aus A auch in B. Die Lücken sind Moden, die im anderen Satz nicht bestätigt wurden (fail-closed). Widersprüchliche Werte für dieselbe Mode traten nicht auf. |
| Sofa-Fläche | 6–9 Moden. In den Raum-Sätzen bestätigt: 5/7, 6/6 und 7/9. Die übrigen (85,9–87,6 Hz) tauchen in den Raum-Sätzen anderer Ziehungen auf, sind also wahrscheinlich echt und keine Fehlbestätigungen. |
| Nutzen der 2 Zusatzpositionen (Rev. 28) | Die Mode (0,2,0) bei 44 Hz hat bei y = 1,95 m eine Knotenlinie. Liegt die Sofa-Fläche darauf (Ziehung 0: y 1,0–2,0 m; Ziehung 1: y 1,6–2,6 m), fehlt die Mode. Die zwei Raumpositionen holen sie zurück (44,3 Hz, T60 0,60–0,63 s wie im Raum-Satz). In Ziehung 2 (y 2,2–3,2 m) wird sie auch ohne Zusatzpositionen gefunden. In Ziehung 0 kommt zusätzlich die fehlende 22-Hz-Mode zurück. Nebenwirkung: Mit den Zusatzpositionen gehen einzelne vorher bestätigte Moden verloren (77,5 Hz in Ziehung 1, 77,4/86,2 Hz in Ziehung 2), weil sich Modellordnung und Bootstrap ändern. Das ist fail-closed, aber ein Verlust. |

## Folgerungen

1. **Der Modalfit funktioniert an einem echten Raum** mit Eckquelle und gegenüberliegender Hörfläche, ohne Anpassung, mit plausiblen Frequenzen, Modenformen und reproduzierbarer T60. Damit ist die Grenze „nur synthetisch geprüft“ für diesen Raumtyp aufgehoben. Für die eigene Messung ersetzt das keine Bestätigung.
2. **Rev. 28 ist an echten Daten begründet.** Eine Hörfläche auf einer Knotenlinie verliert Moden, und 2 Raumpositionen holen sie zurück.
3. **Offen für die Pipeline-Integration:**
   - Ergebnisse aus Sätzen mit und ohne Zusatzpositionen zusammenführen statt nur einen Satz zu fitten. Das vermeidet den beobachteten Verlust einzelner Moden.
   - Benennung über 100 Hz nur mit Vorbehalt.
   - Leave-One-Out (K1) ist hier noch nicht geprüft. Das braucht ein Modell, das die Amplitude jeder Mode an einer neuen Position vorhersagt (Modenform mit Koordinaten).
4. Weitere Räume desselben Datensatzes (Product Room, VR Lab, Room B) lassen sich mit demselben Skript prüfen.
