# Paket D: Identifizierbarkeit naher Bassmoden und nötige Positionszahl

Stand 30.11.2026, Prototyp `spatial_analyzer/modal_fit.py` (Branch `prototype/paket-d-modalfit`).
Forschungsfragen Spatial 2 und Spatial 4. Rein synthetisch (bekannte Wahrheit), keine echten Messdaten.

Reproduktion: `python -m tests.bench_modal_identifiability --csv bench.csv` (ca. 13 min auf 16 Kernen,
deterministische Seeds; `--quick` für einen Kurzlauf).

## Aufbau

- Zwei Moden (60 Hz und 60 Hz + Δf, T60 und 0,7·T60), Amplituden aus cos-Modenformen eines 5,0 × 4,0 m Raums, zufällige Mikrofonpositionen, weißes Rauschen, Direktschallimpuls.
- SNR = Modenamplitude zu Breitbandrauschen (30/45/60 dB). `t_obs` = auswertbare IR-Länge nach dem Direktschall.
- Bewertung je Lauf: **KORREKT** (alle wahren Moden „OK“, T60-Fehler ≤ 15 %, Frequenz ≤ Δf/3), **FALSCH** (eine „OK“-Mode ohne passende Wahrheit), sonst **VERWORFEN** (fail-closed).
- Experiment C: reale Raummaße 5,72 × 3,72 × 2,40 m, Sub nahe Ecke, 7 Positionen in einer angenommenen Sofa-Zone gegenüber dem ganzen Raum.

## Ergebnisse

| Frage | Ergebnis (P = 7, Band ±6 Hz) |
|---|---|
| Frequenzabstand | Bei T60 ≥ 0,6 s werden Moden bis **Δf = 0,5 Hz** zu 94–100 % korrekt getrennt, weit unter der Halbwertsbreite (3,7 Hz). Die Trennung kommt aus den unterschiedlichen Amplitudenmustern über die Positionen, nicht aus der Frequenzauflösung. |
| Abschnittslänge | `t_obs` 0,25 s und 0,5 s: **0 %**. Ursache ist eine Designgrenze, keine Physik: Dezimierung auf 8·hb = 48 Hz und mindestens 48 Stützstellen ⇒ Mindestabschnitt 1,0 s. Mit Dezimierung 32·hb (Variante `osr32`) bei 0,5 s: T60 0,6 s 98 %, T60 1,0 s 99 %. Bei 0,25 s bleiben es 0 %, dazu 4 % Fehlbestätigungen (T60-Fehler 14–16 %). |
| Kurze Abklingzeit | T60 0,3 s (zweite Mode 0,21 s) im Band ±6 Hz: 0–43 % korrekt, meist verworfen. Die Mode ist breiter (2,2/T60 ≈ 7–10 Hz) als das Analyseband. Mit Band ±12 Hz bei SNR ≥ 45 dB: 100 %. |
| Rauschen | Bei T60 ≥ 0,6 s ist schon SNR 30 dB unkritisch (97–100 %). Die Kombination **SNR 30 dB und T60 0,3 s** liefert 7–13 % Fehlbestätigungen mit T60-Fehlern bis 22 % (Band ±12 Hz) bzw. Frequenzfehlern über Δf/3 (Band ±6 Hz). Der Bootstrap über Positionen erfasst diesen Bias nicht. |
| Positionszahl (Δf 2 Hz, T60 0,6 s, 45 dB) | 1 Mode im Band: 3 Positionen 100 %. 2 Moden: 3 Positionen 95 %, ab 4 Positionen 95–100 %. 3 Moden: 65–90 %, ohne klaren Gewinn durch mehr Positionen (9 Positionen 65 %); begrenzt durch Modellordnung bzw. Bandrand, nicht durch die Positionszahl. 0 Fehlbestätigungen. Unter 3 Positionen gibt es konstruktionsbedingt nie „OK“ (`min_positions`). |
| Reale Geometrie (C, 15 Läufe) | Einzelmoden 30/46/55/60 Hz: 100 % in beiden Zonen. Cluster 89,9/90,2/92,2/93,3 Hz: **Sofa-Zone 83 % mit 2 Fehlbestätigungen**, ganzer Raum 97 % ohne Fehlbestätigung. |

## Folgerungen

1. **Positionen (Spatial 4):** 4 Positionen genügen für ≤ 2 Moden pro Band. 7 sind ausreichend und lassen Reserve für Knotenpositionen und Leave-One-Out. Mehr als 7 bringt hier nichts. Entscheidend ist die **Streuung**: In der Sofa-Zone geballte Positionen trennen den 90-Hz-Cluster schlechter und erzeugen Fehlbestätigungen. Vorschlag für den Messplan (braucht Freigabe, Raumakustik-Doku): 1–2 der 7 Positionen deutlich außerhalb der Sofa-Zone. Die Sofa-Zone ist hier angenommen, bis die Koordinaten aus 16.7 vorliegen.
2. **Prototyp-Lücken (vor einer Freigabe von Paket D zu schließen):**
   - a) Mindestabschnitt 1,0 s ist unnötig streng. Dezimierung an die Abschnittslänge koppeln (0,5 s funktioniert), unter ~0,5 s weiter fail-closed.
   - b) Festes Band ±6 Hz: Moden mit T60 < ~0,4 s werden verworfen oder verfälscht. Band an die geschätzte Modenbreite anpassen (hb ≥ ~1,6·2,2/T60) oder wie in PR #53 mit zwei Bandbreiten gegenprüfen.
   - c) Fehlbestätigungen bei niedrigem SNR und kurzer T60: zusätzlicher Gate, z. B. Zweibandbreiten-Abgleich oder höheres `min_snr_db` für 2,2/T60 > hb/2.
   - d) Ohne Direktschall setzt `argmax` an einer Knotenposition den Start in das Rauschen und kürzt den Abschnitt aller Positionen. Bei echten IRs gibt es Direktschall, das Risiko ist also gering. Robuster wäre ein gemeinsamer Startzeitpunkt aus dem Timing.
3. **Frequenzabstand ist kein limitierender Faktor**, solange die Positionen gestreut sind und T60 ≥ 0,6 s. Die kritischen Größen sind Abschnittslänge, Modenbreite relativ zum Band und Positionsstreuung.

Grenzen: Modellraum mit idealen cos-Moden, gleiches T60 je Mode, weißes Rauschen, keine Lautsprecher- oder Filteranteile. Bestätigung nur an realen Mehrpositionsdaten (Frühjahr 2027).
