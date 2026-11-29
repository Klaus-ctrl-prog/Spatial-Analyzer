# Checkliste: Beleg Timing-Referenz (eine Messung zu Hause)

Ziel: herausfinden, welchen Text REW in `timingReference` liefert, wenn die akustische Timing-Referenz aktiv ist, und ihn mit `.mdat` `usedTimingRef` gegenprüfen. Danach kann die Allow-List in `determine_timing_qc` (`guided_session.py`) mit einem belegten Wert gefüllt werden. Ohne den Beleg bleibt der Phasen-Export gesperrt.

Dauer: etwa 10 Minuten. Voraussetzung: REW 5.40 (mit `/ir-windows`), API aktiv (Port 4735), UMIK-1 mit Kalibrierdatei.

1. In REW unter „Measure“ → „Timing reference“ die **akustische Timing-Referenz** einstellen (Referenz-Lautsprecher = KEF links). Die genaue Bezeichnung im Dialog notieren oder einen Screenshot machen.
2. **Messung A:** ein Sweep mit aktiver akustischer Timing-Referenz, Titel `TREF_an`.
3. **Messung B:** derselbe Sweep **ohne** Timing-Referenz, Titel `TREF_aus` (Gegenprobe).
4. Beide Messungen als `.mdat` speichern, z. B. `TREF.mdat`.
5. Bei laufendem REW ausführen:

       python -m spatial_analyzer timing-probe --mdat TREF.mdat --out timing_beleg.json

6. Erwartet wird `Ergebnis: BELEGT - Text bei usedTimingRef=true: [...]`, wobei `TREF_aus` den Wert `False` hat.
   - `NICHT_BELEGT`: Die Timing-Referenz war wahrscheinlich nicht aktiv; Schritt 1 prüfen.
   - `WIDERSPRUCH` (Exitcode 2): derselbe Text steht bei true und false; dann den API-Text nicht verwenden, nur `usedTimingRef`.
7. `timing_beleg.json` und den Screenshot aufbewahren (außerhalb des Repos, z. B. im Messdaten-Ordner). Die Allow-List wird erst danach in einem eigenen PR eingetragen. Die REW-Sprache sollte dabei gleich bleiben: Der Text ist sprachabhängig.

Das Werkzeug liest nur (REW-API nur GET) und verändert keine Pipeline-Logik.
