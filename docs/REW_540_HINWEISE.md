# REW 5.40: Hinweise für Messung und Export

Stand: 30.11.2026, abgeleitet aus den Release Notes von REW V5.40. Dieses Dokument enthält nur Bedienregeln und keine Änderung an der Pipeline.

## Regeln vor dem Export (import-rew / Guided Session)

1. **Alignment-Tool: „remove common time delay“ nicht verwenden.** Die Option verschiebt das erste IR auf t=0. Damit geht die relative Laufzeit zwischen den Positionen verloren, auf die `timing_qc` und die Phasenauswertung angewiesen sind.
2. **Nur Rohmessungen exportieren.** Folgende Ableitungen hatten vor 5.40 Fehler:
   - „Trim IR to windows“ (konnte Nullen voranstellen)
   - RMS+Phase- und dB+Phase-Averages (falsche Peak-Lage, linkes Fenster auf 0)
   - Summen aus dem Alignment-Tool (Peak am IR-Ende)

   Solche Messungen aus älteren `.mdat`-Dateien nicht als Referenz verwenden.
3. **Group-Delay-Exporte aus Versionen vor 5.40** sind falsch, wenn der IR-Peak mehr als einige ms von t=0 entfernt lag. Das betrifft insbesondere alte Sets aus dem Auto.
4. **Messnamen nicht als Datenquelle verwenden.** In 5.40 kann der Ausgangspegel an den Namen angehängt werden, und in Legenden werden Namen gekürzt. Die Position gehört in die Notizen oder in eine Measurement Group (neu in 5.40).
5. **REW-RT60/Topt ist keine Referenz.** Ab 5.40 zeigt REW Topt auch bei geringer Abklingdynamik an. Die Plausibilitätsprüfung bleibt die eigene aus PR #45 bzw. die Norm-Referenz mit phonometry. Die neue REW-Warnung „IR truncation too short“ bedeutet, dass die Analysis-Preference (IR-Länge) erhöht werden muss, bevor gemessen wird.

## Timing-Referenz-Text

REW 5.40 legt Oberflächentexte in `C:\Program Files\REW\bundles\*.properties` ab. Auf dem Haupt-PC ist dort nur `en_GB` vorhanden. Der Measure-Dialog schreibt „Use acoustic timing reference“ (`measure_en_GB.properties`). Ob die API in `timingReference` diesen Text liefert, ist nicht belegt. Der englische API-Text bleibt deshalb **OFFEN**. Belegt ist nur der deutsche Text (siehe AGENTS.md, 29.11.2026).

## Später prüfen (nach der ersten Messung zu Hause, nicht im Feature Freeze)

- Liefert `GET /measurements` die Measurement Group? Falls ja, ist das die sauberste Zuordnung der Positionen für die Guided Session und Paket D.
- „Ramped levels“ bzw. „THD vs frequency & level“ für pegelabhängiges Verhalten (Messprotokoll, nicht Core).
- FSAF (Messen mit Musik oder Rauschen) erst nach einem Vergleich gegen den Sweep (Kontrollinstanz E2); bis dahin nicht im Core.
