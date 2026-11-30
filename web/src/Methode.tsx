import { RATING_COLOR, data, int, pct, quarter } from "./data";
import { DataTable, Figures, Mark, Section, useWidth, type Column } from "./ui";

const REPO = "https://github.com/WenjaDebug/munggi";
type ClassRow = (typeof data.model.ratingTest)[number];

/** Tatsächliche Konkursrate je Klasse als Säule, die Vorhersage als Querstrich. */
function CalibrationChart() {
  const rows = data.model.ratingTest;
  const [ref, W] = useWidth<HTMLElement>(760);
  const H = 250;
  const m = { l: 44, r: 12, t: 22, b: 30 };
  const top = Math.ceil(Math.max(...rows.map((r) => Math.max(r.observed, r.predicted))) * 20) / 20;
  const slot = (W - m.l - m.r) / rows.length;
  const y = (v: number) => m.t + (1 - v / top) * (H - m.t - m.b);
  const ticks = Array.from({ length: Math.round(top / 0.1) + 1 }, (_, i) => i * 0.1);
  return (
    <figure className="chart" ref={ref}>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Tatsächliche und vorhergesagte Konkursrate je Ratingklasse">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={m.l} x2={W - m.r} y1={y(t)} y2={y(t)} className={t === 0 ? "axis" : "grid"} />
            <text x={m.l - 8} y={y(t) + 4} className="tick" textAnchor="end">{Math.round(t * 100)} %</text>
          </g>
        ))}
        {rows.map((r, i) => {
          const cx = m.l + slot * (i + 0.5);
          const w = Math.min(64, slot * 0.5);
          return (
            <g key={r.rating}>
              <rect x={cx - w / 2} y={y(r.observed)} width={w} height={y(0) - y(r.observed)} fill={RATING_COLOR[r.rating]} />
              <line x1={cx - w / 2 - 7} x2={cx + w / 2 + 7} y1={y(r.predicted)} y2={y(r.predicted)} className="predicted" />
              <text x={cx} y={Math.min(y(r.observed), y(r.predicted)) - 7} className="value" textAnchor="middle">{pct(r.observed)}</text>
              <text x={cx} y={H - 9} className="tick strong" textAnchor="middle">{r.rating}</text>
            </g>
          );
        })}
      </svg>
      <figcaption>
        <span><i className="key key-bar" /> tatsächlich eingetreten</span>
        <span><i className="key key-line" /> vom Modell vorhergesagt</span>
      </figcaption>
    </figure>
  );
}

export function MethodeView() {
  const t = data.model.test;
  const bt = data.model.backtest;
  const classCols: Column<ClassRow>[] = [
    { key: "rating", label: "Klasse", width: "70px", cell: (r) => <Mark rating={r.rating} size="s" /> },
    { key: "label", label: "Risiko", cell: (r) => r.label },
    { key: "firms", label: "Firmen-Zeitpunkte", align: "right", cell: (r) => <span className="num">{int(r.firms)}</span> },
    { key: "pred", label: "Vorhergesagt", align: "right", cell: (r) => <span className="num">{pct(r.predicted, 2)}</span> },
    { key: "obs", label: "Eingetreten", align: "right", cell: (r) => <span className="num">{pct(r.observed, 2)}</span> },
    { key: "share", label: "Anteil aller Konkurse", align: "right", cell: (r) => <span className="num">{pct(r.share_bankruptcies)}</span> },
  ];
  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h2>Methode und Güte</h2>
          <p className="muted">
            Geprüft wie in der Praxis: trainiert mit Daten bis {quarter(data.model.trainEnd)}, getestet an{" "}
            {int(t.n)} späteren Firmen-Zeitpunkten ab {quarter(data.model.testStart)}, die das Modell nie
            gesehen hat.
          </p>
        </div>
      </header>

      <Figures
        items={[
          { label: "Konkurse im riskantesten Zehntel", value: pct(t.recall_top10, 0), note: "Zufall wären 10 %" },
          { label: "Trefferquote im riskantesten Prozent", value: pct(t.precision_top1, 0), note: `${t.lift_top1.toFixed(0)}-mal die Basisrate` },
          { label: "ROC-AUC", value: t.roc_auc.toFixed(3), note: `Gini ${data.model.gini.toFixed(2)}` },
          { label: "PR-AUC", value: t.pr_auc.toFixed(3), note: `Basisrate ${pct(t.base_rate)}` },
          { label: "Rückblick ein Jahr früher", value: Number(bt.roc_auc).toFixed(3), note: "ROC-AUC im Test 2024" },
        ]}
      />

      <div className="split">
        <Section title="Konkursrate je Ratingklasse" aside="Test ab 2025">
          <CalibrationChart />
          <DataTable columns={classCols} rows={data.model.ratingTest} rowKey={(r) => r.rating} />
        </Section>
        <div>
          <Section title="Vorhersagehorizont">
            <DataTable
              columns={[
                { key: "m", label: "Horizont", cell: (h) => `${h.months} Monate` },
                { key: "base", label: "Basisrate", align: "right", cell: (h) => <span className="num">{pct(h.base_rate, 2)}</span> },
                { key: "auc", label: "ROC-AUC", align: "right", cell: (h) => <span className="num">{h.roc_auc.toFixed(3)}</span> },
                { key: "rec", label: "Im Top-Zehntel", align: "right", cell: (h) => <span className="num">{pct(h.recall_top10, 0)}</span> },
              ]}
              rows={data.model.horizons}
              rowKey={(h) => String(h.months)}
            />
          </Section>
          <Section title="Stabilität über die Testquartale">
            <DataTable
              columns={[
                { key: "q", label: "Quartal", cell: (q) => quarter(q.snapshot) },
                { key: "n", label: "Firmen", align: "right", cell: (q) => <span className="num">{int(q.n)}</span> },
                { key: "auc", label: "ROC-AUC", align: "right", cell: (q) => <span className="num">{q.roc_auc.toFixed(3)}</span> },
                { key: "pr", label: "PR-AUC", align: "right", cell: (q) => <span className="num">{q.pr_auc.toFixed(3)}</span> },
              ]}
              rows={data.model.quarters}
              rowKey={(q) => q.snapshot}
            />
          </Section>
          <Section title="Was die Merkmalsgruppen beitragen" aside="ROC-AUC ohne die Gruppe">
            <DataTable
              columns={[
                { key: "w", label: "Ohne", cell: (a) => a.without },
                { key: "auc", label: "ROC-AUC", align: "right", cell: (a) => <span className="num">{a.roc_auc.toFixed(3)}</span> },
                { key: "d", label: "Differenz", align: "right", cell: (a) => <span className="num neg">{(a.roc_auc - t.roc_auc).toFixed(3).replace("-", "−")}</span> },
              ]}
              rows={[...data.model.ablation].sort((a, b) => a.roc_auc - b.roc_auc)}
              rowKey={(a) => a.without}
            />
          </Section>
        </div>
      </div>

      <div id="keine-namen">
        <Section title="Warum hier keine echten Firmen stehen">
          <p className="prose">
            Munggi bewertet laufend alle rund 620'000 aktiven Firmen der Schweiz. Veröffentlicht wird davon
            keine einzige Einzelbewertung, auch nicht für grosse Firmen. Eine Risikoklasse neben einem
            Firmennamen kann Kunden, Lieferanten und Banken verunsichern, auch wenn sie nur eine statistische
            Schätzung ist und die Firma am Ende gesund bleibt. Das wäre unfair gegenüber den vielen Firmen,
            die trotz hoher Klasse nicht in Konkurs gehen.
          </p>
          <p className="prose">
            Deshalb gilt für diese öffentliche Fassung: Die Firmen unter «Eine Firma prüfen» und im Portfolio
            sind erfunden. Ihre Namen beginnen mit «Beispiel», ihre UID-Nummern (CHE-000…) werden nie
            vergeben. Echt sind nur Durchschnittswerte über grosse Gruppen wie Kantone, Branchen und
            Rechtsformen, und jede Gruppe umfasst mindestens 200 Firmen. Personen kommen nirgends vor. Intern
            dienen sie nur in anonymisierter Form dazu, Firmen miteinander zu verknüpfen.
          </p>
          <p className="prose">
            Die einzige Ausnahme ist der <a href="#rueckblick">Rückblick</a>. Er zeigt Firmen, deren Konkurs schon im
            Amtsblatt stand und die inzwischen gelöscht sind, also rechtlich nicht mehr existieren. Wer seine eigene,
            bestehende Firma sucht, findet sie hier nicht, und das ist so gewollt. Munggi ist eine
            statistische Schätzung aus öffentlichen SHAB-Meldungen und keine Bonitätsauskunft.
          </p>
        </Section>
      </div>

      <Section title="Grenzen">
        <p className="prose">
          Munggi sieht nur öffentliche Meldungen, keine Bilanzen und keine Zahlungserfahrungen. Eine hohe
          Klasse ist ein Hinweis zur Prüfung, kein Urteil. Personen werden nicht bewertet, Einzelunternehmen
          nicht einzeln ausgewiesen. Die Wahrscheinlichkeiten werden laufend auf die zuletzt vollständig
          beobachtete Konkursrate geeicht.
        </p>
        <p className="links">
          <a href={REPO}>Code auf GitHub</a>
          <a href={`${REPO}/blob/main/docs/MODEL_CARD.md`}>Model Card</a>
          <a href={`${REPO}/blob/results/reports/REPORT.md`}>Auswertungsbericht</a>
        </p>
      </Section>
    </div>
  );
}
