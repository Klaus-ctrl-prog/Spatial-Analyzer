# Checkliste: Beleg Timing-Referenz (eine Messung zu Hause)

Ziel: herausfinden, welchen Text REW in `timingReference` liefert, wenn die akustische Timing-Referenz aktiv ist, und ihn mit `.mdat` `usedTimingRef` gegenprüfen. Danach kann die Allow-List in `determine_timing_qc` (`guided_session.py`) mit einem belegten Wert gefüllt werden. Ohne den Beleg bleibt der Phasen-Export gesperrt.

Dauer: etwa 10 Minuten. Voraussetzung: REW 5.40 (mit `/ir-windows`), API aktiv (Port 4735), UMIK-1 mit Kalibrierdatei.

1. Im **Measure-Dialog** von REW die **akustische Timing-Referenz** wählen und den Referenzausgang festlegen (KEF links). Mit dem UMIK-1 (USB) ist nur die akustische Referenz möglich, kein Loopback. **Pflicht:** einen Screenshot des Dialogs mit dieser Einstellung machen.
2. **Messung A:** ein Sweep mit aktiver akustischer Timing-Referenz, Titel `TREF_an`.
3. **Messung B:** derselbe Sweep **ohne** Timing-Referenz, Titel `TREF_aus` (Gegenprobe).
4. Beide Messungen als `.mdat` speichern, z. B. `TREF.mdat`.
5. Bei laufendem REW ausführen:

       python -m spatial_analyzer timing-probe --mdat TREF.mdat --out timing_beleg.json

6. Erwartet wird `Ergebnis: BELEGT - Text bei usedTimingRef=true: [...]; Gegenprobe false: [...]`. BELEGT erscheint nur, wenn auch die Gegenprobe `TREF_aus` zugeordnet ist.
   - `UNVOLLSTAENDIG`: Die Gegenprobe fehlt (Schritt 3 wiederholen bzw. beide Messungen in der `.mdat` speichern).
   - `NICHT_BELEGT`: Die Timing-Referenz war wahrscheinlich nicht aktiv; Schritt 1 prüfen. Vorher die Hinweiszeilen „.mdat … übersprungen“ lesen: Dann liegt die Ursache beim Parser, nicht bei REW.
   - `WIDERSPRUCH` (Exitcode 2): derselbe Text steht bei true und false; dann den API-Text nicht verwenden, nur `usedTimingRef`.
7. `usedTimingRef` unterscheidet vermutlich nicht zwischen akustischer und Loopback-Referenz. Ein BELEGT-Text gilt deshalb nur **zusammen mit dem Screenshot** aus Schritt 1 als Beleg. `timing_beleg.json` und den Screenshot aufbewahren (außerhalb des Repos, z. B. im Messdaten-Ordner). Die Allow-List wird erst danach in einem eigenen PR eingetragen. Die REW-Sprache sollte dabei gleich bleiben: Der Text ist sprachabhängig.

Das Werkzeug liest nur (REW-API nur GET) und verändert keine Pipeline-Logik.

Siehe auch: `docs/REW_540_HINWEISE.md` (Bedienregeln für REW 5.40 vor dem Export).
Siehe auch: `docs/ZUSATZMESSUNGEN_ZUHAUSE.md` (Klirr der Messkette, Wiederholbarkeit, Temperatur).
