import { useState } from "react";
import { CANTON_NAME, data, int, pct } from "./data";
import { BarCell, DataTable, Figures, Section, type Column } from "./ui";

// Kachelkarte: jede Kachel ein Kanton, Lage ungefähr geografisch (Spalte, Zeile).
const TILES: Record<string, [number, number]> = {
  SH: [4, 0],
  BS: [1, 1], BL: [2, 1], AG: [3, 1], ZH: [4, 1], TG: [5, 1],
  JU: [0, 2], SO: [1, 2], LU: [3, 2], ZG: [4, 2], SG: [6, 2], AR: [7, 2],
  NE: [0, 3], BE: [1, 3], OW: [3, 3], NW: [4, 3], SZ: [5, 3], GL: [6, 3], AI: [7, 3],
  VD: [0, 4], FR: [1, 4], UR: [4, 4], GR: [6, 4],
  GE: [0, 5], VS: [2, 5], TI: [4, 5],
};
type Canton = (typeof data.cantons)[number];
type Form = (typeof data.forms)[number];

export function BarometerView() {
  const [focus, setFocus] = useState<string | null>(null);
  const risks = data.cantons.map((c) => c.risk);
  const min = Math.min(...risks);
  const max = Math.max(...risks);
  const high = data.classes.filter((c) => "FG".includes(c.code)).reduce((s, c) => s + c.firms, 0);
  const shade = (risk: number) => 0.08 + 0.82 * ((risk - min) / (max - min));
  const S = 58;

  const cantonCols: Column<Canton>[] = [
    { key: "code", label: "Kanton", sort: (c) => CANTON_NAME[c.code], cell: (c) => <>{CANTON_NAME[c.code]} <span className="muted">{c.code}</span></> },
    { key: "firms", label: "Firmen", align: "right", width: "96px", sort: (c) => c.firms, cell: (c) => <span className="num">{int(c.firms)}</span> },
    { key: "risk", label: "Mittleres Risiko", align: "right", width: "170px", sort: (c) => c.risk, cell: (c) => <BarCell value={c.risk} max={max} digits={2} /> },
    { key: "top5", label: "Unter den riskantesten 5 %", align: "right", width: "200px", sort: (c) => c.top5, cell: (c) => <span className="num">{pct(c.top5)}</span> },
  ];
  const formCols: Column<Form>[] = [
    { key: "name", label: "Rechtsform", sort: (f) => f.name, cell: (f) => f.name },
    { key: "firms", label: "Firmen", align: "right", width: "96px", sort: (f) => f.firms, cell: (f) => <span className="num">{int(f.firms)}</span> },
    { key: "risk", label: "Mittleres Risiko", align: "right", width: "170px", sort: (f) => f.risk, cell: (f) => <BarCell value={f.risk} max={Math.max(...data.forms.map((x) => x.risk))} digits={2} /> },
  ];

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h2>Konkursbarometer</h2>
          <p className="muted">
            Echte Durchschnittswerte aus allen bewerteten Firmen, Stand {data.asOf.split("-").reverse().join(".")}.
            Das Barometer enthält keine einzelne Firma.
          </p>
        </div>
      </header>

      <Figures
        items={[
          { label: "Bewertete Firmen", value: int(data.firms) },
          { label: "Mittleres Konkursrisiko in 12 Monaten", value: pct(data.meanRisk, 2) },
          { label: "Firmen in Klasse F oder G", value: pct(high / data.firms), note: `${int(high)} Firmen` },
          { label: "Höchster Kantonswert", value: pct(max, 2), note: CANTON_NAME[data.cantons.find((c) => c.risk === max)!.code] },
        ]}
      />

      <div className="split">
        <Section title="Risiko je Kanton" aside="Spaltenkopf anklicken, um zu sortieren">
          <DataTable
            wide
            columns={cantonCols}
            rows={data.cantons}
            rowKey={(c) => c.code}
            initialSort={{ key: "risk", desc: true }}
            selected={focus ?? undefined}
            onRow={(c) => setFocus(c.code === focus ? null : c.code)}
          />
        </Section>
        <div>
          <Section title="Karte" aside="je dunkler, desto höher das mittlere Risiko">
            <svg className="tiles" viewBox={`0 0 ${8 * S} ${6 * S}`} role="img" aria-label="Mittleres Konkursrisiko je Kanton als Kachelkarte">
              {data.cantons.map((c) => {
                const [col, row] = TILES[c.code];
                const a = shade(c.risk);
                return (
                  <g
                    key={c.code}
                    transform={`translate(${col * S},${row * S})`}
                    className={focus === c.code ? "tile on" : "tile"}
                    onClick={() => setFocus(c.code === focus ? null : c.code)}
                  >
                    <title>{`${CANTON_NAME[c.code]}: ${pct(c.risk, 2)}, ${int(c.firms)} Firmen`}</title>
                    <rect x="1.5" y="1.5" width={S - 3} height={S - 3} rx="3" fill={`rgba(14,42,35,${a.toFixed(3)})`} />
                    <text x={S / 2} y={S / 2 - 3} className={a > 0.5 ? "tile-code inv" : "tile-code"}>{c.code}</text>
                    <text x={S / 2} y={S / 2 + 13} className={a > 0.5 ? "tile-val inv" : "tile-val"}>{(c.risk * 100).toFixed(1)}</text>
                  </g>
                );
              })}
            </svg>
          </Section>
          <Section title="Risiko je Rechtsform">
            <DataTable columns={formCols} rows={data.forms} rowKey={(f) => f.code} initialSort={{ key: "risk", desc: true }} />
            <p className="note">Einzelunternehmen werden aus Gründen des Datenschutzes nicht ausgewiesen.</p>
          </Section>
        </div>
      </div>
    </div>
  );
}
