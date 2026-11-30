# Munggi

**Early warning for Swiss company insolvencies.**

Murmeltiere (schweizerdeutsch *Munggi*) halten Wache und pfeifen, bevor die Gefahr da ist.
Munggi tut dasselbe für Debitoren und Kreditportfolios: Es liest jede Meldung im
Schweizerischen Handelsamtsblatt (SHAB) und schätzt für jede aktive Firma die
Wahrscheinlichkeit eines Konkurses in den nächsten 12 Monaten, ordnet sie einer
Ratingklasse von **A** (sehr tiefes Risiko) bis **G** (sehr hohes Risiko) zu und sagt,
**warum**.

> **Website:** [wenjadebug.github.io/munggi](https://wenjadebug.github.io/munggi/). Munggi bewertet
> täglich alle Schweizer Firmen, zeigt öffentlich aber bewusst keine einzelnen echten Firmen: Die
> Firmensuche verwendet erfundene Beispielfirmen, echt sind nur Durchschnittswerte über grosse
> Gruppen und der Rückblick auf gelöschte Konkursfirmen. Warum, steht unter
> [Über Munggi](https://wenjadebug.github.io/munggi/#info).

## Ergebnisse auf einen Blick

Zeitlich getrennter Test: trainiert mit Daten bis März 2024, geprüft an allen Firmen ab
März 2025, deren 12-Monats-Fenster vollständig beobachtet ist.

<!-- RESULTS:START -->
| Kennzahl | Munggi | Zum Vergleich |
| --- | --- | --- |
| Firmen-Zeitpunkte im Test | 1'707'880 | Konkursrate 2.25 % |
| ROC-AUC | **0.797** | logistische Regression 0.759 |
| PR-AUC | **0.154** | Zufall 0.022 |
| Trefferquote im riskantesten 1 % | **30 %** | 13.2-mal die Basisrate |
| Anteil Konkurse im riskantesten 10 % | **45 %** | Zufall 10 % |
| nur aktive Firmen (ohne Liquidation) | AUC 0.795 | PR-AUC 0.139 |
| Backtest, anderer Zeitraum (ab 2024-09) | AUC 0.804 | PR-AUC 0.156 |

**Ratingklassen im Test:** Die Klassen trennen das Risiko um den Faktor 71. Weil die Konkurse seit 2024 zunehmen, liegen die tatsächlichen Raten etwas über den vorhergesagten; für das heutige Rating wird darum auf die jüngste gemessene Rate kalibriert.

| Klasse | A | B | C | D | E | F | G |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Anteil Firmen | 38.0 % | 23.0 % | 19.0 % | 11.9 % | 5.3 % | 1.8 % | 0.9 % |
| vorhergesagt (vor Kalibrierung) | 0.3 % | 0.7 % | 1.4 % | 2.8 % | 5.5 % | 10.8 % | 29.5 % |
| tatsächlich | 0.4 % | 1.2 % | 2.2 % | 4.0 % | 7.4 % | 13.3 % | 31.7 % |

**Wirtschaftlich:** Prüft ein Portfolio von 10'000 Geschäftskunden mit je CHF 10'000 Forderung die riskantesten 5 %, erkennt es 70 statt 11 Konkurse; Nettonutzen nach Prüfkosten rund CHF 288'402 pro Jahr (Annahmen im Bericht).
<!-- RESULTS:END -->

**Rückblick an echten Fällen:** Von 1'169 AG, GmbH und Genossenschaften, die seit April 2025 in
Konkurs gingen und inzwischen gelöscht sind, stufte das Evaluationsmodell (trainiert bis März 2024)
43 % schon 9 bis 12 Monate vorher unter die riskantesten 10 % aller Firmen ein. 30 zufällig
gezogene Fälle mit Verlauf und Begründung zeigt die Website (`scripts/export_retro.py`). Firmen,
deren Name einen Personennamen oder Initialen enthält, sind ausgelassen.

Alle Tabellen und Grafiken stehen im
[Auswertungsbericht](https://github.com/WenjaDebug/munggi/blob/results/reports/REPORT.md), der
bei jedem Lauf neu erzeugt wird. Methode, Daten und Grenzen beschreibt die
[Model Card](docs/MODEL_CARD.md).

<p align="center">
  <img src="docs/img/evaluation.png" width="88%" alt="ROC, Precision-Recall, Lift und Kalibrierung"><br>
  <img src="docs/img/rating.png" width="44%" alt="Ratingklassen: vorhergesagte und tatsächliche Konkursrate">
  <img src="docs/img/ablation.png" width="44%" alt="Beitrag der Merkmalsgruppen">
</p>

## Was Munggi ausgibt

<p align="center">
  <img src="docs/img/app.png" width="88%" alt="Munggi-App: Firma prüfen mit Klasse, Risiko in 3, 6 und 12 Monaten, Begründungen und Verlauf">
  <br><sub>Die App im Vorführmodus mit erfundenen Beispielfirmen.</sub>
</p>

Für jede Firma:

* **Ratingklasse A bis G** und die Konkurswahrscheinlichkeit in **3, 6 und 12 Monaten**,
* die **drei stärksten Gründe** in ganzen Sätzen und den stärksten **entlastenden** Faktor,
  zum Beispiel «An derselben Adresse gingen bereits 6 Firmen in Konkurs» oder «1 verbundene
  Firma (gleiche Personen) in Konkurs in den letzten 12 Monaten»,
* den **Verlauf** der letzten acht Quartale,
* die **Belege**: alle Meldungen der Firma als Zeitleiste mit Link zur Originalpublikation,
* die Wahrscheinlichkeit, dass ein Konkurs **ohne Aktiven** endet, und daraus für ein ganzes
  Portfolio den **erwarteten Verlust in Franken**.

Die App (`streamlit run src/munggi/app/streamlit_app.py`) hat drei Bereiche: **Firma prüfen**
(Suche nach Name oder UID), **Watchlist** (Kunden- oder Lieferantenliste mit offenen Forderungen einfügen
oder als CSV hochladen, Alarm bei Verschlechterung, erwarteter Verlust) und **Überblick** (Verteilung der Klassen, Risiko je
Kanton, riskanteste aktive Firmen). Jeden Morgen um 05:30 lädt Munggi die neuen
SHAB-Meldungen, bewertet alle Firmen neu und meldet Klassenwechsel; sonntags wird das Modell
mit der kompletten Auswertung neu trainiert.

**Öffentliche Fassung:** Mit `MUNGGI_PUBLIC=1` zeigt die App das Konkursbarometer mit den
echten Durchschnittswerten aus `public/`, das Produkt an erfundenen Beispielfirmen und die Güte
des Modells. Echte Firmenbewertungen erscheinen dort nie.

Die Ratingklassen haben feste Schwellen, damit eine Klasse immer dasselbe bedeutet:

| Klasse | A | B | C | D | E | F | G |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Konkurswahrscheinlichkeit 12 Mt. | < 0.5 % | 0.5–1 % | 1–2 % | 2–4 % | 4–8 % | 8–16 % | ≥ 16 % |
| Bezeichnung | sehr tief | tief | eher tief | mittel | erhöht | hoch | sehr hoch |

Die Begründungen sind die SHAP-Beiträge des Modells, in Sätze übersetzt: die drei Merkmale,
die das Risiko am stärksten erhöhen, und das eine, das am stärksten entlastet. Vor jeder
Bewertung wird das Modell auf die zuletzt gemessene Konkursrate kalibriert, weil die
Konkurszahlen seit 2023 steigen.

## Warum

Wer auf Rechnung liefert oder Kredit gibt, erfährt von einem Konkurs meist erst aus dem
Amtsblatt, und dann ist die Forderung verloren. Die Signale davor sind öffentlich: Die
Revisionsstelle tritt zurück, der Sitz wird mehrfach verlegt, das Kapital wird herabgesetzt,
Verwaltungsräte wechseln, Betreibungen laufen auf, an derselben Adresse gingen schon
Dutzende Firmen in Konkurs. Systematisch gelesen werden diese Signale aber kaum.

## Wie es funktioniert

```
SHAB-API ─► Download ─► XML → Parquet ─► Firmen × Quartal ─► LightGBM ─► Kalibrierung ─► Rating + Gründe
 HR KK SB    ingest/       parse/           features/          models/
```

1. **Daten:** alle Handelsregister-Mutationen seit 2023 (813'000), Konkurspublikationen seit
   2021 (220'000) und Betreibungen seit Ende 2023 (23'000), öffentlich und ohne Schlüssel.
2. **Zeitachse je Firma:** Für jedes Quartalsende entsteht aus allem, was bis dahin
   veröffentlicht war, ein Merkmalsvektor. Zielgrösse ist ein Konkurs in den folgenden
   365 Tagen.
3. **Über 90 Merkmale** in neun Gruppen:

   | Gruppe | Beispiele |
   | --- | --- |
   | Handelsregister-Ereignisse | Sitz-, Namens-, Zweckänderungen, Kantonswechsel, Liquidation, Art. 731b OR |
   | Meldungstexte (de/fr/it) | Rücktritt der Revisionsstelle, Austritte, c/o-Adresse, Überschuldung und Sanierung, Muster «Firmenbestattung» |
   | Personen-Netzwerk | Anteil der Leitung mit früherem Firmenkonkurs oder Zwangsauflösung, Mandate beim Eintritt, aktuelle Konkurse, Auflösungen und Konkursandrohungen bei verbundenen Firmen |
   | Adresse und Gemeinde | Firmen und Konkurse an derselben Adresse, Konkursquote der Sitzgemeinde |
   | Betreibungen | Zahlungsbefehle, Pfändungen, Konkursandrohungen |
   | Kapital | Höhe, Liberierung, Herabsetzungen und Erhöhungen |
   | Zweck (Textmodell) | mehrsprachiges Satzmodell: Zweck-Profil und eine von 48 Zweck-Gruppen, de/fr/it vergleichbar |
   | Stammdaten | Rechtsform, Branche, Kanton, Revisionsverzicht |
   | Vorgeschichte | Jahre im SHAB, Tage seit der vorherigen Meldung |

4. **Modell:** LightGBM mit Unterabtastung der Negativen und exakter Rückrechnung auf die
   Basisrate. Die Parameter werden nur auf einer Validierung mit anderen Firmen gewählt.
5. **Prüfung:** zeitlich getrennter Test, zweiter Zeitraum als Backtest, Ablation je
   Merkmalsgruppe, Auswertung getrennt für aktive Firmen, Kalibrierung je Ratingklasse,
   Nutzenrechnung in CHF und Konkursbarometer nach Kanton, Branche und Rechtsform.

## Datenschutz und Grenzen

* Munggi bewertet **Firmen, nicht Personen.** Personen werden nur als anonymer Hash
  gespeichert und dienen als Verbindung zwischen Firmen. Nationalität und Herkunft werden
  bewusst nicht verwendet.
* **Einzelunternehmen** sind natürliche Personen. Sie zählen in den Durchschnitten mit, werden
  in der App aber nie einzeln ausgewiesen.
* **Keine Einzelbewertungen echter Firmen, auch nicht für grosse.** Eine Risikoklasse neben
  einem Namen kann einer Firma schaden, auch wenn sie am Ende gesund bleibt. Öffentlich sind
  deshalb nur Kennzahlen und Durchschnitte über Gruppen mit mindestens 200 Firmen (Kanton,
  Branche, Rechtsform). Die Firmen in der App und auf der Website sind erfunden: Ihre Namen
  beginnen mit «Beispiel», ihre UID-Nummern (CHE-000…) werden nie vergeben. Wer seine
  eigene Firma sucht, findet sie deshalb nicht.
  Einzige Ausnahme ist der Rückblick auf Konkursfirmen, die bereits gelöscht sind.
* Munggi ist eine **statistische Schätzung** aus öffentlichen SHAB-Meldungen und keine
  Bonitätsauskunft.
* Eine hohe Klasse ist ein Hinweis zur Prüfung, kein Urteil. Munggi sieht nur, was im SHAB
  steht, also keine Bilanzen und keine Zahlungserfahrungen.

## Architektur

```
src/munggi/
├── config.py           Einstellungen (alle per Umgebungsvariable FR_* überschreibbar)
├── cli.py              Kommandozeile
├── ingest/             Datenbeschaffung
│   ├── client.py       höflicher API-Client: Drosselung, Backoff, Retry-After
│   ├── state.py        SQLite-Katalog, macht jeden Lauf fortsetzbar
│   ├── listing.py      Welle 1: Metadaten aller Meldungen
│   └── details.py      Welle 2: Volltext-XML in gzip-Shards
├── parse/              XML → Parquet (parallel, schema-tolerant)
├── features/
│   ├── panel.py        Firmen × Quartal: Ereignisfenster, Texte, Adresse, Betreibungen
│   ├── people.py       anonymes Personen-Netzwerk ohne Blick in die Zukunft
│   ├── purpose.py      Zweckbeschreibung: mehrsprachige Einbettung, Profil, Gruppen
│   └── timeline.py     Belege: Meldungen je Firma mit Link ins Amtsblatt
├── models/
│   ├── train.py        Split, Training (3/6/12 Monate), Bewertung des heutigen Bestands
│   ├── scoring.py      Ratingklassen, Kalibrierung
│   ├── reasons.py      Begründungen in ganzen Sätzen
│   ├── validation.py   Validierung wie bei Bank-Ratings: Gini, KS, Stabilität, Vorwarnzeit
│   ├── loss.py         Verlusthöhe: Konkurse ohne Aktiven, erwarteter Verlust
│   ├── monitor.py      tägliche Alarme: Klassenwechsel, neu in F/G, Watchlist
│   ├── notify.py       E-Mail-Alarm für die Watchlist
│   └── report.py       Backtest, Ablation, Nutzen, Barometer, REPORT.md
└── app/                Streamlit-App: Firma prüfen, Watchlist, Überblick, Firmenbericht als PDF
```

## Schnellstart

```bash
pip install -e ".[dev]"
munggi listing --since 2023-01-01    # Katalog aller Meldungen
munggi select --rubric KK --since 2021-01-01
munggi details                       # Volltexte (fortsetzbar)
munggi parse                         # → Parquet
munggi embed                         # Zweckbeschreibungen einbetten (Textmodell)
munggi features                      # Firmen × Quartal
munggi train --full                  # Training, komplette Auswertung, Bewertung von heute
munggi score                         # tägliche Neubewertung mit Alarmen (ohne Training)
streamlit run src/munggi/app/streamlit_app.py   # App (ohne Daten: Vorführmodus)
uvicorn munggi.app.api:app           # Schnittstelle für ERP/CRM: /firms/{uid}, /search, /portfolio
```

Für den grossen Erst-Download und lange Läufe siehe [`scripts/runpod.md`](scripts/runpod.md).

## Entwicklung

```bash
pytest          # Tests inkl. Ende-zu-Ende gegen eine simulierte API
ruff check .
```
