# Projekt-Verfassung & KI-Arbeitsteilung (`AGENTS.md`)

## 0. Aktueller Stand (nur hier pflegen)
- **Arbeits-Branch:** `main`. Der Branch `fix/package-a-measurement-qc-20261124` ist mit PR #31 gemergt und abgeschlossen.
- **Arbeitspakete für Claude Code:** `Paket A` (Mess-QC, Commits `90473f4`, `354bfbe`), `Paket B` (guided session QC, Commit `ce2bbb3`) und `Paket C` (Filter-Export, Saxx/Mosconi-Adapter) sind implementiert und Bestandteil von PR #31 (gemergt am 27.11.2026, laut GitHub `MERGED`).
- **Bezeichnung (Festlegung):** „Paket A/B/C“ bezieht sich auf die Pakete aus PR #31. Die Labels in Commit `b0abfb3` sind davon zu trennen: „Package A (release integrity)“ meint die Release-Bindung in `filter_export`, „Package B (Saxx mapping integrity)“ meint die Saxx-Mapping-Integrität. Für das zweite Label gilt künftig „Mapping-Integrität“.
- **Review-Stand Paket A/B:** Kein unabhängiges Review für Paket A oder B ist in Commit-Nachrichten, `docs/` oder `AGENTS.md` dokumentiert. Suche am 28.11.2026 (grep in `docs/`, `README*`; `git log --all --grep` nach „Paket A“, „Paket B“, „Package A“, „Package B“): keine Spezifikation für Paket A oder B gefunden. In `AGENTS.md` (seit `bbae768`) und in den Commit-Nachrichten kommen nur Arbeitspaket-Bezeichnungen vor.
- **Review-Stand PR #31:** Befund G1 (`build_preview`) ist behoben, committet und gepusht (`4253dee`). Der Review-Vermerk „APPROVED“ steht nur in diesem Dokument, nicht in der Commit-Nachricht. PR #31 ist gemergt.
- **G2 (Mosconi `delay_to_steps`/`delay_grid_value`):** implementiert, committet und gepusht (`3ed4fef`); Ubuntu- und Windows-CI erfolgreich. Der Review-Vermerk „APPROVED“ (Sonnet 5.5) steht nur in diesem Dokument.
- **G3 (`-0.0` im Digest, `filter_export.py`):** im Code adressiert durch Commit `b0abfb3` (Normierung in `filter_digest`, Regressionstest `test_filter_export.py`). `tests/test_filter_export.py` läuft grün (92 Tests). G3 ist unabhängig geprüft (`APPROVED`, Review am 28.11.2026). Ausgenommen ist der Legacy-Digest `compute_filters_digest` (nur Version 1.0), der laut Docstring absichtlich ohne `-0.0`-Normierung arbeitet.
- **Stand 28.11.2026 (uncommitted, Branch `docs/paket-a-entscheidung`):** Paket A mit vorläufigen Arbeitswerten entschieden (`docs/PAKET_A_SCHWELLEN_ENTSCHEIDUNG.md`, Abschnitt 9). Pipeline schreibt `filter_export_kef.json` und, bei Sub-Daten, `filter_export_saxx.json` (immer BLOCKED). Phase-Gate: `sub_optimizer.optimize_phase_only` (Saxx-Phase in 45°-Stufen, ohne Delay). `optimize()` lehnt andere Winkel als 0/180° ab. CLI `saxx-preview`.
- **Schritt 3 (unabhängiges Review A/B, 28.11.2026):** `APPROVED WITH FINDINGS`. F1 (gelockerte Toleranzen → keine Freigabe), F3 (KEF-RELEASED nur ohne `crossovers`) und F4 (Subwoofer-Exporte `do_no_harm: INCONCLUSIVE`) behoben (Branch `fix/schritt3-findings`). F5–F7 (Vorschau-only) nur dokumentiert.
- **F2 und Zielkurve (Branch `fix/f2-measurement-binding`):** KEF-RELEASED nur, wenn `measurement_set_id` dem Digest der geprüften Messdaten (`NoHarmResult.checked_data_sha256`) entspricht und das Zielkurvenkriterium gelaufen ist. Ohne Vertragsänderung (1.1). Grenze: Die Bindung wirkt beim Erzeugen; eine Datei enthält die Messdaten nicht und kann sie daher nicht selbst nachweisen.
- **REW-API-Format und Konverter (28.11.2026):** PR #35 (gemergt): `rew_client.py` dekodiert das am echten REW V5.20.13 belegte Format (FR/IR als Base64-JSON, FR immer `smoothing=None`); die QC der guided session lief vorher bei echten Messungen ins Leere. Clipping ist aus der REW-IR nicht pruefbar (Peak-normiert). PR #36 (gemergt): `rew_import.py` + CLI `import-rew` (Manifest + REW-API -> Pipeline-JSON, `P01` -> `sofa_mitte`, `sub` optional). Phase wird nur mit `timing_qc.status == "OK"` uebernommen (heute nie), sonst Gate INCONCLUSIVE und Export gesperrt. Live-Durchlauf REW -> Pipeline -> Gate -> Export erfolgreich (Testdaten).
- **Weiterhin offen:** Hardwarevalidierung (`hardware_validated: false`), Vorzeichen der Saxx-Phase (90/270° ggf. vertauscht), reales Saxx-Template, Subwoofer-PEQs im Kern, Validierung der Arbeitswerte mit realen Messdaten.
- **Timing-Referenz (Befund 28.11.2026, noch kein Paket):** REW V5.20.13 liefert je Messung `timingReference` (Archiv: „Keine Timing-Referenz“), `timeOfIRStartSeconds`, `cumulativeIRShiftSeconds`. Der Wert ist ein lokalisierter UI-Text; der Text bei aktiver akustischer Timing-Referenz ist unbekannt. Ein Timing-QC-Paket ist nur als Allow-List belegter Werte sicher (nie „alles außer ‚Keine‘“) und muss den Status je Messung statt je Sitzung führen (`guided_session.py`, Manifest V2). Voraussetzung: eine reale Messung mit akustischer Timing-Referenz, deren `timingReference`-Text per API ausgelesen wird. Bis dahin gibt `import-rew` keine Phase weiter (Export gesperrt).
- **REW 5.40 / FDW-Kennzeichnung (29.11.2026, Issue #4):** `rew_client.py` funktioniert unverändert mit REW 5.40 Beta 135 (API 0.9.8), live geprüft (Liste, FR, IR; 8 Messungen aus V5.20.13-Dateien). REW meldet die Fensterung per `GET /measurements/{id}/ir-windows` (`leftWindowType`, `rightWindowType`, `leftWindowWidthms`, `rightWindowWidthms`, `refTimems`, `addFDW`, `addMTW`); alle 8 Messungen: `addFDW`/`addMTW` = `false`. `import-rew` bricht ab, wenn FDW oder MTW nicht als `false` belegt ist (Allow-List; REW berechnet den FR aus der gefensterten IR, FDW wäre doppelt zu `fdw.py`). Unbelegt: Parameterfelder bei `addFDW: true`. `import-rew` setzt damit eine REW-Version mit `/ir-windows` voraus (belegt: 5.40); ohne den Endpunkt bricht der Import ab (fail-closed). Review PR #38: `APPROVED` (Sonnet, 29.11.2026).
- **`.mdat`-Binärparser (29.11.2026, Issue #7):** `parse_bytes()`/`parse_bytes_all()` implementiert (eigener Java-Serialisierungsleser `javaser.py`: bereichsgeprüft, Tiefenlimit auch für Klassenbeschreibungen, zyklenfeste Superklassen-Kette, Array-Längen gegen Restbytes geprüft; `parse_bytes_all` mit gemeinsamem Speicherbudget je Datei und Ablehnung mehrfach referenzierter Mess-Arrays). Max. 100.000 Handles je Stream (echte Dateien ≤ 134); Texte nur als echte Strings, Fehlertexte ohne `repr` (kein exponentielles `str()` über Referenz-Arrays). Review PR #39: `CHANGES_REQUIRED` (7 Befunde), Nach-Review 3 weitere Befunde; alle behoben mit Regressionstests. Validiert gegen 38 echte Fahrzeug-`.mdat` (REW 5.20/5.30/5.40, 372 Messungen, keine Lesefehler) und gegen die REW-API derselben Messungen: UUID, IR (bis auf Peak-Normierung der API, rel. Fehler < 1e-7) und IR-Startzeit exakt; linear gespeicherter FR exakt. Log gespeicherte FR sind geglättete Anzeigekurven (bis 42 dB Abweichung) und werden nicht übernommen; RTA/ohne IR landen in `skipped`. Echte Dateien bleiben außerhalb des Repos (lokaler Test über `SPATIAL_ANALYZER_MDAT_DIR`). **Befund Timing:** `.mdat` speichert `IRData.usedTimingRef` als Boolean (sprachunabhängig, alle 88 IR-Messungen `false`) – möglicher Ersatz für den lokalisierten API-Text `timingReference`, `true` aber noch unbelegt. Nicht mit `pipeline.py` verdrahtet.
- **Timing-Referenz-Beleg (29.11.2026):** CLI `timing-probe` (`timing_probe.py`, nur lesen) stellt je UUID den REW-Text `timingReference` neben `.mdat` `usedTimingRef` und meldet BELEGT (nur mit Gegenprobe false)/UNVOLLSTAENDIG/NICHT_BELEGT/WIDERSPRUCH. Review PR #42: `CHANGES_REQUIRED` (6 Befunde, Sonnet, 29.11.2026), alle behoben mit Regressionstests. Ablauf der einen Messung zu Hause: `docs/TIMING_REF_MESSUNG.md`. `determine_timing_qc` bleibt unverändert (INCONCLUSIVE), bis ein Beleg vorliegt.
- **Abklingzeit-Konsistenz (29.11.2026):** Gegenprobe mit phonometry 4.0.1 (ISO 3382, Kontrollinstanz-Entwurf `HiFi-Projekt/Kontrollinstanz/SPEZIFIKATION.md` 5a) an 5 realen Fahrzeug-IRs: `narrowband_decay_time` lieferte 52–228 s bei 24 s IR-Laenge. Fix (PR #43, korrigiert in PR #45): NaN, wenn die gefittete Gerade die untere Fit-Grenze (-25 dB) nicht innerhalb des beobachteten Abklingabschnitts erreicht (`evaluate_decay_against_threshold` gibt dann `None`). Die erste Fassung (`T60 > Abschnitt`) verwarf gueltige Werte bei kurz abgeschnittenen IRs und zufaellig bei Rauschen (Fehlalarm in 0–20 % synthetischer Faelle). Zusaetzlich NaN, wenn -25 dB erst im Randbereich von `sosfiltfilt` (letzte 3/Bandbreite s) erreicht wird (Review PR #45, Befund 1: sonst bis -82 % zu kleine Werte bei sehr kurzen IRs). Bewusst offen (Review PR #45, Befund 2, fail-closed): bei zweistufigem Abfall mit negativem Achsenabschnitt kann ein gueltiger Wert verworfen werden; eine Pruefung mit Achsenabschnitt waere bei Plateaus grosszuegiger. Saubere IRs unveraendert. Offen (dokumentiert, nicht behoben): im Bass systematisch 7–37 % unter ISO-T20 (Huellkurve statt Schroeder); ein Fit ab erstem Unterschreiten wurde verworfen (Schwebungen der Huellkurve).
- **Paket D (GEPLANT, nicht umsetzen vor der ersten realen Mehrpositionsmessung): gemeinsame Abklinganalyse über alle Messpositionen.**
  - *Idee (Projektleiter, 29.11.2026):* Die Positionen sollen mehr leisten als eine RMS-Mittelung. Sie werden die Grundlage einer gemeinsamen statistischen Analyse der Abklingvorgänge. Ein Mikrofon, ein Programmablauf.
  - *Modell:* Die Abklingrate je Band bzw. Mode ist eine Raumeigenschaft und damit für alle Positionen gemeinsam. Amplitude und Rauschboden werden je Position geschätzt. Gemeinsamer Fit (Common-Slope) mit 1–3 Abklinganteilen plus Rauschterm; Modellwahl per BIC.
  - *Unsicherheit:* aus der Streuung über die Positionen (Bootstrap über Positionen).
  - *Fail-closed:* `INCONCLUSIVE`, wenn zu wenige gültige Positionen vorliegen, wenn Positionen der gemeinsamen Rate widersprechen (Residuum über Toleranz) oder wenn ein Anteil länger als der beobachtete Abschnitt ist (vgl. PR #43).
  - *Abgrenzung:*
    - Universell, ohne Profilbezug.
    - Braucht keine Timing-Referenz, weil Energiehüllkurven ausreichen; daher nicht blockiert durch den offenen Punkt Timing-Referenz.
    - Ergänzt `narrowband_decay_time` und ersetzt es nicht.
    - Die Kontrollinstanz prüft das Ergebnis gegen ISO-T20 je Position (phonometry).
  - *Vorabtest (ABGELEITET, 29.11.2026, nur Scratchpad):* reale Fahrzeugsätze, ISO-T20 per phonometry.
    - `36 neu` (7 Messungen) und `21` (10 Messungen): T20 bei 40–100 Hz streut nur um 1–7 %, die Bandpegel streuen um 6–18 dB.
    - `20` (6 Messungen): bei 79–100 Hz streut T20 um bis zu 25 %.
    - Grenze: Positionen bzw. Einstellungsänderungen sind in den Dateien nicht gekennzeichnet. Die Annahme ist damit nicht widerlegt, aber auch nicht belegt.
  - *Methode je Mode (Prototyp, 29.11.2026, nur Scratchpad; Literatur: Čurović et al. 2022, Measurement 196, 111223):* Morlet-CWT (FFT-basiert, n = 20 Zyklen) an synthetischen Moden mit 30 Zufallsphasen.
    - CWT: Medianfehler 0–10 %, P90 ≤ 23 %.
    - `narrowband_decay_time` (Terz-Hüllkurve): Median bis 65 %, P90 bis 128 % bei benachbarten Moden (4–7 Hz Abstand); kurze Abklingzeiten (80 Hz, 0,25 s) systematisch 42 % zu niedrig.
    - Plausibler Beitrag zur Bassabweichung gegenüber ISO-T20. Kandidat für Stufe 1 von Paket D (Abklingrate je Mode und Position); keine Kernänderung vor realen Daten.
- **Reale Messdaten:** Frühjahr 2027
- **Saxx-Hardware-Rundtest:** ab April 2027

## 1. Rollen & Zuständigkeiten

| Rolle | Aufgaben | Grenze |
|---|---|---|
| **Claude Sonnet, Review-Sitzung** (unabhängiger Reviewer, ab 28.11.2026 statt ChatGPT/Codex) | Neue Sitzung ohne Kontext der Arbeitssitzung, `/code-review medium <PR>`; Schnittstellenverträge (`filter_export.schema.json`), Tabellen-Spezifikationen, Offline-Validierungswerkzeuge und Checklisten erstellen/prüfen; Draft-PRs gegen Spezifikationen und diese Verfassung reviewen | Code-Reviews strikt read-only; keine Schreib- oder Merge-Rechte |
| **Claude Code** (Implementierer, Test-Ausführer) | Freigegebene Pakete im lokalen Git-Arbeitsbaum umsetzen, `pytest` ausführen, Review-Befunde beheben, Draft-PRs auf GitHub erstellen | Kein automatischer Arbeitsbeginn ohne Freigabe; kein stilles Refactoring geprüfter Funktionen/Tests |
| **Projektleiter** (Mensch) | Pakete freigeben, Vier-Augen-Review (Arbeitssitzung + Review-Sitzung) prüfen, finalen Merge durchführen | Einziger, der einen Merge in `main` freigibt und ausführt |

## 2. Ablauf je Arbeitspaket (Vier-Augen-Prinzip)
1. **Plan & Check (nur lesend):** Claude prüft den tatsächlichen lokalen Repository-Zustand, benennt die exakten Ansatzpunkte und wartet auf die ausdrückliche Freigabe des Projektleiters.
2. **Umsetzung & Test:** Claude implementiert das freigegebene Paket auf dem Arbeits-Branch ohne stilles Refactoring bestehender geprüfter Funktionen/Tests, führt betroffene `pytest`-Tests und vor dem **Draft-PR** die gesamte Test-Suite aus.
3. **Unabhängiges Review:** Eine neue Claude-Sonnet-Sitzung (nicht die Arbeitssitzung) prüft den Draft-PR read-only gegen diese `AGENTS.md` und die Spezifikationen und klassifiziert das Ergebnis eindeutig als `APPROVED`, `CHANGES_REQUIRED` oder `INCONCLUSIVE`.
4. **Abschluss:** Claude behebt eventuelle `CHANGES_REQUIRED`-Befunde; nach grünem Testlauf und `APPROVED`-Review erteilt der Projektleiter die Merge-Freigabe.

## 3. Git- & Sicherheitsregeln (verbindlich)
1. **Branch-Schutz:** Entwicklung ausschließlich auf Arbeits-Branches. Kein direkter Push in `main`; Merge in `main` ausschließlich durch den Projektleiter.
2. **Strikt `GET-only`:** `ReadOnlyRewClient` führt ausschließlich `GET`-Anfragen aus. Keine Schreib-, Sweep- oder Konfigurationsänderungen in REW auslösen.
3. **Do-No-Harm-Gate:** Die Prüflogik (`SAFE`, `UNSAFE`, `INCONCLUSIVE`) in `eq_solver.py` und `pipeline.py` bleibt unverändert; nicht freigegebene Zustände müssen Exporte blockieren.
4. **Datenschutz & `.gitignore`:** Niemals Original-Executables (`.exe`), Firmware-Dumps oder echte Subwoofer-Backups (`.datdsp`, `.datgrp`) committen oder in öffentliche Repositories laden. Tests nutzen ausschließlich synthetische Testvektoren.

## 4. Fachliche Architektur-Grenzen

### 4.1 `Spatial-Analyzer`
- **Feature-Freeze (README):** Bis reale Messdaten vorliegen (siehe Abschnitt 0), keine neuen Zusatz-Features im gehärteten Kern (z. B. Web-UIs, Audio-Player, eigenständige Offline-Utilities).
- **Einmal messen, getrennt adaptieren (`filter_export.json`):** Akustik- und EQ-Berechnung ausschließlich im Kern. Geräte-Adapter unter `spatial_analyzer/adapters/` übersetzen und validieren nur.
- **Filtertrennung:** KEF-L/R-Satellitenfilter (`eq_proposals_l/r`) dürfen niemals auf den Subwoofer exportiert werden.

### 4.2 `Saxx DS 120` (Hardware- & Binärgrenzen)
- **Hardware-Gate & keine Scheinvalidierung (verbindlich):** Ein bestandener Offline-Roundtrip ist ausdrücklich keine Hardwarevalidierung. `hardware_validated: false` bleibt strikt aktiv bis zum physischen Rundtest am Gerät.
- **Nachvollziehbare Quantisierung:** Exakte Lookup-Tabellen mit `244` Frequenz-, `181` Gain- und `79` Q-Stufen; Sollwert, Tabellenwert, Index und Abweichung (`Sollwert -> Tabellenwert`) müssen dokumentiert werden.
- **Filtertypen:** `EQ 1–9`: `PEQ`, `LS6`, `LS12`, `HS6`, `HS12`. `EQ 10–14`: ausschließlich `PEQ`.
- **Weichen & Phase:** `HPF`/`LPF`: `0 = aktiv`, `1 = Bypass`. Phase: `8` Stufen zu `45°` (`0°..315°`).
- **Template-Patching:** Alle `opaque / unmapped` Bytes (`11, 16, 21, 25, 27–33`, `146–169`, `210–211`) unverändert aus der Vorlage übernehmen. `Bytes 146–169` niemals als bewiesene Extra-EQs behandeln.

### 4.3 `Mosconi Pico 8/10` & `Smart 453` (`SMART453_BASS_SPEC.md`)
- **Trennung:** Die Smart-453-Fahrzeuganalyse bleibt konzeptionell im eigenständigen Top-Level-Namespace `smart453_bass/`. `spatial_analyzer/adapters/mosconi_pico/` dient zunächst nur als Gerätefähigkeits- und Validierungsmodul.
- **Gerätegrenzen:** Delay-Raster **`0,02 ms`** (nicht `0,01 ms`), `12/24 dB LR`-Weichen, max. `6 PEQs`/Kanal, Phase `0°/180°`, Hochtöner-HPF-Schutz `>= 2.500 Hz`.

