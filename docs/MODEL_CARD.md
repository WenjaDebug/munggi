# Model Card: Munggi Konkurs-Frühwarnung

Kurzbeschreibung des Modells nach dem Muster von *Model Cards for Model Reporting*
(Mitchell et al., 2019). Die aktuellen Kennzahlen stehen im automatisch erzeugten
[Auswertungsbericht](https://github.com/WenjaDebug/munggi/blob/results/reports/REPORT.md)
auf dem Branch `results`.

## Zweck

Munggi schätzt für jede im Handelsregister aktive Schweizer Firma die Wahrscheinlichkeit, dass
sie **innerhalb der nächsten 12 Monate in Konkurs geht**, ordnet sie einer Ratingklasse von
A (sehr tiefes Risiko) bis G (sehr hohes Risiko) zu und nennt die wichtigsten Gründe.

**Gedacht für:** Vorprüfung von Geschäftskunden und Lieferanten (Rechnungskauf, Limiten,
Vorkasse), Priorisierung im Debitorenmanagement, Monitoring eines Kreditportfolios,
volkswirtschaftliche Auswertungen (Konkursbarometer nach Kanton, Branche, Rechtsform).

**Nicht gedacht für:** Entscheide über Privatpersonen, automatische Ablehnungen ohne
menschliche Prüfung, Aussagen über einzelne Verwaltungsräte oder Geschäftsführer.

## Daten

| Quelle | Inhalt | Zeitraum |
| --- | --- | --- |
| SHAB, Rubrik HR (HR01, HR02, HR03) | Neueintragungen, Mutationen und Löschungen im Handelsregister, mit strukturierten Feldern und Volltext | 2019 bis heute |
| SHAB, Rubrik KK | Konkurspublikationen (vorläufige Anzeige, Schuldenruf, Einstellung, …) | ab 2019, vollständig ab Ende 2021 |
| SHAB, Rubrik SB | Betreibungen: Zahlungsbefehle, Pfändungen, Konkursandrohungen | ab Ende 2023 |

Alle Daten sind öffentlich und über die API des Amtsblattportals ohne Schlüssel abrufbar.
Weil die Konkurspublikationen erst ab Ende 2021 vollständig sind, beginnt das Training mit dem
dritten Quartal 2021.

## Zielgrösse (Label)

Konkurs innerhalb von 365 Tagen nach dem Bewertungszeitpunkt. Als Konkurs zählt die früheste
Meldung von: Handelsregister «Auflösung infolge Konkurs» oder Konkurspublikation mit der UID
der Firma (vorläufige Konkursanzeige, Schuldenruf, Einstellung mangels Aktiven,
Kollokationsplan, Schluss des Verfahrens). Bewertungszeitpunkte sind die Quartalsenden; jede
Firma erscheint ab ihrer ersten Meldung bis zum Quartal vor ihrem Konkurs.

## Merkmale

Alle Merkmale verwenden nur Informationen, die am Bewertungszeitpunkt bereits veröffentlicht
waren. Ereigniszähler laufen über Fenster von 3, 12 und 24 Monaten.

| Gruppe | Beispiele |
| --- | --- |
| Handelsregister-Ereignisse | Sitz-, Namens-, Zweck-, Adressänderungen, Liquidation, Art. 731b OR |
| Meldungstexte (de/fr/it) | Austritte, Leitungswechsel, Rücktritt der Revisionsstelle, c/o-Adresse, Hinweise auf Überschuldung oder Sanierung, Muster «Firmenbestattung» |
| Personen-Netzwerk | Personen mit früherem Konkurs oder Zwangsauflösung einer anderen Firma, Mandatszahl beim Eintritt, Anzahl Austritte |
| Ort | Firmen und Konkurse an derselben Adresse (mit Hausnummer), Konkursquote der Sitzgemeinde, Kanton |
| Betreibungen | Zahlungsbefehle, Pfändungen, Konkursandrohungen |
| Kapital | Kapitalhöhe, Liberierungsquote, Herabsetzungen und Erhöhungen |
| Zweck (Textmodell) | mehrsprachige Satz-Einbettung des Firmenzwecks: Zweck-Profil und eine von 48 Zweck-Gruppen, de/fr/it vergleichbar |
| Stammdaten | Rechtsform, Branche (aus dem Zweck), Länge der Zweckbeschreibung, Revisionsverzicht |
| Vorgeschichte | Jahre im SHAB nachweisbar, Tage seit der vorherigen Meldung |

## Modell und Training

* **Algorithmus:** Gradient Boosting (LightGBM), Vergleich mit logistischer Regression.
* **Unausgewogene Klassen:** Negative Beispiele werden fürs Training unterabgetastet, die
  Wahrscheinlichkeiten danach exakt auf die echte Basisrate zurückgerechnet.
* **Kalibrierung für heute:** Verschiebung auf der Logit-Skala, sodass das Modell im jüngsten
  vollständig beobachteten Quartal die dort gemessene Konkursrate trifft.
* **Parameterwahl** ausschliesslich auf einer Validierung mit anderen Firmen aus dem
  Trainingszeitraum.

## Evaluation

* **Zeitlich getrennter Test:** Training mit Bewertungszeitpunkten bis März 2024, Test ab
  März 2025. Damit endet jedes Trainings-Label, bevor der Test beginnt; kein Konkurs taucht in
  beiden Teilen auf.
* **Nur vollständig beobachtete Fenster:** Zeitpunkte, deren 12 Monate noch nicht vorbei
  sind, werden nicht bewertet.
* **Zweiter Zeitraum (Backtest)** zur Prüfung der Stabilität.
* **Stand 30.11.2026:** ROC-AUC 0.797, PR-AUC 0.154 (Basisrate 2.2 %, 1'707'880 Firmen-Zeitpunkte), Trefferquote im
  riskantesten 1 % 30 %, im riskantesten 10 % liegen 45 % aller Konkurse; Backtest ROC-AUC 0.804.
  Das Panel beginnt im 3. Quartal 2021 und umfasst damit auch ältere und ruhigere Firmen; der Test ist
  dadurch grösser und schwieriger als in früheren Läufen mit kürzerem Zeitraum.
* **Ablation** nach Merkmalsgruppen, Auswertung getrennt für aktive Firmen und Firmen in
  Liquidation, Kalibrierung je Ratingklasse, Nutzenrechnung in CHF.

## Ethische Überlegungen und Datenschutz

* Personen werden nur als **anonymer Hash** (Name, Vorname, Heimatort) gespeichert und nur
  zur Verknüpfung von Firmen verwendet. Es gibt keine Personenliste und keine Bewertung von
  Personen; Ergebnisse nennen nie Namen von Personen.
* **Nationalität, Herkunft und Wohnsitz** von Personen werden bewusst nicht als Merkmal
  verwendet, auch wenn sie im Text stehen.
* Eine hohe Einstufung ist ein **Hinweis zur Prüfung**, kein Urteil: Auch in Klasse G
  überlebt ein Teil der Firmen die nächsten 12 Monate.
* Risikolisten mit Firmennamen werden nicht veröffentlicht; öffentlich sind nur Kennzahlen
  und Aggregate.

## Grenzen

* Keine Bilanz-, Zahlungs- oder Bonitätsdaten; das Modell sieht nur, was im SHAB steht.
* Bewertet werden Firmen mit mindestens einer Handelsregister-Meldung seit 2019.
* Betreibungsdaten liegen erst ab Ende 2023 vor und tragen deshalb im Training noch wenig bei.
* Konkurswellen oder Gesetzesänderungen können die Basisrate verschieben; deshalb wird bei
  jedem Lauf neu kalibriert und der Backtest mitgeliefert.
