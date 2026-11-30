import { useEffect, useState } from "react";
import { BarometerView } from "./Barometer";
import { RATING_COLOR, classRange, data, day, int, pct, type Firm } from "./data";
import { FirmaView } from "./Firma";
import hero from "./hero.jpg";
import { MethodeView } from "./Methode";
import { PortfolioView, type Position } from "./Portfolio";
import { RueckblickView, retroData } from "./Rueckblick";
import { Logo } from "./ui";

const TABS = [
  { key: "firma", label: "Firma prüfen" },
  { key: "portfolio", label: "Portfolio" },
  { key: "barometer", label: "Barometer" },
  { key: "rueckblick", label: "Rückblick" },
  { key: "methode", label: "Methode" },
] as const;
type Tab = (typeof TABS)[number]["key"];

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
                <em>
                  {" "}
                  {share >= 0.14 ? `${c.label}, ` : ""}
                  {pct(share, 0)}
                </em>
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
  const [current, setCurrent] = useState<Tab>("firma");
  const [stuck, setStuck] = useState(false);
  const t = data.model.test;

  // Die schmale Leiste erscheint, sobald der Kopf aus dem Bild ist, und zeigt den aktuellen Abschnitt.
  useEffect(() => {
    const onScroll = () => {
      setStuck(window.scrollY > (document.getElementById("firma")?.offsetTop ?? 900) - 80);
      const hit = [...TABS].reverse().find((x) => (document.getElementById(x.key)?.getBoundingClientRect().top ?? 1e9) < 140);
      setCurrent(hit?.key ?? "firma");
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const go = (key: Tab) => document.getElementById(key)?.scrollIntoView({ behavior: "smooth", block: "start" });
  const open = (f: Firm) => {
    setFirm(f);
    go("firma");
  };

  return (
    <>
      <nav className={stuck ? "topbar on" : "topbar"} aria-label="Abschnitte">
        <div className="wrap bar-in">
          <Logo dark />
          <div className="bar-links">
            {TABS.map((x) => (
              <a key={x.key} href={`#${x.key}`} aria-current={current === x.key ? "true" : undefined}>
                {x.label}
              </a>
            ))}
          </div>
        </div>
      </nav>

      <header className="hero">
        <div className="hero-img" style={{ backgroundImage: `url(${hero})` }} />
        <div className="wrap">
          <div className="hero-nav">
            <Logo />
            <nav aria-label="Bereiche">
              {TABS.map((x) => (
                <a key={x.key} href={`#${x.key}`}>
                  {x.label}
                </a>
              ))}
            </nav>
          </div>
          <h1>Munggi pfeift, bevor der Konkurs im Amtsblatt steht.</h1>
          <p className="lead">
            Jeden Morgen liest Munggi die neuen Meldungen im Schweizerischen Handelsamtsblatt und schätzt
            für jede Firma, wie wahrscheinlich ein Konkurs in den nächsten zwölf Monaten ist. Mit Klasse von
            A bis G und den Gründen dafür.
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

      <main>
        <section id="firma" className="part">
          <div className="wrap">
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
          </div>
        </section>
        <section id="portfolio" className="part">
          <div className="wrap">
            <PortfolioView
              positions={positions}
              setPositions={setPositions}
              lossOtherwise={lossOtherwise}
              setLossOtherwise={setLossOtherwise}
              onOpen={open}
            />
          </div>
        </section>
        <section id="barometer" className="part">
          <div className="wrap">
            <BarometerView />
          </div>
        </section>
        {retroData && (
          <section id="rueckblick" className="part">
            <div className="wrap">
              <RueckblickView retro={retroData} />
            </div>
          </section>
        )}
        <section id="methode" className="part">
          <div className="wrap">
            <MethodeView />
          </div>
        </section>
      </main>

      <footer className="foot">
        <div className="wrap foot-in">
          <span>Munggi, Frühwarnung für Firmenkonkurse in der Schweiz. Stand {day(data.asOf)}.</span>
          <span>
            Daten: Schweizerisches Handelsamtsblatt. Statistische Schätzung, keine Bonitätsauskunft. Einzelne
            Firmen in dieser öffentlichen Fassung sind erfunden (<a href="#keine-namen">warum</a>).
          </span>
        </div>
      </footer>
    </>
  );
}
