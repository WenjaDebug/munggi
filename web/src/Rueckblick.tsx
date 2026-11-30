import { useState } from "react";
import { RATINGS, data, day, int, pct, type Rating } from "./data";
import { BarCell, DataTable, Figures, Mark, Section, type Column } from "./ui";

export interface RetroFirm {
  uid: string;
  name: string;
  seat: string;
  canton: string;
  form: string;
  sector: string;
  bankrupt: string;
  deleted: string;
  noAssets: boolean;
  early: {
    date: string;
    months: number;
    p: number;
    rating: Rating;
    label: string;
    top: number;
    reasons: string[];
    protective: string;
  };
  history: { date: string; months: number; p: number; rating: Rating }[];
  events: { date: string; kind: string; detail: string; id: string }[];
}

export interface Retro {
  summary: {
    cases: number;
    withEarly: number;
    classShare: Partial<Record<Rating, number>>;
    top10: number;
    top5: number;
    since: string;
    medianTop?: number;
    auc?: number;
    meanP?: number;
    meanAll?: number;
    byLead?: { from: number; to: number; n: number; top10: number; top25: number; medianTop: number }[];
  };
  firms: RetroFirm[];
}

const KK = /Konkurs|Löschung/;
const share = (t: number) => `${Math.max(1, Math.round(t * 100))} %`;
const top = (t: number) => (t <= 0.5 ? `riskanteste ${share(t)}` : "weniger riskante Hälfte");
const topSentence = (t: number) =>
  t <= 0.5 ? `Damit gehörte sie zu den riskantesten ${share(t)} aller Firmen.` : "Damit lag sie in der weniger riskanten Hälfte aller Firmen.";

const SLOTS = 8;

/** Letzte acht Quartale vor dem Konkurs in festen Feldern: rechts das letzte Quartal, leere Felder
 * für Quartale, in denen die Firma noch nicht bestand. So stehen alle Zeilen exakt untereinander. */
function Verlauf({ history, size = "s" }: { history: RetroFirm["history"]; size?: "s" | "m" }) {
  const last = history.slice(-SLOTS);
  const slots: (RetroFirm["history"][number] | null)[] = [...Array(SLOTS - last.length).fill(null), ...last];
  return (
    <span className={`retro-run retro-run-${size}`}>
      {slots.map((h, i) =>
        h ? (
          <span key={h.date} title={`${day(h.date)}: Klasse ${h.rating}, ${h.months} Monate vor dem Konkurs`}>
            <Mark rating={h.rating} size={size} />
            {size === "m" && <small className="num">−{h.months}</small>}
          </span>
        ) : (
          <span key={`empty-${i}`} title="Firma bestand noch nicht">
            <i className={`retro-empty mark-${size}`} />
            {size === "m" && <small>&nbsp;</small>}
          </span>
        ),
      )}
    </span>
  );
}

/** Ein Satz, damit «5 %» bei einer Firma, die danach in Konkurs ging, nicht widersprüchlich wirkt. */
function CalibrationNote({ rating, p }: { rating: Rating; p: number }) {
  const cls = data.model.ratingTest.find((r) => r.rating === rating);
  const ratio = p / (retroData?.summary.meanAll ?? data.meanRisk);
  return (
    <p className="note retro-calib">
      Die Prozentzahl ist eine Wahrscheinlichkeit für die nächsten zwölf Monate. Sie stammt vom Evaluationsmodell, das auf die
      Konkursrate bis 2024 geeicht ist. Seither gibt es mehr Konkurse
      {cls ? `: In Klasse ${rating} gingen im Test tatsächlich ${pct(cls.observed)} statt der geschätzten ${pct(cls.predicted)} in Konkurs` : ""}.
      {ratio >= 1.5
        ? ` Auch so übersteht die Mehrheit solcher Firmen das Jahr, das Risiko liegt aber beim ${ratio.toFixed(0)}-Fachen einer durchschnittlichen Firma.`
        : ""}
    </p>
  );
}

function Akte({ firm }: { firm: RetroFirm }) {
  const e = firm.early;
  return (
    <article className="sheet retro-sheet">
      <header className="sheet-head">
        <div>
          <span className="eyebrow">Rückblick, gelöschte Firma</span>
          <h3>{firm.name}</h3>
          <p>
            <span className="num">{firm.uid}</span>, {firm.seat} {firm.canton}, {firm.form}, {firm.sector}
          </p>
        </div>
        <p className="sheet-src">
          Konkurs {day(firm.bankrupt)}
          {firm.noAssets ? ", mangels Aktiven eingestellt" : ""}
          <br />
          Gelöscht {day(firm.deleted)}
        </p>
      </header>

      <div className="retro-verdict">
        <Mark rating={e.rating} size="l" />
        <div>
          <p className="retro-say">
            Am {day(e.date)}, {e.months} Monate vor dem Konkurs, stufte Munggi die Firma in Klasse {e.rating} ein ({e.label},{" "}
            {pct(e.p)} Konkurswahrscheinlichkeit). {topSentence(e.top)}
          </p>
          <Verlauf history={firm.history} size="m" />
          <p className="note">Klasse je Quartal, Zahl = Monate vor dem Konkurs.</p>
          <CalibrationNote rating={e.rating} p={e.p} />
        </div>
      </div>

      <div className="split">
        <Section title="Begründung damals">
          <ul className="retro-reasons">
            {e.reasons.map((r) => (
              <li key={r} className="up">{r}</li>
            ))}
            {e.protective && <li className="down">{e.protective}</li>}
          </ul>
        </Section>
        <Section title="Meldungen im Amtsblatt">
          {firm.events.length === 0 ? (
            <p className="empty">Keine Meldungen im Zeitraum.</p>
          ) : (
            <ol className="tl-list">
              {[...firm.events].reverse().map((ev) => (
                <li key={ev.id} className={KK.test(ev.kind) ? "risk" : undefined}>
                  <span className="num">{day(ev.date)}</span>
                  <span>
                    {ev.kind}
                    {ev.detail && <small>{ev.detail}</small>}
                  </span>
                </li>
              ))}
            </ol>
          )}
        </Section>
      </div>
    </article>
  );
}

type Lead = NonNullable<Retro["summary"]["byLead"]>[number];
const leadCols = (max: number): Column<Lead>[] => [
  { key: "lead", label: "Vor dem Konkurs", cell: (l) => `${l.from} bis ${l.to} Monate` },
  { key: "n", label: "Fälle", align: "right", width: "90px", cell: (l) => <span className="num">{int(l.n)}</span> },
  { key: "top10", label: "Unter den riskantesten 10 %", align: "right", width: "220px", cell: (l) => <BarCell value={l.top10} max={max} digits={0} /> },
  { key: "top25", label: "Unter den riskantesten 25 %", align: "right", width: "220px", cell: (l) => <BarCell value={l.top25} max={max} digits={0} /> },
  { key: "med", label: "Mittlerer Rang", align: "right", width: "140px", cell: (l) => <span className="num">Top {pct(l.medianTop, 0)}</span> },
];

export function RueckblickView({ retro }: { retro: Retro }) {
  const [sel, setSel] = useState(retro.firms[0]?.uid);
  const firm = retro.firms.find((f) => f.uid === sel) ?? retro.firms[0];
  const s = retro.summary;
  const maxShare = Math.max(...RATINGS.map((r) => s.classShare[r] ?? 0));

  const cols: Column<RetroFirm>[] = [
    {
      key: "name",
      label: "Firma",
      sort: (f) => f.name,
      cell: (f) => (
        <>
          {f.name} <span className="muted">{f.seat}</span>
        </>
      ),
    },
    { key: "sector", label: "Branche", sort: (f) => f.sector, cell: (f) => f.sector },
    { key: "bankrupt", label: "Konkurs", align: "right", width: "110px", sort: (f) => f.bankrupt, cell: (f) => <span className="num">{day(f.bankrupt)}</span> },
    {
      key: "early",
      label: "9–12 Monate vorher",
      width: "236px",
      sort: (f) => -f.early.top,
      cell: (f) => (
        <span className="retro-cell">
          <Mark rating={f.early.rating} size="s" />
          <span className="muted">{top(f.early.top)}</span>
        </span>
      ),
    },
    { key: "run", label: "Letzte 8 Quartale", width: "196px", cell: (f) => <Verlauf history={f.history} /> },
  ];

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h2>Rückblick: echte Konkurse</h2>
          <p className="muted">
            Firmen, die seit {day(s.since)} in Konkurs gingen und inzwischen aus dem Handelsregister gelöscht sind. Gezeigt
            ist, wie Munggi sie vorher eingestuft hat, mit dem Modell aus der Evaluation. Es wurde mit Daten bis März 2024
            trainiert und hat keinen dieser Konkurse gesehen.
          </p>
        </div>
      </header>

      <Figures
        items={[
          { label: "Konkurse mit Löschung", value: int(s.cases), note: `seit ${day(s.since)}, AG, GmbH, Genossenschaft` },
          ...(s.medianTop !== undefined
            ? [{ label: "Mittlerer Rang 9–12 Monate vorher", value: `Top ${pct(s.medianTop, 0)}`, note: "Zufall: Top 50 %" }]
            : []),
          ...(s.meanP && s.meanAll
            ? [{ label: "Risiko gegenüber Durchschnittsfirma", value: `${(s.meanP / s.meanAll).toFixed(1).replace(".0", "")}-mal`, note: `${pct(s.meanP, 1)} statt ${pct(s.meanAll, 1)}` }]
            : []),
          { label: "unter den riskantesten 10 %", value: pct(s.top10, 0), note: "Zufall: 10 %" },
        ]}
      />

      {s.byLead && (
        <Section title="Wie früh Munggi warnt" aside={s.auc ? `ROC-AUC über alle Fälle ${s.auc.toFixed(2)}, Zufall 0.50` : undefined}>
          <DataTable
            wide
            columns={leadCols(Math.max(...s.byLead.map((l) => l.top25)))}
            rows={[...s.byLead].reverse()}
            rowKey={(l) => `${l.from}`}
          />
          <p className="note">
            Für jede Konkursfirma die Einstufung im jeweiligen Zeitraum vor dem Konkurs, verglichen mit allen Firmen am selben
            Stichtag. Je näher der Konkurs, desto weiter oben stehen die Firmen. Rein zufällig wären es 10 % und 25 %, und der
            mittlere Rang läge bei Top 50 %.
          </p>
        </Section>
      )}

      <Section title="Klasse 9 bis 12 Monate vor dem Konkurs" aside={`alle ${int(s.withEarly)} Fälle mit Bewertung in diesem Zeitraum`}>
        <div className="retro-dist">
          {RATINGS.map((r) => (
            <div key={r}>
              <span className="retro-bar" style={{ height: `${((s.classShare[r] ?? 0) / maxShare) * 100}%` }} />
              <Mark rating={r} size="s" />
              <small className="num">{pct(s.classShare[r] ?? 0, 0)}</small>
            </div>
          ))}
        </div>
        <p className="note">
          Ehrlich gezählt: Ein Teil der Konkurse kam für Munggi überraschend (Klassen A bis C). Munggi sieht nur, was im
          Amtsblatt steht, keine Bilanzen und keine Zahlungserfahrungen.
        </p>
      </Section>

      <Section title="Zufällige Auswahl von Fällen" aside="anklicken für die Akte">
        <DataTable wide columns={cols} rows={retro.firms} rowKey={(f) => f.uid} onRow={(f) => setSel(f.uid)} selected={firm?.uid} />
        <p className="note">
          {retro.firms.length} zufällig gezogene Fälle, Treffer und verpasste Fälle im echten Verhältnis. Firmen, deren Name
          einen Personennamen oder Initialen enthält, sind ausgelassen. Alle Angaben stammen aus öffentlichen Meldungen im
          Schweizerischen Handelsamtsblatt; die Firmen existieren rechtlich nicht mehr.
        </p>
      </Section>

      {firm && <Akte firm={firm} />}
    </div>
  );
}

export const retroData = (data as unknown as { retro?: Retro }).retro;
