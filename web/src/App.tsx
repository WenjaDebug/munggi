import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { BarometerView } from "./Barometer";
import { RATING_COLOR, classRange, data, day, int, pct, type Firm } from "./data";
import { FirmaView } from "./Firma";
import hero from "./hero.jpg";
import { InfoView } from "./Info";
import { MethodeView, REPO } from "./Methode";
import { PortfolioView, type Position } from "./Portfolio";
import { RueckblickView, retroData } from "./Rueckblick";
import { Logo } from "./ui";

const ALL_TABS = [
  { key: "firma", label: "Firma prüfen", next: "Eine Firma prüfen", about: "Einstufung, Gründe und Meldungen einer einzelnen Firma." },
  { key: "portfolio", label: "Portfolio", next: "Portfolio", about: "Mehrere Kunden auf einmal überwachen und den erwarteten Ausfall rechnen." },
  { key: "barometer", label: "Barometer", next: "Konkursbarometer", about: "Wo in der Schweiz das Konkursrisiko gerade hoch ist, nach Kanton und Branche." },
  { key: "rueckblick", label: "Rückblick", next: "Rückblick auf echte Konkurse", about: "Wie Munggi Firmen eingestuft hat, die danach tatsächlich in Konkurs gingen." },
  { key: "methode", label: "Methode", next: "Methode und Güte", about: "Daten, Modell und wie treffsicher Munggi ist." },
  { key: "info", label: "Über Munggi", next: "Über Munggi", about: "Was Munggi ist, was hier echt ist und warum keine echten Firmen gezeigt werden." },
] as const;
const TABS = ALL_TABS.filter((x) => x.key !== "rueckblick" || retroData);
type Tab = (typeof ALL_TABS)[number]["key"];
/** Anker innerhalb eines Bereichs: Hash -> Bereich */
const ANCHORS: Record<string, Tab> = { "keine-namen": "info" };

function fromHash(): { tab: Tab; anchor?: string } {
  const h = decodeURIComponent(window.location.hash.slice(1));
  if (h !== "firma" && TABS.some((x) => x.key === h)) return { tab: h as Tab };
  if (ANCHORS[h]) return { tab: ANCHORS[h], anchor: h };
  return { tab: "firma", anchor: h === "firma" ? "firma" : undefined };
}

const menuH = () => (document.querySelector(".menu") as HTMLElement | null)?.offsetHeight ?? 64;
const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Am Ende jedes Bereichs: der nächste Bereich, damit man der Reihe nach weiterlesen kann. */
function NextChapter({ current }: { current: Tab }) {
  const i = TABS.findIndex((x) => x.key === current);
  const next = TABS[(i + 1) % TABS.length];
  const home = next.key === "firma";
  return (
    <a className="next" href={`#${next.key}`}>
      <span className="next-kicker">{home ? "Zurück zum Anfang" : "Weiter"}</span>
      <span className="next-title">{next.next}</span>
      <span className="next-about">{next.about}</span>
      <svg className="next-arrow" viewBox="0 0 40 24" aria-hidden="true">
        <path d="M0 12h37M27 2l10 10-10 10" fill="none" stroke="currentColor" strokeWidth="2" />
      </svg>
    </a>
  );
}

const START =
  [...data.firmsDemo]
    .filter((f) => f.rating === "F" && f.status === "aktiv")
    .sort((x, y) => y.events.filter((e) => e.driver !== null).length - x.events.filter((e) => e.driver !== null).length)[0] ??
  data.firmsDemo[0];
const AMOUNTS = [18000, 42500, 7200, 120000, 64000, 9800];
const SEED: Position[] = [1, 7, 12, 17, 22, 30].map((i, k) => ({
  uid: data.firmsDemo[i % data.firmsDemo.length].uid,
  amount: AMOUNTS[k],
}));

function Scale() {
  return (
    <div className="scale">
      <div className="scale-head">
        <strong>So verteilen sich die {int(data.firms)} Firmen auf die Risikoklassen</strong>
        <span>Breite = Anteil der Firmen</span>
      </div>
      <div className="scale-bar" role="img" aria-label="Verteilung der Firmen auf die Ratingklassen A bis G">
        {data.classes.map((c) => {
          const share = c.firms / data.firms;
          return (
            <div
              key={c.code}
              className={share < 0.035 ? "seg tiny" : "seg"}
              style={{ flex: `${share} 1 0` }}
              title={`Klasse ${c.code}, ${c.label}: ${int(c.firms)} Firmen, Konkursrisiko ${classRange(c.code)}`}
            >
              <i style={{ background: RATING_COLOR[c.code] }} />
              <span style={share < 0.035 ? { color: RATING_COLOR[c.code] } : undefined}>
                <b>{c.code}</b>
                {/* Schmale Klassen nur mit Buchstaben, sonst überlappen die Beschriftungen */}
                {share >= 0.06 && (
                  <em>
                    {" "}
                    {share >= 0.14 ? `${c.label}, ` : ""}
                    {pct(share, 0)}
                  </em>
                )}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function App() {
  const [firm, setFirm] = useState<Firm>(START);
  const [positions, setPositions] = useState<Position[]>(SEED);
  const [lossOtherwise, setLossOtherwise] = useState(0.9);
  const [view, setView] = useState<Tab>(() => fromHash().tab);
  const [onFirma, setOnFirma] = useState(false);
  const pendingAnchor = useRef<string | undefined>(fromHash().anchor);
  const t = data.model.test;
  const home = view === "firma";

  // Auf der Startseite: Menüpunkt «Firma prüfen» markieren, sobald man unter dem Kopf ist
  useEffect(() => {
    if (!home) return;
    const onScroll = () => setOnFirma((document.getElementById("firma")?.getBoundingClientRect().top ?? 1e9) < 200);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [home]);

  // Bereichswechsel über die Adresse (#portfolio usw.), damit Zurück und Links funktionieren.
  useEffect(() => {
    if ("scrollRestoration" in history) history.scrollRestoration = "manual";
    const onHash = () => {
      const { tab, anchor } = fromHash();
      pendingAnchor.current = anchor;
      switchTo(tab);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  });

  // Nach dem Wechsel: an den Anfang oder zum gewünschten Anker
  useLayoutEffect(() => {
    const a = pendingAnchor.current;
    pendingAnchor.current = undefined;
    const el = a ? document.getElementById(a) : null;
    window.scrollTo({ top: el ? el.getBoundingClientRect().top + window.scrollY - menuH() : 0, behavior: "instant" });
  }, [view]);

  function switchTo(tab: Tab) {
    if (tab === view) {
      const a = pendingAnchor.current;
      pendingAnchor.current = undefined;
      const el = a ? document.getElementById(a) : null;
      const top = el ? el.getBoundingClientRect().top + window.scrollY - menuH() : 0;
      window.scrollTo({ top, behavior: reduced() ? "instant" : "smooth" });
      return;
    }
    const doc = document as Document & { startViewTransition?: (cb: () => void) => unknown };
    if (doc.startViewTransition && !reduced()) doc.startViewTransition(() => flushSync(() => setView(tab)));
    else setView(tab);
  }

  const open = (f: Firm) => {
    setFirm(f);
    if (window.location.hash !== "#firma") window.location.hash = "firma";
    else switchTo("firma");
  };

  const active = (k: Tab) => (k === "firma" ? home && onFirma : view === k);

  return (
    <>
      <nav className="menu" aria-label="Bereiche">
        <div className="wrap menu-in">
          <a href="#" className="menu-logo" aria-label="Munggi, Startseite" onClick={(e) => {
            e.preventDefault();
            history.pushState(null, "", window.location.pathname);
            pendingAnchor.current = undefined;
            switchTo("firma");
          }}>
            <Logo dark />
          </a>
          <div className="menu-links">
            {TABS.filter((x) => x.key !== "info").map((x) => (
              <a key={x.key} href={`#${x.key}`} aria-current={active(x.key) ? "page" : undefined}>
                {x.label}
              </a>
            ))}
          </div>
          <a href="#info" className="menu-info" aria-current={view === "info" ? "page" : undefined}>
            Über Munggi
          </a>
        </div>
      </nav>

      <main className="chapter" key={view}>
        {home && (
          <>
            <header className="hero">
              <div className="hero-img" style={{ backgroundImage: `url(${hero})` }} />
              <div className="wrap">
                <h1>Munggi pfeift, bevor der Konkurs im Amtsblatt steht.</h1>
                <p className="lead">
                  Jeden Morgen liest Munggi die neuen Meldungen im Schweizerischen Handelsamtsblatt und schätzt
                  für jede Firma, wie wahrscheinlich ein Konkurs in den nächsten zwölf Monaten ist. Mit Klasse von
                  A bis G und den Gründen dafür.
                </p>
                <p className="lead lead-punch">
                  Konkurse kommen selten aus heiterem Himmel. Die ersten Spuren stehen oft Monate vorher im Amtsblatt,
                  und Munggi liest sie, bevor es teuer wird.
                </p>
                <dl className="hero-stats">
                  <div>
                    <dt>{int(data.firms)}</dt>
                    <dd>Firmen täglich neu bewertet</dd>
                  </div>
                  <div>
                    <dt>{pct(t.recall_top10, 0)}</dt>
                    <dd>der Konkurse stehen im riskantesten Zehntel</dd>
                  </div>
                  <div>
                    <dt className="signal">{t.lift_top1.toFixed(0)}×</dt>
                    <dd>mehr Konkurse im obersten Prozent als im Durchschnitt</dd>
                  </div>
                </dl>
              </div>
            </header>
            <div className="wrap">
              <Scale />
            </div>
          </>
        )}
        <section id={home ? "firma" : `bereich-${view}`} className="part">
          <div className="wrap">
            {view === "firma" && (
              <>
                <header className="part-head">
                  <h2>Eine Firma prüfen</h2>
                  <p>
                    Die Firmen hier sind erfunden. Echte Einzelbewertungen werden bewusst nicht veröffentlicht,{" "}
                    <a href="#keine-namen">warum</a>.
                  </p>
                </header>
                <FirmaView
                  firm={firm}
                  onSelect={setFirm}
                  portfolio={positions.map((p) => p.uid)}
                  onAdd={(uid) => setPositions([...positions, { uid, amount: 10000 }])}
                />
              </>
            )}
            {view === "portfolio" && (
              <PortfolioView
                positions={positions}
                setPositions={setPositions}
                lossOtherwise={lossOtherwise}
                setLossOtherwise={setLossOtherwise}
                onOpen={open}
              />
            )}
            {view === "barometer" && <BarometerView />}
            {view === "rueckblick" && retroData && <RueckblickView retro={retroData} />}
            {view === "methode" && <MethodeView />}
            {view === "info" && <InfoView />}
            <NextChapter current={view} />
          </div>
        </section>
      </main>

      <footer className="foot">
        <div className="wrap foot-in">
          <span>
            Munggi, Frühwarnung für Firmenkonkurse in der Schweiz. Datenstand {day(data.asOf)}.
            <br />
            Statistische Schätzung aus Meldungen des Schweizerischen Handelsamtsblatts, keine Bonitätsauskunft.
          </span>
          <span className="foot-links">
            <a href="#info">Über Munggi</a>
            <a href="#keine-namen">Warum keine echten Firmen</a>
            <a href={REPO}>Code auf GitHub</a>
          </span>
        </div>
      </footer>
    </>
  );
}
