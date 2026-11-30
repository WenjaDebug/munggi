import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { RATING_COLOR, findFirms, pct, type Firm, type Rating } from "./data";

export function Logo({ dark = false }: { dark?: boolean }) {
  return (
    <span className={`logo${dark ? " logo-dark" : ""}`}>
      <svg width="32" height="24" viewBox="0 0 40 30" aria-hidden="true">
        <path d="M0 30 L12 11 L18 18 L27 4 L40 30 Z" fill="currentColor" />
        <circle cx="12" cy="4" r="4" fill="#F0622D" />
      </svg>
      Munggi
    </span>
  );
}

/** Ratingklasse als kleines Feld. Die Farbe trägt hier Bedeutung, sonst bleibt die Seite neutral. */
export function Mark({ rating, size = "m" }: { rating: Rating; size?: "s" | "m" | "l" }) {
  return (
    <span
      className={`mark mark-${size}`}
      style={{ background: RATING_COLOR[rating] }}
      aria-label={`Klasse ${rating}`}
    >
      {rating}
    </span>
  );
}

/** Zahl mit dünnem Balken: der Balken zeigt den Wert relativ zu `max`. */
export function BarCell({ value, max, digits = 1 }: { value: number; max: number; digits?: number }) {
  return (
    <span className="barcell">
      <span className="num">{pct(value, digits)}</span>
      <span className="bar" aria-hidden="true">
        <i style={{ width: `${Math.min(100, (value / max) * 100)}%` }} />
      </span>
    </span>
  );
}

export interface Column<T> {
  key: string;
  label: string;
  align?: "right";
  width?: string;
  sort?: (row: T) => number | string;
  cell: (row: T) => ReactNode;
}

/** Tabelle mit sortierbaren Spalten. Klick auf den Kopf sortiert, zweiter Klick dreht um. */
export function DataTable<T>({
  columns,
  rows,
  rowKey,
  initialSort,
  onRow,
  selected,
  caption,
  wide,
}: {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  initialSort?: { key: string; desc: boolean };
  onRow?: (row: T) => void;
  selected?: string;
  caption?: string;
  /** Viele Spalten: auf schmalen Bildschirmen seitlich scrollen statt quetschen */
  wide?: boolean;
}) {
  const [sort, setSort] = useState(initialSort);
  const sorted = useMemo(() => {
    const col = columns.find((c) => c.key === sort?.key);
    if (!col?.sort || !sort) return rows;
    const get = col.sort;
    return [...rows].sort((a, b) => {
      const x = get(a);
      const y = get(b);
      const order = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), "de");
      return sort.desc ? -order : order;
    });
  }, [rows, columns, sort]);
  return (
    <div className="table-wrap">
      <table className={wide ? "table table-wide" : "table"}>
        {caption && <caption className="sr">{caption}</caption>}
        <thead>
          <tr>
            {columns.map((c) => {
              const active = sort?.key === c.key;
              return (
                <th
                  key={c.key}
                  className={c.align === "right" ? "r" : undefined}
                  style={c.width ? { width: c.width } : undefined}
                  aria-sort={active ? (sort!.desc ? "descending" : "ascending") : undefined}
                >
                  {c.sort ? (
                    <button
                      type="button"
                      className="th-sort"
                      onClick={() => setSort({ key: c.key, desc: active ? !sort!.desc : c.align === "right" })}
                    >
                      {c.label}
                      <span className="caret" aria-hidden="true">
                        {active ? (sort!.desc ? "▾" : "▴") : ""}
                      </span>
                    </button>
                  ) : (
                    c.label
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row) => {
            const key = rowKey(row);
            return (
              <tr
                key={key}
                className={`${onRow ? "clickable" : ""}${selected === key ? " selected" : ""}`}
                onClick={onRow ? () => onRow(row) : undefined}
              >
                {columns.map((c) => (
                  <td key={c.key} className={c.align === "right" ? "r" : undefined}>
                    {c.cell(row)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** Suchfeld mit Vorschlägen. Pfeiltasten wählen, Enter übernimmt, «/» setzt den Fokus. */
export function FirmSearch({
  onPick,
  placeholder = "Firma oder UID suchen",
  hotkey = false,
  exclude,
}: {
  onPick: (firm: Firm) => void;
  placeholder?: string;
  hotkey?: boolean;
  exclude?: string[];
}) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const hits = useMemo(() => findFirms(q).filter((f) => !exclude?.includes(f.uid)), [q, exclude]);

  useEffect(() => {
    if (!hotkey) return;
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if (e.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA") {
        e.preventDefault();
        input.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [hotkey]);

  const pick = (f: Firm) => {
    onPick(f);
    setQ("");
    setOpen(false);
    input.current?.blur();
  };

  return (
    <div className="search">
      <input
        ref={input}
        type="search"
        value={q}
        placeholder={placeholder}
        aria-label={placeholder}
        role="combobox"
        aria-expanded={open && q.length > 0}
        aria-controls="search-list"
        autoComplete="off"
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
          setActive(0);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 120)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") setActive((i) => Math.min(hits.length - 1, i + 1));
          else if (e.key === "ArrowUp") setActive((i) => Math.max(0, i - 1));
          else if (e.key === "Enter" && hits[active]) pick(hits[active]);
          else if (e.key === "Escape") setOpen(false);
          else return;
          e.preventDefault();
        }}
      />
      {hotkey && !q && <kbd aria-hidden="true">/</kbd>}
      {open && q.trim() && (
        <ul id="search-list" className="search-list" role="listbox">
          {hits.length === 0 && (
            <li className="search-empty">
              Keine Firma gefunden. Echte Firmen werden hier bewusst nicht gezeigt (
              <a href="#keine-namen">warum</a>). Hinterlegt sind nur erfundene Firmen, etwa «Beispiel»,
              «Gastro» oder «Holding».
            </li>
          )}
          {hits.map((f, i) => (
            <li
              key={f.uid}
              role="option"
              aria-selected={i === active}
              className={i === active ? "active" : undefined}
              onMouseEnter={() => setActive(i)}
              onMouseDown={(e) => {
                e.preventDefault();
                pick(f);
              }}
            >
              <Mark rating={f.rating} size="s" />
              <span className="search-name">{f.name}</span>
              <span className="search-meta">
                {f.seat} {f.canton}
              </span>
              <span className="num search-p">{pct(f.p12)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Kennzahlenzeile: nebeneinander, durch feine Linien getrennt, ohne Kacheln. */
export function Figures({ items }: { items: { label: string; value: ReactNode; note?: ReactNode }[] }) {
  return (
    <dl className="figures">
      {items.map((it) => (
        <div key={it.label}>
          <dt>{it.label}</dt>
          <dd className="num">{it.value}</dd>
          {it.note && <dd className="figures-note">{it.note}</dd>}
        </div>
      ))}
    </dl>
  );
}

export function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="block">
      <header className="block-head">
        <h3>{title}</h3>
        {aside && <div className="block-aside">{aside}</div>}
      </header>
      {children}
    </section>
  );
}

/** Breite eines Elements in Pixeln, damit Diagramme in echter Grösse statt skaliert gezeichnet werden. */
export function useWidth<E extends HTMLElement>(initial: number) {
  const ref = useRef<E>(null);
  const [width, setWidth] = useState(initial);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.max(240, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}
