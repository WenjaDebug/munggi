import { useMemo } from "react";
import { RATINGS, chf, data, expectedLoss, pct, type Firm } from "./data";
import { BarCell, DataTable, Figures, FirmSearch, Mark, type Column } from "./ui";

export interface Position {
  uid: string;
  amount: number;
}

interface Row extends Position {
  firm: Firm;
  loss: number;
  change: number;
}

export function PortfolioView({
  positions,
  setPositions,
  lossOtherwise,
  setLossOtherwise,
  onOpen,
}: {
  positions: Position[];
  setPositions: (p: Position[]) => void;
  lossOtherwise: number;
  setLossOtherwise: (v: number) => void;
  onOpen: (f: Firm) => void;
}) {
  const rows: Row[] = useMemo(
    () =>
      positions.flatMap((p) => {
        const firm = data.firmsDemo.find((f) => f.uid === p.uid);
        if (!firm) return [];
        const prev = firm.history[firm.history.length - 2]?.rating ?? firm.rating;
        return [
          {
            ...p,
            firm,
            loss: expectedLoss(firm, p.amount, lossOtherwise),
            change: RATINGS.indexOf(firm.rating) - RATINGS.indexOf(prev),
          },
        ];
      }),
    [positions, lossOtherwise],
  );
  const total = rows.reduce((s, r) => s + r.amount, 0);
  const loss = rows.reduce((s, r) => s + r.loss, 0);
  const risky = rows.filter((r) => "EFG".includes(r.firm.rating)).reduce((s, r) => s + r.amount, 0);
  const worse = rows.filter((r) => r.change > 0).length;
  const maxP = Math.max(0.16, ...rows.map((r) => r.firm.p12));

  const update = (uid: string, amount: number) =>
    setPositions(positions.map((p) => (p.uid === uid ? { ...p, amount } : p)));

  const columns: Column<Row>[] = [
    {
      key: "name",
      label: "Firma",
      sort: (r) => r.firm.name,
      cell: (r) => (
        <button type="button" className="link" onClick={() => onOpen(r.firm)}>
          {r.firm.name}
        </button>
      ),
    },
    { key: "seat", label: "Sitz", width: "130px", sort: (r) => r.firm.seat, cell: (r) => <span className="muted">{r.firm.seat} {r.firm.canton}</span> },
    { key: "rating", label: "Klasse", width: "76px", sort: (r) => r.firm.rating, cell: (r) => <Mark rating={r.firm.rating} size="s" /> },
    {
      key: "change",
      label: "Seit Vorquartal",
      width: "150px",
      sort: (r) => r.change,
      cell: (r) => {
        if (r.change === 0) return <span className="muted">unverändert</span>;
        const prev = RATINGS[RATINGS.indexOf(r.firm.rating) - r.change];
        return <span className={r.change > 0 ? "neg" : "pos"}>von {prev} auf {r.firm.rating}</span>;
      },
    },
    { key: "p12", label: "Risiko 12 Monate", width: "170px", align: "right", sort: (r) => r.firm.p12, cell: (r) => <BarCell value={r.firm.p12} max={maxP} /> },
    {
      key: "amount",
      label: "Forderung CHF",
      width: "150px",
      align: "right",
      sort: (r) => r.amount,
      cell: (r) => (
        <input
          className="amount num"
          inputMode="numeric"
          aria-label={`Forderung gegenüber ${r.firm.name} in Franken`}
          value={chf(r.amount)}
          onChange={(e) => update(r.uid, Number(e.target.value.replace(/[^0-9]/g, "")) || 0)}
        />
      ),
    },
    { key: "loss", label: "Erwarteter Verlust CHF", width: "180px", align: "right", sort: (r) => r.loss, cell: (r) => <span className="num">{chf(r.loss)}</span> },
    {
      key: "remove",
      label: "",
      width: "44px",
      align: "right",
      cell: (r) => (
        <button
          type="button"
          className="icon-btn"
          aria-label={`${r.firm.name} entfernen`}
          onClick={() => setPositions(positions.filter((p) => p.uid !== r.uid))}
        >
          ×
        </button>
      ),
    },
  ];

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h2>Portfolio</h2>
          <p className="muted">
            Kunden und offene Forderungen eintragen. Munggi rechnet, wie viel davon in den nächsten zwölf
            Monaten voraussichtlich verloren geht.
          </p>
        </div>
        <div className="toolbar">
          <label className="field">
            Verlust bei durchgeführtem Verfahren
            <span className="field-unit">
              <input
                className="num"
                type="number"
                min={0}
                max={100}
                step={5}
                value={Math.round(lossOtherwise * 100)}
                onChange={(e) => setLossOtherwise(Math.min(100, Math.max(0, Number(e.target.value))) / 100)}
              />
              %
            </span>
          </label>
          <FirmSearch
            placeholder="Firma hinzufügen"
            exclude={positions.map((p) => p.uid)}
            onPick={(f) => setPositions([...positions, { uid: f.uid, amount: 10000 }])}
          />
        </div>
      </header>

      <Figures
        items={[
          { label: "Offene Forderungen", value: `CHF ${chf(total)}`, note: `${rows.length} Firmen` },
          { label: "Erwarteter Verlust in 12 Monaten", value: `CHF ${chf(loss)}`, note: total ? `${pct(loss / total)} der Forderungen` : undefined },
          { label: "Bei Firmen der Klassen E bis G", value: `CHF ${chf(risky)}`, note: total ? `${pct(risky / total, 0)} der Forderungen` : undefined },
          { label: "Seit Vorquartal verschlechtert", value: String(worse), note: worse === 1 ? "Firma" : "Firmen" },
        ]}
      />

      {rows.length ? (
        <DataTable wide columns={columns} rows={rows} rowKey={(r) => r.uid} initialSort={{ key: "loss", desc: true }} caption="Portfolio" />
      ) : (
        <p className="empty">
          Das Portfolio ist leer. Über «Firma hinzufügen» lassen sich Beispielfirmen eintragen.
        </p>
      )}
      <p className="note">
        Erwarteter Verlust = Forderung × Konkursrisiko × Verlustquote. Wird ein Konkurs mangels Aktiven
        eingestellt, rechnet Munggi mit 100 %, sonst mit dem oben gewählten Anteil.
      </p>
    </div>
  );
}
