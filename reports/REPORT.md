# Munggi – Auswertungsbericht

Automatisch erzeugt bei jedem Modelllauf. Alle Zahlen stammen aus einem **zeitlich getrennten Test**: Das Modell wurde mit Bewertungszeitpunkten von 2021-09-30 bis 2024-03-31 trainiert und auf Firmen-Zeitpunkten ab 2025-03-31 geprüft, deren 12-Monats-Fenster vollständig beobachtet ist.

## Kernergebnis

| Kennzahl | Wert | Vergleich |
|---|---|---|
| Firmen-Zeitpunkte im Test | 1'707'880 |  |
| Konkurse innert 12 Monaten | 38'380 | Basisrate 2.25 % |
| ROC-AUC | 0.797 | Logit-Baseline 0.759 |
| PR-AUC | 0.154 | Logit-Baseline 0.125 |
| Trefferquote oberstes 1 % | 29.7 % | 13.2× Basisrate |
| Anteil Konkurse im obersten 10 % | 45 % |  |
| Nur aktive Firmen (ohne Liquidation): ROC-AUC | 0.795 | PR-AUC 0.139 |

**Stabilität:** Mit gleichem Verfahren auf einem früheren Zeitraum (Training bis 2023-09-30, Test ab 2024-09-30) erreicht das Modell ROC-AUC 0.804 und PR-AUC 0.156.

**Je Test-Quartal:** 2025-03-31: AUC 0.801, 2025-06-30: AUC 0.796, 2025-09-30: AUC 0.794

![Auswertung](evaluation.png)

## Ratingskala

Jede Firma erhält eine Klasse von **A** (sehr tiefes Risiko) bis **G** (sehr hohes Risiko). Entscheidend ist, dass die tatsächliche Konkursrate von Klasse zu Klasse steigt und zur Vorhersage passt:

| Klasse | Risiko | Anteil Firmen | vorhergesagt | tatsächlich | Anteil aller Konkurse |
|---|---|---|---|---|---|
| A | sehr tief | 38.0 % | 0.26 % | 0.45 % | 7.6 % |
| B | tief | 23.0 % | 0.72 % | 1.22 % | 12.5 % |
| C | eher tief | 19.0 % | 1.42 % | 2.16 % | 18.3 % |
| D | mittel | 11.9 % | 2.77 % | 3.99 % | 21.1 % |
| E | erhöht | 5.3 % | 5.45 % | 7.37 % | 17.5 % |
| F | hoch | 1.8 % | 10.85 % | 13.30 % | 10.9 % |
| G | sehr hoch | 0.9 % | 29.45 % | 31.74 % | 12.0 % |

![Ratingklassen](rating.png)

Für die heutige Bewertung wird das Modell auf die jüngste beobachtete Konkursrate kalibriert (Quartal 2025-09-30: 2.32 %), weil die Konkurszahlen seit 2023 steigen.

## Validierung wie bei einem Bank-Rating

**Trennschärfe:** Gini 0.593, Kolmogorov-Smirnov 0.436. Der 95-%-Bereich des Gini liegt bei 0.587 bis 0.600 (Bootstrap über Firmen, 200 Ziehungen).

**Kalibrierung je Klasse:** Die Vorhersagen sind wie im Betrieb auf die zuletzt bekannte Konkursrate vor dem Test (1.53 %) eingestellt. Grün heisst, die vorhergesagte Rate liegt im 95-%-Bereich der tatsächlichen; gelb, sie weicht höchstens um den Faktor 1.5 ab.

| Klasse | Firmen-Zeitpunkte | vorhergesagt | tatsächlich | 95-%-Bereich |  |
|---|---|---|---|---|---|
| A | 678'041 | 0.25 % | 0.47 % | 0.46 % bis 0.49 % | rot |
| B | 390'607 | 0.72 % | 1.29 % | 1.25 % bis 1.32 % | rot |
| C | 317'815 | 1.42 % | 2.22 % | 2.17 % bis 2.27 % | rot |
| D | 193'759 | 2.77 % | 4.17 % | 4.08 % bis 4.26 % | rot |
| E | 84'959 | 5.44 % | 7.70 % | 7.53 % bis 7.88 % | gelb |
| F | 29'191 | 10.85 % | 13.82 % | 13.43 % bis 14.22 % | gelb |
| G | 13'508 | 29.52 % | 32.81 % | 32.02 % bis 33.61 % | gelb |

**Stabilität:** Der Population Stability Index der Klassenverteilung zwischen 2025-03-31 und 2025-09-30 beträgt 0.001 (stabil; unter 0.10 gilt als stabil). Von Quartal zu Quartal bleiben 88 % der Firmen in ihrer Klasse und 99 % höchstens eine Klasse daneben; 0.9 % verschlechtern sich um zwei oder mehr Klassen.

**Vorwarnzeit:** Wie viele der späteren Konkurse waren schon auffällig, je nachdem wie weit der Konkurs noch entfernt war?

| Konkurs in | Fälle | bereits in Klasse E bis G | im riskantesten Zehntel |
|---|---|---|---|
| 0 bis 3 Monate | 8'893 | 46 % | 50 % |
| 3 bis 6 Monate | 9'710 | 42 % | 47 % |
| 6 bis 12 Monate | 19'777 | 37 % | 42 % |

Zum Vergleich: Von allen Firmen stehen 8.0 % in Klasse E bis G.

**Teilgruppen:** Das Modell soll in allen Sprachregionen, Rechtsformen und Altersgruppen ähnlich gut trennen.

|  | Gruppe | Firmen-Zeitpunkte | tatsächlich | vorhergesagt | ROC-AUC |
|---|---|---|---|---|---|
| Sprachregion | Deutschschweiz | 1'143'141 | 2.18 % | 1.59 % | 0.815 |
| Sprachregion | Romandie | 464'216 | 2.35 % | 1.61 % | 0.756 |
| Sprachregion | Tessin | 100'523 | 2.58 % | 1.82 % | 0.767 |
| Rechtsform | Aktiengesellschaft | 614'385 | 1.67 % | 1.15 % | 0.809 |
| Rechtsform | Einzelunternehmen | 317'647 | 1.99 % | 1.39 % | 0.725 |
| Rechtsform | Genossenschaft | 19'500 | 0.42 % | 0.18 % | 0.742 |
| Rechtsform | GmbH | 609'288 | 3.39 % | 2.47 % | 0.776 |
| Rechtsform | Kollektivgesellschaft | 22'693 | 1.12 % | 0.87 % | 0.715 |
| Rechtsform | Stiftung | 49'684 | 0.31 % | 0.17 % | 0.856 |
| Rechtsform | Verein | 31'603 | 1.11 % | 0.57 % | 0.745 |
| Rechtsform | Zweigniederlassung | 32'262 | 0.37 % | 0.54 % | 0.660 |
| Rechtsform | Zweigniederlassung einer ausländischen Firma | 7'754 | 2.81 % | 2.01 % | 0.804 |
| Alter | 2 bis 5 Jahre | 375'876 | 2.94 % | 2.30 % | 0.784 |
| Alter | 5 bis 10 Jahre | 148'013 | 2.82 % | 1.85 % | 0.772 |
| Alter | bis 2 Jahre | 296'635 | 2.20 % | 1.74 % | 0.802 |

## Wie bald? Risiko nach Zeithorizont

Neben 12 Monaten schätzt Munggi auch, ob ein Konkurs schon innert 3 oder 6 Monaten kommt. Für Debitoren zählt «bald» besonders: Eine Lieferung auf Rechnung ist meist nach 30 bis 90 Tagen fällig.

| Horizont | Konkursrate | ROC-AUC | PR-AUC | Anteil Konkurse im obersten 10 % |
|---|---|---|---|---|
| 3 Monate | 0.52 % | 0.818 | 0.077 | 51 % |
| 6 Monate | 1.09 % | 0.810 | 0.113 | 49 % |
| 12 Monate | 2.25 % | 0.797 | 0.154 | 45 % |

## Was das Modell nutzt

Ablation: Das Modell wird ohne jeweils eine Merkmalsgruppe neu trainiert. Je grösser der Verlust, desto wichtiger die Gruppe.

| ohne Gruppe | Merkmale | ROC-AUC | PR-AUC | Δ PR-AUC |
|---|---|---|---|---|
| Personen-Netzwerk | 14 | 0.778 | 0.131 | -0.023 |
| Adresse und Gemeinde | 6 | 0.785 | 0.140 | -0.014 |
| Meldungstexte | 29 | 0.795 | 0.149 | -0.005 |
| Zweck und Branche | 11 | 0.788 | 0.152 | -0.002 |
| Kapital | 6 | 0.796 | 0.152 | -0.002 |
| Dienstleister-Risiko | 6 | 0.796 | 0.152 | -0.002 |
| Vorgeschichte | 2 | 0.797 | 0.153 | -0.001 |
| Konkurswelle im Umfeld | 1 | 0.798 | 0.154 | -0.000 |
| Betreibungen (SB) | 9 | 0.797 | 0.154 | +0.000 |
| Mantel-Muster und Alter | 7 | 0.797 | 0.155 | +0.001 |

![Ablation](ablation.png)

**Wichtigste Einzelmerkmale (Anteil am Gain):** Zweck-Gruppe (Textmodell) 14 %, Anteil Personen mit früherem Firmenkonkurs 7 %, Kanton 6 %, Branche 6 %, Aktive Personen (seit Datenbeginn eingetragen) 5 %, Kapital 5 %, Auflösungen Art. 731b OR 24 Mt. 5 %, Konkurse an derselben Adresse 5 %, Ohne eigene Geschäftsadresse 4 %, Auflösungen Art. 731b OR 12 Mt. 4 %

![Merkmale](feature_importance.png)

## Wirtschaftlicher Nutzen (Beispielrechnung)

Ein Lieferant mit 10'000 Geschäftskunden prüft die riskantesten Kunden genauer (Vorkasse, Limiten). Annahmen: offene Forderung CHF 10'000 je Kunde, 90 % Ausfall im Konkurs, 50 % davon vermeidbar, CHF 50 Prüfaufwand je Kunde. Grundlage: aktive Firmen.

| geprüft | Kunden | erkannte Konkurse | bei Zufallsauswahl | Nettonutzen |
|---|---|---|---|---|
| oberste 1 % | 100 | 28 | 2 | CHF 120'057 |
| oberste 5 % | 500 | 70 | 11 | CHF 288'402 |
| oberste 10 % | 1000 | 99 | 22 | CHF 396'830 |

## Konkursbarometer (Testzeitraum)

**Rechtsform** (höchste Raten zuerst)

| Rechtsform | Firmen-Zeitpunkte | tatsächlich | vorhergesagt |
|---|---|---|---|
| GmbH | 609'288 | 3.39 % | 2.47 % |
| Zweigniederlassung einer ausländischen Firma | 7'754 | 2.81 % | 2.01 % |
| Einzelunternehmen | 317'647 | 1.99 % | 1.39 % |
| Aktiengesellschaft | 614'385 | 1.67 % | 1.15 % |
| Kommanditgesellschaft | 1'486 | 1.55 % | 0.49 % |
| Kollektivgesellschaft | 22'693 | 1.12 % | 0.87 % |
| Verein | 31'603 | 1.11 % | 0.57 % |
| Genossenschaft | 19'500 | 0.42 % | 0.18 % |

**Branche** (höchste Raten zuerst)

| Branche | Firmen-Zeitpunkte | tatsächlich | vorhergesagt |
|---|---|---|---|
| gastro | 71'011 | 5.08 % | 3.55 % |
| reinigung | 26'986 | 4.65 % | 3.49 % |
| bau | 103'541 | 4.30 % | 3.46 % |
| transport | 38'748 | 3.46 % | 2.47 % |
| auto | 41'695 | 2.81 % | 1.96 % |
| handel | 228'513 | 2.64 % | 1.77 % |
| beauty | 30'888 | 2.23 % | 1.60 % |
| it | 58'231 | 2.07 % | 1.34 % |

**Kanton** (höchste Raten zuerst)

| Kanton | Firmen-Zeitpunkte | tatsächlich | vorhergesagt |
|---|---|---|---|
| AR | 12'815 | 3.85 % | 2.84 % |
| ZG | 103'458 | 3.22 % | 2.49 % |
| GE | 135'994 | 2.88 % | 1.81 % |
| SO | 38'519 | 2.70 % | 1.85 % |
| BS | 42'958 | 2.62 % | 1.91 % |
| TI | 100'523 | 2.58 % | 1.82 % |
| TG | 47'006 | 2.53 % | 1.19 % |
| BL | 42'365 | 2.31 % | 1.50 % |

## Grenzen

- Grundlage sind nur öffentliche SHAB-Meldungen (Handelsregister ab 2019, Konkurse vollständig ab Ende 2021, Betreibungen ab Ende 2023). Bilanzen, Zahlungsverhalten und Bonitätsdaten fehlen.
- Bewertet werden Firmen mit mindestens einer Handelsregister-Meldung seit 2019.
- Die Wahrscheinlichkeiten sind Schätzungen für Gruppen ähnlicher Firmen, kein Urteil über eine einzelne Firma. Auch in Klasse G überlebt ein Teil der Firmen.
- Personen fliessen nur anonymisiert (Hash) und nur als Firmenmerkmal ein. Herkunft oder Nationalität von Personen werden bewusst nicht verwendet.
