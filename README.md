# Munggi

**Early warning for Swiss company insolvencies.** Ein Machine-Learning-Projekt auf öffentlichen
Daten, vom Rohdaten-Download bis zur laufenden Website.

[![CI](https://github.com/WenjaDebug/munggi/actions/workflows/ci.yml/badge.svg)](https://github.com/WenjaDebug/munggi/actions/workflows/ci.yml)
[Website](https://wenjadebug.github.io/munggi/) · [Model Card](docs/MODEL_CARD.md) · [Auswertungsbericht](https://github.com/WenjaDebug/munggi/blob/results/reports/REPORT.md)

Murmeltiere (schweizerdeutsch *Munggi*) halten Wache und pfeifen, bevor die Gefahr da ist.
Munggi tut dasselbe für Debitoren und Kreditportfolios: Es liest jede Meldung im
Schweizerischen Handelsamtsblatt (SHAB) und schätzt für jede aktive Firma die
Wahrscheinlichkeit eines Konkurses in den nächsten 12 Monaten, ordnet sie einer
Ratingklasse von **A** (sehr tiefes Risiko) bis **G** (sehr hohes Risiko) zu und sagt,
**warum**.

<p align="center">
  <a href="https://wenjadebug.github.io/munggi/"><img src="docs/img/website.png" width="88%" alt="Startseite von Munggi"></a>
</p>

> **Hinweis zur Website:** Munggi bewertet alle Schweizer Firmen, zeigt öffentlich aber bewusst
> keine einzelnen echten Firmen. Die Firmensuche verwendet erfundene Beispielfirmen. Echt sind die
> Durchschnittswerte über grosse Gruppen und der Rückblick auf gelöschte Konkursfirmen. Warum,
> steht unter [Über Munggi](https://wenjadebug.github.io/munggi/#info).

## Der Ansatz in Kürze

Munggi ist ein überwachtes Lernproblem auf Zeitreihen von Firmen:

* **Fragestellung:** Geht eine Firma in den nächsten 12 Monaten in Konkurs, ja oder nein? Das ist
  eine binäre Klassifikation mit seltenen Treffern (rund 2 % der Firmen pro Jahr).
* **Daten:** 2,5 Millionen amtliche Meldungen aus dem Handelsamtsblatt, zu einem Panel
  «Firma × Quartal» mit 11 Millionen Zeilen verdichtet. Die Zielgrösse entsteht aus denselben
  Meldungen, also ohne Handarbeit.
* **Merkmale:** über 90 Grössen aus Ereignissen, Meldungstexten in drei Sprachen, einem
  anonymen Personen-Netzwerk, Adressen, Betreibungen und einer Texteinbettung des Firmenzwecks.
* **Modell:** Gradient Boosting (LightGBM), verglichen mit einer logistischen Regression als
  Baseline. Eigene Modelle für 3, 6 und 12 Monate und für Konkurse ohne Aktiven.
* **Ehrliche Prüfung:** Training und Test sind zeitlich getrennt, mit einem Jahr Abstand, damit
  kein Wissen aus der Zukunft einfliesst. Dazu ein zweiter Zeitraum als Gegenprobe, eine Ablation
  je Merkmalsgruppe und ein Rückblick auf 1'169 echte Konkurse.
* **Vom Wert zur Entscheidung:** kalibrierte Wahrscheinlichkeiten, feste Ratingklassen A bis G,
  Begründungen aus SHAP-Beiträgen in ganzen Sätzen und eine Nutzenrechnung in Franken.
* **Betrieb:** fortsetzbarer Download, Tests und Linting in CI, täglicher Lauf und Website über
  GitHub Actions, dazu eine automatische Sperre, die jede Veröffentlichung echter Firmen verhindert.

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

**Ratingklassen im Test:** Die Klassen trennen das Risiko um den Faktor 71. Weil die Konkurse seit 2023 zunehmen, liegen die tatsächlichen Raten etwas über den vorhergesagten; für das heutige Rating wird darum auf die jüngste gemessene Rate kalibriert.

| Klasse | A | B | C | D | E | F | G |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Anteil Firmen | 38.0 % | 23.0 % | 19.0 % | 11.9 % | 5.3 % | 1.8 % | 0.9 % |
| vorhergesagt (vor Kalibrierung) | 0.3 % | 0.7 % | 1.4 % | 2.8 % | 5.5 % | 10.8 % | 29.5 % |
| tatsächlich | 0.4 % | 1.2 % | 2.2 % | 4.0 % | 7.4 % | 13.3 % | 31.7 % |

**Wirtschaftlich:** Prüft ein Portfolio von 10'000 Geschäftskunden mit je CHF 10'000 Forderung die riskantesten 5 %, erkennt es 70 statt 11 Konkurse; Nettonutzen nach Prüfkosten rund CHF 288'000 pro Jahr (Annahmen im Bericht).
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
  <img src="docs/img/app.png" width="88%" alt="Firma prüfen mit Klasse, Risiko in 3, 6 und 12 Monaten, Begründungen und Verlauf">
  <br><sub>Risikoauskunft für eine erfundene Beispielfirma.</sub>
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

Es gibt zwei Oberflächen:

* **Website** (`web/`, React und TypeScript): die öffentliche Fassung auf GitHub Pages mit
  Firma prüfen, Portfolio, Konkursbarometer, Rückblick und Methode. Sie zeigt nur erfundene
  Beispielfirmen und echte Durchschnittswerte aus `public/`.
* **Interne App** (`streamlit run src/munggi/app/streamlit_app.py`): für den Einsatz mit den
  eigenen Daten. **Firma prüfen** (Suche nach Name oder UID), **Watchlist** (Kunden- oder
  Lieferantenliste mit offenen Forderungen einfügen oder als CSV hochladen, Alarm bei
  Verschlechterung, erwarteter Verlust) und **Überblick** (Verteilung der Klassen, Risiko je
  Kanton, riskanteste aktive Firmen). Ohne Daten startet sie im Vorführmodus.

Ein täglicher Lauf (`.github/workflows/daily.yml`) lädt die neuen SHAB-Meldungen, bewertet alle
Firmen mit dem gespeicherten Modell neu und aktualisiert die Durchschnittswerte der Website.
Neu trainiert wird bei Bedarf mit `munggi train --full`, samt kompletter Auswertung.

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

1. **Daten:** alle Handelsregister-Meldungen seit 2019 (2,25 Millionen), Konkurspublikationen
   (220'000, vollständig ab Ende 2021) und Betreibungen seit Ende 2023 (23'000), öffentlich und
   ohne Schlüssel. Das Training beginnt deshalb mit dem dritten Quartal 2021.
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

web/                    öffentliche Website (Vite, React, TypeScript)
public/                 veröffentlichte Durchschnittswerte und Rückblick (keine Firmenlisten)
scripts/                Läufe, Export für die Website, check_public.py (Sperre für echte Firmen)
tests/                  Tests inkl. Ende-zu-Ende gegen eine simulierte API
.github/workflows/      CI, täglicher Lauf, Veröffentlichung der Website
```

## Schnellstart

```bash
pip install -e ".[dev]"
munggi listing --since 2019-01-01    # Katalog aller Meldungen
munggi select --rubric HR --rubric KK --rubric SB --since 2019-01-01
munggi details                       # Volltexte (fortsetzbar)
munggi parse                         # → Parquet
munggi embed                         # Zweckbeschreibungen einbetten (Textmodell)
munggi features                      # Firmen × Quartal
munggi train --full                  # Training, komplette Auswertung, Bewertung von heute
munggi score                         # tägliche Neubewertung mit Alarmen (ohne Training)
streamlit run src/munggi/app/streamlit_app.py   # App (ohne Daten: Vorführmodus)
uvicorn munggi.app.api:app           # Schnittstelle für ERP/CRM: /firms/{uid}, /search, /portfolio
```

Der Erst-Download (rund 2,5 Millionen Volltexte) und das Training liefen einmalig auf einem
gemieteten Cloud-Rechner mit 32 GB Arbeitsspeicher (`scripts/train_full.sh`). Der tägliche
Betrieb braucht keinen eigenen Server: GitHub Actions holt den Datenstand aus einem privaten
Speicher (`scripts/datastore.sh`), bewertet neu und legt ihn wieder ab.

## Entwicklung

```bash
pytest                              # Tests inkl. Ende-zu-Ende gegen eine simulierte API
ruff check .
python scripts/check_public.py      # Sperre: keine echte Firma in den öffentlichen Daten

python scripts/export_web.py        # Daten für die Website
cd web && npm ci && npm run dev     # Website lokal
```

## Lizenz und Quellen

Code unter der [MIT-Lizenz](LICENSE). Daten: Schweizerisches Handelsamtsblatt (SHAB), öffentlich
zugänglich. Munggi ist ein privates Projekt und steht in keiner Verbindung zum SHAB oder zu
einer Behörde. Das Bild des Murmeltiers ist mit KI erzeugt.
