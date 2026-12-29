# Paket D: Hörbarkeit des Nachklingens je Mode (Fazenda et al. 2015)

Freigabe Nutzer „Fazenda frei“, 30.11.2026. Modul: `spatial_analyzer/modal_audibility.py`, Tests: `tests/test_modal_audibility.py`.

## Was es ist

Eine **Zusatzinformation** zu jeder Mode, die der Modalfit findet. Ihr T60 wird mit der Wahrnehmungsschwelle für modales Nachklingen verglichen. Daraus folgt eine von fünf Einstufungen: unter Schwelle, über Schwelle, unsicher, keine Schwelle, nicht bewertbar.

**Was es nicht ist:** Es ist keine EQ-Entscheidung und kein Kriterium. K1–K3 bleiben unverändert. Die Schwelle betrifft nur das hörbare Ausklingen. Eine Mode unter der Schwelle kann trotzdem eine hörbare Pegelüberhöhung erzeugen. Der Schluss „unter der Schwelle braucht es keinen PEQ“ ist deshalb **falsch**.

## Quelle und Zahlen

Fazenda, Stephenson, Goldberg, JASA 137(3), 1088–1098 (2015), DOI 10.1121/1.4908217. Die Zahlen stammen aus Abschnitt VII der Autorenfassung (Universität Huddersfield).

- **Definition im Paper:** „Modal decay“ ist die Zeit, bis eine einzelne Resonanz nach dem Ende der Anregung um 60 dB abgefallen ist. Das entspricht `ModalComponent.t60_s`.
- **Musik** (Standard, praxisnah): 0,51 s bei 63 Hz, 0,30 s bei 125 Hz, 0,12 s bei 250 Hz.
  - Gemittelt über 2 Musikstücke und 75/85 dB SPL, 10 Hörer.
  - Gemessen mit kumulativer Grenzfrequenz. Die 63-Hz-Schwelle gilt laut Paper bis 63 Hz.
  - Unter 63 Hz wird sie nach unten durch die künstliche Kurve begrenzt. Die Musikschwelle ist laut Paper die tolerantere, also nie niedriger als die künstliche; bei 32 Hz liegt diese schon bei 0,9 s. Unter 32 Hz: keine Schwelle.
- **Künstlich** (ungünstigster Fall, Einzeltöne ohne Maskierung; 16 ausgewertete Hörer; Mittelwerte aus 70 und 85 dB SPL, 32 Hz nur bei 85 dB): 0,9 s bei 32 Hz, 0,3 s bei 63 Hz, 0,27 s bei 100 Hz, 0,18 s bei 150 Hz, 0,17 s bei 200 Hz.
- **Interpolation:** zwischen den Stützstellen linear über log(Frequenz). Das ist eine eigene Annahme, das Paper nennt nur die Stützstellen.
- **Außerhalb des gemessenen Bereichs:** „keine Schwelle“.

## Regeln (fail-closed)

- Nicht bestätigte Mode oder kein T60: **nicht bewertbar**.
- Mit Vertrauensintervall wird nur eindeutig eingestuft, wenn das Intervall die Schwelle nicht einschließt. Sonst gilt: **unsicher**.

## Grenzen der Studie

- Wiedergabe über Kopfhörer.
- Simulierter Quaderraum; bis zur Grenzfrequenz hatten alle Moden die gleiche Abklingzeit.
- Wenige Hörer, und das Musikstück hatte einen signifikanten Einfluss.
- Die Schwelle beschreibt „für die Mehrheit der Hörer unhörbar“, nicht „für jeden“.

## Probe an ISOBEL (Gesamtfits, Musikschwelle)

| Raum | Moden | über Schwelle | unter Schwelle | unsicher |
|---|---|---|---|---|
| Listening Room (hallig) | 69 | 65 | 0 | 4 |
| Room B (bedämpft) | 19 | 10 | 9 | 0 |
| VR Lab | 7 | 2 | 1 | 4 |
| Product Room | 6 | 5 | 0 | 1 |

Plausibel: Im halligen Raum klingt praktisch jede Mode hörbar nach, im bedämpften ein Teil nicht.

**Einschränkung:** Der Fit findet vor allem kräftige, lang ausklingende Moden. Die Zählung ist also zugunsten von „über Schwelle“ verzerrt.
