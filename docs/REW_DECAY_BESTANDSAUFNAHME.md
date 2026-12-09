# Bestandsaufnahme: Abkling-Daten aus REW (Stand 07.12.2026)

Zweck: Bevor neue Abkling-Kennwerte entstehen, wird geklärt, was REW (Dateien und API) liefert
und was der Spatial-Analyzer davon schon nutzt. **Kein neuer Code.** Geprüft gegen REW 5.40 Beta 154
(API 0.9.9, `/doc.json`) und die 13 Wohnzimmer-Dateien in `REW Wohnzimmer` (48 Messungen, 46 mit IR).

## 1. Was steht in einer `.mdat`?

| Inhalt | Vorhanden | Vom Spatial-Analyzer genutzt |
|---|---|---|
| Impulsantwort (`IRData.ir`, volle Länge, hier 2,73 s; 48 kHz bzw. dezimiert 3/6 kHz) | ja | ja |
| IR-Fenster (`WindowSettings`: Typ, Vor-/Nachlauf) | ja | nein |
| REW-Pegelkennwerte `signalToNoisedB`, `signaldBFS`, `noiseAndNHDdBFS` | ja | nein |
| RT60-Filtereinstellung (`OctaveFilterSettings`: Ordnung 6, nicht nullphasig) | ja | nein |
| Waterfall, Spektrogramm, RT60-/ISO-3382-Ergebnisse | **nein** | – |
| Raummaße (`roomLength/Width/Height`) | ja, aber Einstellung der REW-Raumsimulation (hier 5,0 × 4,0 × 2,4 m) | nein, nicht als Messdatum verwenden |

Waterfall und RT60 rechnet REW bei der Anzeige jedes Mal neu aus der IR. In der Datei gibt es dafür
nichts zu holen. Die IR ist die einzige Rohquelle, und sie ist vollständig vorhanden.

## 2. Was liefert die REW-API?

| Endpunkt | Inhalt | Bewertung |
|---|---|---|
| `GET /measurements/{id}/impulse-response` | IR | wird genutzt |
| `GET /measurements/{id}/rt60?octaveFrac=n` | je Band: EDT, T20, T30, Topt, T60M, C50, C80, Cxx, D50, TS | nicht genutzt; **kein Gültigkeits- oder Dynamikfeld** |
| `GET /measurements/{id}/rt60-settings` | Filterordnung, nullphasig, zeitumgekehrt | nicht genutzt |
| `GET /measurements/{id}/ir-windows` | Fensterung | genutzt |
| Waterfall / Spektrogramm | **kein Datenendpunkt**, nur Auswahllisten (Fenster, Amplitude) | nicht abrufbar |

Beleg für das fehlende Gültigkeitsfeld: Eine Sinus-Messung in der aktuellen REW-Liste liefert bei
50 Hz (Terz) EDT 63 s, T20 14 s, T30 9,5 s, Topt 27 s, ohne Warnung. REW-RT60 bleibt deshalb keine
Referenz (siehe `REW_540_HINWEISE.md`, Punkt 5).

## 3. Was eignet sich in den Wohnzimmer-Daten?

- Alle 46 IR-Messungen: UMIK-1 (WASAPI exklusiv), REW 5.40, 48 kHz.
- REW-Störabstand (breitbandig): min 26,7 dB, Median 32,0 dB, max 40,9 dB. Das reicht für T20 nach
  ISO 3382 knapp oder gar nicht (Auswertebereich bis −25 dB plus 10 dB Abstand zum Rauschen). Der
  Abstand je Band ist nicht bekannt und muss aus der IR selbst bestimmt werden.
- **Quellen:** Alles sind Summenmessungen (L+R mit Saxx, Phasen- und EQ-Varianten). Einzelmessungen
  von KEF links, KEF rechts und Saxx **fehlen**.
- **Positionen:** Laut Titeln und Bassdiagnose vom 05.12. wurde nur am Hörplatz gemessen. Ein
  Positionsvergleich ist mit den Altdaten **nicht möglich**.

## 4. Vorgeschlagene Kennwerte gegen den Datenstand

| Kennwert | Quelle | Mit Altdaten machbar? |
|---|---|---|
| `decay_slope_early` / `decay_slope_late` | eigene Rechnung aus IR. REW-EDT/T20/T30 gibt es nur je Terz, nicht je Mode und ohne Gültigkeitsangabe | ja, eine Position. Direkter Bezug zu #92 (Fit ab −5 dB gegen ab −10 dB) |
| `decay_linearity` | eigene Rechnung (Schroeder-Krümmung), REW liefert nichts | ja |
| `decay_noise_floor_margin` | eigene Rechnung je Band; REW hat nur den Breitbandwert | ja; nötig als Gate für „nicht beurteilbar“ |
| `decay_position_consistency` | mehrere Positionen | **nein**; Messsitzung BD liefert 5 Positionen (BD-01..05, Summe) |
| Quellenvergleich KEF L / KEF R / Saxx | Einzelmessungen | **nein**; ab Messsitzung BD: BD-01L/R/S am Hörplatz (Nutzerentscheidung 07.12.2026) |

## 5. Folgerungen

1. Grundlage ist die IR aus `.mdat`/API. Waterfall und RT60 von REW werden nicht übernommen;
   Zeit-Frequenz-Daten rechnet der Analyzer selbst.
2. Den REW-Störabstand (`signalToNoisedB`) kann der Import ohne Risiko übernehmen und als Hinweis
   ausgeben. Er ersetzt aber keine Bandprüfung.
3. Jeder neue Abkling-Kennwert braucht den Ausgang „nicht beurteilbar“ (zu wenig Dynamik, überlagerte
   Moden, abgeschnittene IR). Er ist keine Qualitätsnote.
4. Messplan BD (Profil `bassdiagnose`, `guided_session.py`), Stand nach Nutzerfreigabe 07.12.2026:
   Positionen BD-01..05 bei konstantem EQ; am Hörplatz BD-01L/R (nur KEF links/rechts, Saxx am Saxx
   stumm), BD-01K (nur KEF), BD-01W (Wiederholung Gesamt) für die komplexe Differenz
   Saxx = Gesamt − nur KEF (B–A–B), BD-01ROH (alle Saxx-EQs Bypass), BD-01V (Mikrofon 15 cm
   Richtung Flurseite: Empfindlichkeit der 24–27-Hz-Kerbe auf die Position); Nahfeld BD-06B (nur EQ1
   Bypass) zur Klärung der 28-Hz-Resonanz (Raum oder Quelle). Timing-Referenz bei allen Sweeps, eine
   Wiederholung (REW sperrt Mehrfach-Sweeps mit Timing-Referenz und USB-Mikro; Korrektur 08.12.2026). Der frühere Schritt BD-01S (KEF-Highpass auf Maximum) ist entfallen: Er hätte
   die KEF-Weiche verändert und eine Rekonstruktion unmöglich gemacht.
4a. Vektormittelung als Rückfallweg (Entscheidung 09.12.2026, vor eigenen Daten festgelegt):
   - Standard bleibt ein Sweep je Position. Rauschabstand kommt über die Sweeplänge.
   - Rückfall nur, wenn der Probe-Sweep im Band 25–100 Hz zu wenig Rauschabstand hat oder Störgeräusche
     einzelne lange Sweeps unbrauchbar machen. Dann N = 4 einzelne Sweeps, jeder mit akustischer
     Timing-Referenz, danach Vektormittelung (wie, steht weiter unten: selbst gebildet, nicht mit
     REWs Befehl).
     Die Einzelmessungen bleiben in der .mdat.
   - Gewinn höchstens 10·log10(4) = 6 dB, genauso viel wie ein viermal längerer Sweep. Der eigentliche
     Vorteil: Ein gestörter Einzelsweep lässt sich verwerfen.
   - Annahme nur, wenn die vier komplexen Antworten in 25–100 Hz (nur Frequenzen mit Störabstand
     ≥ 20 dB) paarweise innerhalb von 0,5 dB und 10° liegen. Sonst keine Mittelung: Es wird die
     Einzelmessung mit dem besten Störabstand verwendet, der Ausreißer wird protokolliert.
   - Keine nachträgliche Ausrichtung (weder am Hauptmaximum noch per Kreuzkorrelation oder
     Bruchteil-Sample-Verschiebung): Die Zeitbasis kommt allein aus der akustischen Referenz. Eine
     Verschiebung ist ein Befund, keine Korrektur. Die 10°-Grenze bei 100 Hz entspricht 0,28 ms; ein
     Sample bei 48/96 kHz (21/10 µs) macht dort unter 1° aus, Sub-Sample-Korrektur ist im Bass unnötig.
   - Mit dem Mittel wird die Streuung der Einzelmessungen je Frequenz (Betrag, Phase) ausgegeben.
   - Der 0,5-dB-Vergleich braucht IRs ohne Peak-Normierung. `/impulse-response` liefert sie
     normiert (belegt beim mdat-Abgleich). Quelle ist deshalb der eigene .mdat-Leser (`mdat.py`,
     Samples gegen die API bis auf die Normierung < 1e-7, Startzeit exakt) oder die API mit
     `normalised=false` (live belegt, siehe unten).
   - Das Prüfskript dafür entsteht erst mit echten Daten und unabhängig vom Analyzer-Kern.
     autosound-tuning-skill (`resonalyze_ir.py`) ist keine Vorlage, weil es nur Loopback-Referenz annimmt.
   - Der Modalfit läuft auf Einzelmessung und Mittel. Das Mittel ersetzt die Einzelmessung nur, wenn
     Modenfrequenzen und T60 innerhalb der Konfidenzintervalle übereinstimmen.
   - Live belegt am 09.12.2026 (REW 5.40 Beta 154, API 0.9.9, Schema `GET /doc.json`):
     `GET /measurements/process-commands` listet „Vector average“. `POST /measurements/process-measurements`
     mit `{"processName": "Vector average", "measurementUUIDs": [...]}` (oder `measurementIndices`)
     antwortet 202; `GET /measurements/process-result` nennt Index und UUID der neuen Messung.
     Test: Mittel einer Messung mit sich selbst = Original (gleiche Länge, Peak-Sample gleich,
     max. Abweichung 1e-3 relativ zum Peak, Startzeit 2e-8 s verschoben). Die Summary der neuen
     Messung hat KEIN `timingReference` (die IR-Antwort nennt sie noch); `notes` nennt die Quellen.
     Folge: Die Timing-Referenz wird aus den vier Einzelmessungen belegt, nicht aus dem Mittel.
   - Zweiter Live-Test (09.12.2026, Kopie von TREF.mdat vom 29.11., Messung mit akustischer Referenz,
     mit sich selbst gemittelt): Das REW-Mittel ist die GEFENSTERTE IR (aktuelles IR-Fenster,
     hier 125/500 ms Tukey). Außerhalb des Fensters ist es null, innerhalb gleicht es der
     `windowed=true`-IR. Die IR-Antwort meldet danach „Keine Timing-Referenz“, die Verzögerung fehlt.
     Ein Mittel aus Messungen mit und ohne Referenz läuft ohne Warnung durch.
   - Entscheidung daraus: Das Mittel wird selbst gebildet, als Mittelwert der vier ungefensterten,
     nicht normierten IRs auf ihrer gemeinsamen Zeitachse (`startTime`). Wegen der Linearität ist das
     dieselbe Vektormittelung, aber ohne Fensterung, die den Bassabfall abschneidet. REWs
     „Vector average“ dient nur als Gegenprobe, mit identischem Fenster auf beiden Seiten.
     Voraussetzung: alle vier IRs mit akustischer Referenz, gleiche Abtastrate, gleiche Länge und
     `startTime`-Unterschied unter einem Sample, sonst keine Mittelung.
   - `normalised=false` an `/impulse-response` ist live belegt: gleiche Länge und Startzeit, nur ein
     konstanter Faktor (Abweichung 2e-8).
   - Kein Code aus Drittprojekten übernehmen (koltyj/REW-mcp hat ein offenes Audit wegen veralteter
     Endpunkte).
   - REW Multi-Input (Vektormittelung über Eingänge) ist kein Ersatz, weil es ein anderes Interface
     statt des UMIK-1 braucht.
5. Entscheidung zu #92 bleibt wie dort festgelegt: erst nach der Heimmessung, gegen bekannte Wahrheit.
