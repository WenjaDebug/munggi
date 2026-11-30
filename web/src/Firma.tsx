import { useEffect, useState } from "react";
import {
  RATINGS,
  RATING_COLOR,
  RISK_WORD,
  benchmark,
  classRange,
  data,
  day,
  pct,
  quarter,
  type Firm,
  type GazetteEvent,
  type Rating,
} from "./data";
import { FirmSearch, Mark, useWidth } from "./ui";

const previous = (f: Firm): Rating => f.history[f.history.length - 2]?.rating ?? f.rating;
const step = (f: Firm) => RATINGS.indexOf(f.rating) - RATINGS.indexOf(previous(f));

const CATEGORIES: [string, string[]][] = [
  ["Betreibungen", ["konkursandrohung", "zahlungsbefehl", "betreibung", "pfändung"]],
  ["Umfeld", ["verbundene firma", "waren schon bei", "derselben adresse"]],
  ["Revision", ["revisionsstelle", "revision"]],
  ["Leitung", ["verwaltungsrat", "geschäftsführ", "zeichnungsberecht", "organ", "personen"]],
  ["Sitz", ["sitzverlegung", "sitz", "adresse"]],
  ["Kapital", ["kapital", "liberier", "einbezahlt"]],
  ["Alter", ["jahr", "gegründet", "eingetragen", "nachweisbar"]],
];
const category = (t: string) => CATEGORIES.find(([, w]) => w.some((k) => t.toLowerCase().includes(k)))?.[0] ?? "Weiteres";

/** Verlauf des 12-Monats-Risikos auf logarithmischer Achse; die Klassengrenzen sind Hilfslinien. */
function HistoryChart({ firm }: { firm: Firm }) {
  const [hover, setHover] = useState<number | null>(null);
  const [ref, W] = useWidth<HTMLElement>(760);
  const narrow = W < 520;
  const H = narrow ? 208 : 232;
  const m = { l: 44, r: narrow ? 24 : 64, t: 16, b: 28 };
  const pts = firm.history;
  const lo = 0.0025;
  const hi = Math.max(0.32, ...pts.map((p) => p.p * 1.25));
  const x = (i: number) => m.l + (i / (pts.length - 1)) * (W - m.l - m.r);
  const y = (p: number) =>
    m.t + (1 - (Math.log(Math.max(p, lo)) - Math.log(lo)) / (Math.log(hi) - Math.log(lo))) * (H - m.t - m.b);
  const bounds = data.classes.slice(0, -1).map((c) => c.upper);
  const path = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p.p).toFixed(1)}`).join(" ");
  const shown = hover ?? pts.length - 1;
  return (
    <figure className="chart" ref={ref}>
      <svg
        width={W}
        height={H}
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`Konkursrisiko von ${firm.name} über acht Quartale, zuletzt ${pct(firm.p12)}`}
        onMouseLeave={() => setHover(null)}
      >
        {bounds.map((b, i) => (
          <g key={b}>
            <line x1={m.l} x2={W - m.r} y1={y(b)} y2={y(b)} className="grid" />
            <text x={m.l - 8} y={y(b) + 4} className="tick" textAnchor="end">
              {+(b * 100).toFixed(1)} %
            </text>
            <text x={W - m.r + 10} y={(y(b) + (i ? y(bounds[i - 1]) : H - m.b)) / 2 + 4} className="band">
              {RATINGS[i]}
            </text>
          </g>
        ))}
        <text x={W - m.r + 10} y={(y(bounds[bounds.length - 1]) + m.t) / 2 + 4} className="band">
          G
        </text>
        <line x1={m.l} x2={W - m.r} y1={H - m.b} y2={H - m.b} className="axis" />
        {pts.map((p, i) =>
          narrow && (pts.length - 1 - i) % 2 ? null : (
            <text key={p.date} x={x(i)} y={H - 8} className="tick" textAnchor="middle">
              {quarter(p.date)}
            </text>
          ),
        )}
        <path d={path} className="line" />
        {pts.map((p, i) => (
          <circle
            key={p.date}
            cx={x(i)}
            cy={y(p.p)}
            r={i === shown ? 4.5 : 3}
            className={i === shown ? "dot dot-on" : "dot"}
            style={i === shown ? { fill: RATING_COLOR[p.rating] } : undefined}
          />
        ))}
        <text
          x={Math.min(x(shown), W - m.r - 4)}
          y={Math.min(...pts.slice(Math.max(0, shown - 2), shown + 2).map((q) => y(q.p))) - 12}
          className="value"
          textAnchor={shown > pts.length - 3 ? "end" : "middle"}
        >
          {pct(pts[shown].p)}, Klasse {pts[shown].rating}
        </text>
        {pts.map((p, i) => (
          <rect
            key={p.date}
            x={x(i) - (W - m.l - m.r) / (pts.length - 1) / 2}
            y={m.t}
            width={(W - m.l - m.r) / (pts.length - 1)}
            height={H - m.t - m.b}
            fill="transparent"
            onMouseEnter={() => setHover(i)}
          />
        ))}
      </svg>
    </figure>
  );
}


/** Die drei Wahrscheinlichkeiten, jede mit Balken und Strich für den Schweizer Durchschnitt. */
function Odds({ firm }: { firm: Firm }) {
  const rows = [
    { label: "in 3 Monaten", v: firm.p3, avg: data.meanP3 },
    { label: "in 6 Monaten", v: firm.p6, avg: data.meanP6 },
    { label: "in 12 Monaten", v: firm.p12, avg: data.meanRisk },
  ];
  const max = Math.max(0.2, firm.p12 * 1.15);
  return (
    <div className="odds">
      {rows.map((r, i) => (
        <div key={r.label} className={i === 2 ? "odd main" : "odd"}>
          <span className="odd-label">{r.label}</span>
          <strong className="num">{pct(r.v)}</strong>
          <span className="odd-bar" aria-hidden="true">
            <i style={{ width: `${Math.min(100, (r.v / max) * 100)}%`, background: i === 2 ? RATING_COLOR[firm.rating] : undefined }} />
            <b style={{ left: `${(r.avg / max) * 100}%` }} />
          </span>
          <span className="odd-note">Durchschnitt aller Firmen {pct(r.avg)}</span>
        </div>
      ))}
    </div>
  );
}

/** Meldungen der letzten 24 Monate auf einer Zeitachse; rot sind die, die das Risiko erhöhen. */
function Timeline({ events }: { events: GazetteEvent[] }) {
  const end = new Date(data.asOf).getTime();
  const start = end - 730 * 864e5;
  const sorted = [...events].sort((a, b) => a.date.localeCompare(b.date));
  const pos = (d: string) => Math.min(98, Math.max(2, ((new Date(d).getTime() - start) / (end - start)) * 100));
  if (!events.length) return <p className="empty">In den letzten 24 Monaten ist keine Meldung erschienen.</p>;
  return (
    <>
      <div className="timeline" aria-hidden="true">
        <span className="tl-axis" />
        {sorted.map((e, i) => (
          <div key={e.no} className={`tl-ev ${i % 2 ? "below" : "above"}${e.driver !== null ? " risk" : ""}`} style={{ left: `${pos(e.date)}%` }}>
            <i />
            <span>
              <small>{day(e.date).slice(3)}</small>
              {e.text.replace(/^Mutation: /, "")}
            </span>
          </div>
        ))}
        <span className="tl-end tl-start">{day(new Date(start).toISOString().slice(0, 10)).slice(3)}</span>
        <span className="tl-end">heute</span>
      </div>
      <ol className="tl-list">
        {[...sorted].reverse().map((e) => (
          <li key={e.no} className={e.driver !== null ? "risk" : undefined}>
            <span className="num">{day(e.date)}</span>
            <span>
              {e.text}
              <small>
                {e.rubric}, Meldung {e.no}
                {e.driver !== null ? ", erhöht das Risiko" : ""}
              </small>
            </span>
          </li>
        ))}
      </ol>
    </>
  );
}

function Sheet({ firm, inPortfolio, onAdd }: { firm: Firm; inPortfolio: boolean; onAdd: () => void }) {
  const s = step(firm);
  const reasons = [
    ...firm.reasons.map((text, i) => ({ text, up: true, weight: ["erhöht stark", "erhöht", "erhöht leicht"][i] ?? "erhöht" })),
    { text: firm.protective, up: false, weight: "senkt" },
  ];
  return (
    <article className="sheet">
      <header className="sheet-head">
        <div>
          <span className="eyebrow">Risikoauskunft</span>
          <h3>{firm.name}</h3>
          <p>
            <span className="num">{firm.uid}</span>, {firm.seat} {firm.canton}, {firm.form}, {firm.sector}
            {firm.status !== "aktiv" && <span className="flag">in Auflösung</span>}
          </p>
        </div>
        <p className="sheet-src">
          Stand {day(data.asOf)}
          <br />
          Quelle: Schweizerisches Handelsamtsblatt
        </p>
      </header>

      <div className="sheet-body">
        <div className="verdict">
          <span className="eyebrow">Ratingklasse</span>
          <div className="verdict-main">
            <span className="big-letter" style={{ color: RATING_COLOR[firm.rating] }}>
              {firm.rating}
            </span>
            <div>
              <strong>{RISK_WORD[firm.label] ?? firm.label}</strong>
              <span>
                Riskanter als {firm.percentile} % der bewerteten Firmen. Klasse {firm.rating} heisst {classRange(firm.rating)}.
              </span>
              {s !== 0 && (
                <span className={s > 0 ? "neg" : "pos"}>
                  Seit dem Vorquartal von {previous(firm)} auf {firm.rating}
                </span>
              )}
            </div>
          </div>
          <div className="ladder" aria-label={`Klasse ${firm.rating} auf der Skala A bis G`}>
            {RATINGS.map((r) => (
              <span key={r} className={r === firm.rating ? "on" : undefined}>
                <i style={{ background: RATING_COLOR[r] }} />
                {r}
              </span>
            ))}
          </div>
          <div className="noassets">
            <span className="eyebrow">Falls es zum Konkurs kommt</span>
            <p>
              <strong className="num">{pct(firm.noAssets, 0)}</strong>
              endet das Verfahren mangels Aktiven. Ungesicherte Forderungen gehen dann ganz verloren.
            </p>
          </div>
          <table className="compare">
            <tbody>
              <tr className="self">
                <th scope="row">Diese Firma</th>
                <td className="num">{pct(firm.p12)}</td>
              </tr>
              {benchmark(firm).map((b) => (
                <tr key={b.label}>
                  <th scope="row">{b.label}</th>
                  <td className="num">{pct(b.risk)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="sheet-main">
          <span className="eyebrow">Konkurswahrscheinlichkeit</span>
          <Odds firm={firm} />

          <span className="eyebrow">Gründe für die Einstufung</span>
          <ul className="reasons">
            {reasons.map((r) => (
              <li key={r.text} className={r.up ? "up" : "down"}>
                <span className="cat">{category(r.text)}</span>
                <span className="txt">{r.text}</span>
                <span className="eff">{r.weight}</span>
              </li>
            ))}
          </ul>

          <span className="eyebrow">Verlauf der letzten acht Quartale</span>
          <HistoryChart firm={firm} />
        </div>
      </div>

      <section className="sheet-foot">
        <span className="eyebrow">Meldungen im Handelsamtsblatt, letzte 24 Monate</span>
        <Timeline events={firm.events} />
      </section>

      <footer className="sheet-actions">
        <button type="button" className="btn btn-primary" disabled={inPortfolio} onClick={onAdd}>
          {inPortfolio ? "Im Portfolio" : "Ins Portfolio aufnehmen"}
        </button>
        <span>Der Bericht als PDF steht in der internen Fassung bereit.</span>
      </footer>
    </article>
  );
}

const EXAMPLES = (["G", "F", "E", "D", "C", "A"] as Rating[])
  .map((r) => data.firmsDemo.find((f) => f.rating === r))
  .filter((f): f is Firm => Boolean(f));

export function FirmaView({
  firm,
  onSelect,
  portfolio,
  onAdd,
}: {
  firm: Firm;
  onSelect: (f: Firm) => void;
  portfolio: string[];
  onAdd: (uid: string) => void;
}) {
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    setLoading(true);
    const t = setTimeout(() => setLoading(false), 260);
    return () => clearTimeout(t);
  }, [firm.uid]);

  return (
    <>
      <div className="check">
        <FirmSearch onPick={onSelect} placeholder="Firma, Ort oder UID eingeben" hotkey />
        <div className="examples">
          <span>Beispiele:</span>
          {EXAMPLES.map((f) => (
            <button key={f.uid} type="button" aria-pressed={f.uid === firm.uid} onClick={() => onSelect(f)}>
              <Mark rating={f.rating} size="s" />
              {f.name}
            </button>
          ))}
        </div>
      </div>
      {loading ? (
        <div className="sheet sheet-loading" aria-busy="true" aria-label="Auskunft wird erstellt">
          <i style={{ width: "36%", height: 26 }} />
          <i style={{ width: "54%" }} />
          <i style={{ width: "100%", height: 220, marginTop: 28 }} />
        </div>
      ) : (
        <Sheet firm={firm} inPortfolio={portfolio.includes(firm.uid)} onAdd={() => onAdd(firm.uid)} />
      )}
    </>
  );
}
