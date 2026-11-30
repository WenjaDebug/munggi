import raw from "./data/munggi.json";

export type Rating = "A" | "B" | "C" | "D" | "E" | "F" | "G";

export interface GazetteEvent {
  date: string;
  rubric: string;
  text: string;
  /** Index der Begründung, zu der die Meldung gehört, sonst null. */
  driver: number | null;
  no: string;
}

export interface Firm {
  uid: string;
  name: string;
  seat: string;
  canton: string;
  form: string;
  formCode: string;
  sector: string;
  status: string;
  rating: Rating;
  label: string;
  p3: number;
  p6: number;
  p12: number;
  percentile: number;
  noAssets: number;
  reasons: string[];
  protective: string;
  history: { date: string; p: number; rating: Rating }[];
  events: GazetteEvent[];
}

export interface RatingClass {
  code: Rating;
  upper: number;
  label: string;
  firms: number;
}

export const data = raw as unknown as {
  asOf: string;
  firms: number;
  meanRisk: number;
  meanP3: number;
  meanP6: number;
  classes: RatingClass[];
  cantons: { code: string; firms: number; risk: number; top5: number }[];
  forms: { code: string; name: string; firms: number; risk: number; top5: number }[];
  firmsDemo: Firm[];
  model: {
    trainStart: string;
    trainEnd: string;
    testStart: string;
    gini: number;
    test: Record<string, number>;
    ratingTest: {
      rating: Rating;
      label: string;
      firms: number;
      share_firms: number;
      predicted: number;
      observed: number;
      share_bankruptcies: number;
    }[];
    horizons: {
      months: number;
      base_rate: number;
      roc_auc: number;
      lift_top1: number;
      recall_top10: number;
    }[];
    quarters: { snapshot: string; n: number; base_rate: number; roc_auc: number; pr_auc: number }[];
    backtest: Record<string, number | string>;
    ablation: { without: string; roc_auc: number; pr_auc: number }[];
  };
};

export const RATINGS: Rating[] = ["A", "B", "C", "D", "E", "F", "G"];

export const RATING_COLOR: Record<Rating, string> = {
  A: "#1F6B52",
  B: "#4E8F66",
  C: "#9BB069",
  D: "#E0B64A",
  E: "#E58A3A",
  F: "#D9552F",
  G: "#A8231F",
};

export const RISK_WORD: Record<string, string> = {
  "sehr tief": "Sehr tiefes Risiko",
  tief: "Tiefes Risiko",
  "eher tief": "Eher tiefes Risiko",
  mittel: "Mittleres Risiko",
  erhöht: "Erhöhtes Risiko",
  hoch: "Hohes Risiko",
  "sehr hoch": "Sehr hohes Risiko",
};

export const CANTON_NAME: Record<string, string> = {
  AG: "Aargau", AI: "Appenzell Innerrhoden", AR: "Appenzell Ausserrhoden", BE: "Bern",
  BL: "Basel-Landschaft", BS: "Basel-Stadt", FR: "Freiburg", GE: "Genf", GL: "Glarus",
  GR: "Graubünden", JU: "Jura", LU: "Luzern", NE: "Neuenburg", NW: "Nidwalden",
  OW: "Obwalden", SG: "St. Gallen", SH: "Schaffhausen", SO: "Solothurn", SZ: "Schwyz",
  TG: "Thurgau", TI: "Tessin", UR: "Uri", VD: "Waadt", VS: "Wallis", ZG: "Zug", ZH: "Zürich",
};

/** Untere und obere Grenze einer Klasse als Text, z. B. «8 bis 16 %». */
export function classRange(code: Rating): string {
  const i = RATINGS.indexOf(code);
  const lower = i === 0 ? 0 : data.classes[i - 1].upper;
  const upper = data.classes[i].upper;
  const f = (v: number) => `${+(v * 100).toFixed(1)}`;
  if (i === 0) return `unter ${f(upper)} %`;
  if (i === RATINGS.length - 1) return `über ${f(lower)} %`;
  return `${f(lower)} bis ${f(upper)} %`;
}

export const pct = (v: number, digits = 1) => `${(v * 100).toFixed(digits)} %`;
export const int = (v: number) => Math.round(v).toLocaleString("de-CH").replace(/[’’]/g, "'");
export const chf = (v: number) => int(v);
export const day = (iso: string) => {
  const [y, m, d] = iso.split("-");
  return `${d}.${m}.${y}`;
};
export const quarter = (iso: string) => {
  const [y, m] = iso.split("-");
  return `Q${Math.ceil(+m / 3)} ${y.slice(2)}`;
};

export function findFirms(query: string, limit = 8): Firm[] {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  const bare = q.replace(/[^a-z0-9]/g, "");
  return data.firmsDemo
    .filter(
      (f) =>
        f.name.toLowerCase().includes(q) ||
        f.seat.toLowerCase().includes(q) ||
        (bare.length >= 3 && f.uid.toLowerCase().replace(/[^a-z0-9]/g, "").includes(bare)),
    )
    .slice(0, limit);
}

/** Erwarteter Verlust: bei Einstellung mangels Aktiven ganz, sonst zum angenommenen Anteil. */
export function expectedLoss(f: Firm, amount: number, lossOtherwise: number): number {
  return amount * f.p12 * (f.noAssets + (1 - f.noAssets) * lossOtherwise);
}

export function benchmark(f: Firm) {
  const canton = data.cantons.find((c) => c.code === f.canton);
  const form = data.forms.find((c) => c.code === f.formCode);
  return [
    { label: "Schweiz", risk: data.meanRisk, firms: data.firms },
    ...(canton ? [{ label: `Kanton ${CANTON_NAME[f.canton] ?? f.canton}`, risk: canton.risk, firms: canton.firms }] : []),
    ...(form ? [{ label: `Rechtsform ${f.form}`, risk: form.risk, firms: form.firms }] : []),
  ];
}
