"""Erscheinungsbild der App nach dem Gestaltungsentwurf (Moda).

Grundton ist ein dunkles Tannengrün mit hellem Papier, dazu ein einziges Signal-Orange. Die
Ratingskala von A (grün) bis G (rot) ist das wiederkehrende Zeichen. Überschriften stehen in
Bricolage Grotesque, Text in Hanken Grotesk. Statt Kacheln gibt es ein Blatt wie bei einer
Bankauskunft: feine Linien, kleine Rubriktitel, grosse Zahlen.

Alle Bausteine liefern fertiges HTML für ``st.markdown(..., unsafe_allow_html=True)``. Das HTML
enthält bewusst keine Leerzeilen und keine Einrückung, damit Markdown es unverändert durchlässt.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from functools import lru_cache
from html import escape
from pathlib import Path

from munggi.models.scoring import RATING_CLASSES

SPRUCE = "#0E2A23"  # Tannengrün: Kopf, Text, Linien mit Gewicht
PAPER = "#F7F8F5"  # Seitenhintergrund
MUTED = "#6B7C75"  # Nebentext
MIST = "#A9BDB4"  # Nebentext auf dunklem Grund
LINE = "#E2E8E4"  # feine Linien
AXIS = "#C9D3CD"  # Achsen
SIGNAL = "#F0622D"  # Akzent auf dunklem Grund
WARN = "#D9552F"  # Akzent auf hellem Grund
GREEN = "#1F6B52"  # entlastend, Verweise

RATING_ORDER = [c for c, _, _ in RATING_CLASSES]
COLORS = dict(
    zip(
        RATING_ORDER,
        ["#1F6B52", "#4E8F66", "#9BB069", "#E0B64A", "#E58A3A", "#D9552F", "#A8231F"],
        strict=True,
    )
)
RISK_WORDS = {
    "sehr tief": "sehr tiefes Risiko",
    "tief": "tiefes Risiko",
    "eher tief": "eher tiefes Risiko",
    "mittel": "mittleres Risiko",
    "erhöht": "erhöhtes Risiko",
    "hoch": "hohes Risiko",
    "sehr hoch": "sehr hohes Risiko",
}
HEAD = "'Bricolage Grotesque', 'Hanken Grotesk', 'Helvetica Neue', Arial, sans-serif"
FONT = "'Hanken Grotesk', 'Helvetica Neue', Arial, sans-serif"
HERO_IMAGE = Path(__file__).parent / "assets" / "hero.jpg"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,700&family=Hanken+Grotesk:wght@400;500;600;700&display=swap');

html, body, .stApp, .stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea,
.stApp button, .stMarkdown, [data-testid="stMetricLabel"] {{ font-family: {FONT}; }}
.stApp {{ color: {SPRUCE}; background: {PAPER}; }}
[data-testid="stHeader"] {{ background: transparent; height: 0; }}
.stMain {{ overflow-x: hidden; scroll-behavior: smooth; }}
.stMainBlockContainer {{ padding: 0 24px !important; max-width: 1296px; }}
.mg-bleed {{ margin-left: calc(50% - 50vw); margin-right: calc(50% - 50vw); }}
.mg-in {{ max-width: 1296px; margin: 0 auto; padding: 0 24px; box-sizing: border-box; }}

/* Kopf */
.mg-hero {{ position: relative; background: {SPRUCE}; color: {PAPER}; overflow: hidden;
  margin-top: -16px; }}  /* gleicht den Abstand nach dem unsichtbaren Stilblock aus */
.mg-hero-img {{ position: absolute; inset: 0 0 0 52%; background-size: cover;
  background-position: 50% 30%; }}
.mg-hero-img::after {{ content: ""; position: absolute; inset: 0;
  background: linear-gradient(90deg, {SPRUCE} 0%, rgba(14,42,35,0) 48%); }}
.mg-hero .mg-in {{ position: relative; padding-top: 40px; padding-bottom: 132px; }}
.mg-slim .mg-in {{ padding-bottom: 96px; }}
.mg-nav {{ display: flex; align-items: center; justify-content: space-between; gap: 24px; }}
.mg-logo {{ display: flex; align-items: center; gap: 12px; font-family: {HEAD};
  font-weight: 700; font-size: 26px; letter-spacing: -.5px; color: {PAPER}; }}
.mg-logo small {{ font-family: {FONT}; font-weight: 400; font-size: 15px; letter-spacing: 0;
  color: {MIST}; margin-left: 8px; }}
.mg-nav nav {{ display: flex; gap: 28px; flex-wrap: wrap; }}
.stApp .mg-nav nav a {{ color: {PAPER}; font-size: 15px; font-weight: 500;
  text-decoration: none; }}
.stApp .mg-nav nav a:hover {{ text-decoration: underline; text-underline-offset: 5px; }}
.stApp .mg-hero h1 {{ font-family: {HEAD}; font-weight: 700; color: {PAPER};
  font-size: clamp(38px, 5.2vw, 64px); line-height: 1.04; letter-spacing: -.03em;
  margin: 68px 0 0; padding: 0; max-width: 660px; text-wrap: balance; }}
.stApp .mg-hero p.mg-lead {{ font-size: 18px; line-height: 1.55; color: {MIST};
  max-width: 580px; margin: 28px 0 0; }}
.mg-stats {{ display: flex; gap: 24px; margin-top: 44px; padding-top: 20px; max-width: 620px;
  border-top: 1px solid #2C4D43; }}
.mg-stats div {{ flex: 1 1 0; }}
.mg-stats b {{ display: block; font-family: {HEAD}; font-weight: 700; font-size: 40px;
  letter-spacing: -1px; line-height: 1.2; }}
.mg-stats b.sig {{ color: {SIGNAL}; }}
.mg-stats span {{ display: block; font-size: 14px; line-height: 1.4; color: {MIST};
  max-width: 190px; }}

/* Skala */
.mg-scalecard {{ position: relative; z-index: 2; margin-top: -64px; background: #fff;
  border-radius: 10px; padding: 22px 32px 26px;
  box-shadow: 0 18px 48px rgba(14,42,35,.16); }}
.mg-scalehead {{ display: flex; justify-content: space-between; gap: 16px; font-size: 15px;
  font-weight: 600; margin-bottom: 14px; }}
.mg-scalehead span {{ font-weight: 400; font-size: 14px; color: {MUTED}; }}
.mg-scale {{ display: flex; gap: 4px; }}
.mg-seg {{ min-width: 20px; }}
.mg-seg i {{ display: block; height: 40px; }}
.mg-seg:first-child i {{ border-radius: 5px 0 0 5px; }}
.mg-seg:last-child i {{ border-radius: 0 5px 5px 0; }}
.mg-seg span {{ display: block; margin-top: 10px; font-size: 14px; white-space: nowrap; }}
.mg-seg em {{ font-style: normal; }}
.mg-seg.tiny span {{ direction: rtl; margin-top: 30px; }}
.mg-seg.tiny span bdi {{ direction: ltr; }}

/* Abschnitte */
.mg-section {{ display: flex; align-items: baseline; justify-content: space-between;
  gap: 12px 32px; flex-wrap: wrap; margin: 72px 0 12px; scroll-margin-top: 24px; }}
.stApp .mg-section h2 {{ font-family: {HEAD}; font-weight: 700; font-size: 34px;
  letter-spacing: -.8px; color: {SPRUCE}; margin: 0; padding: 0; }}
.stApp .mg-section p {{ font-size: 14px; color: {MUTED}; margin: 0; max-width: 620px; }}
.mg-cap {{ font-size: 12px; font-weight: 600; letter-spacing: .12em; text-transform: uppercase;
  color: {MUTED}; }}

/* Suche: eine Zeile mit Linie statt Feld mit Knopf */
.st-key-mg_search {{ border-bottom: 2px solid {SPRUCE}; padding-bottom: 2px; margin-top: 8px; }}
.st-key-mg_search [data-baseweb="input"], .st-key-mg_search [data-baseweb="base-input"],
.st-key-mg_search [data-testid="stTextInputRootElement"] {{ background: transparent !important;
  border: 0 !important; box-shadow: none !important; }}
.st-key-mg_search input {{ font-family: {HEAD}; font-weight: 600; font-size: 28px;
  letter-spacing: -.5px; color: {SPRUCE}; padding: 6px 0; height: auto; }}
.st-key-mg_search input::placeholder {{ color: {AXIS}; opacity: 1; }}
.st-key-mg_search [data-testid="InputInstructions"] {{ display: none; }}
.st-key-mg_search button, .st-key-mg_link button, .st-key-mg_link a {{ background: transparent;
  border: 0; color: {SPRUCE}; font-weight: 600; font-size: 16px; padding: 6px 0;
  float: right; }}
.st-key-mg_search button:hover, .st-key-mg_link button:hover {{ background: transparent;
  color: {GREEN}; text-decoration: underline; text-underline-offset: 5px; }}
.st-key-mg_link button {{ float: none; color: {GREEN}; font-size: 14px; }}

/* Blatt */
.mg-sheet, [class*="st-key-sheet_"] {{ background: #fff; border: 1px solid {LINE};
  padding: 36px 40px; }}
.mg-sheet {{ margin-top: 24px; }}
.mg-sheethead {{ display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap; }}
.mg-sheethead span:last-child {{ font-size: 13px; color: {MUTED}; }}
.stApp .mg-sheet h3 {{ font-family: {HEAD}; font-weight: 700; font-size: 36px;
  letter-spacing: -1px; line-height: 1.15; color: {SPRUCE}; margin: 6px 0 0; padding: 0; }}
.mg-meta {{ font-size: 15px; color: {MUTED}; margin: 8px 0 28px; }}
.mg-body {{ display: grid; grid-template-columns: 392px 1fr; border-top: 1px solid {LINE};
  border-bottom: 1px solid {LINE}; }}
.mg-left {{ padding: 26px 32px 30px 0; border-right: 1px solid {LINE}; }}
.mg-right {{ padding: 26px 0 30px 32px; min-width: 0; }}
.mg-class {{ display: flex; align-items: center; gap: 22px; }}
.mg-letter {{ font-family: {HEAD}; font-weight: 700; font-size: 210px; line-height: .86;
  letter-spacing: -6px; margin-left: -6px; }}
.mg-class b {{ display: block; font-family: {HEAD}; font-weight: 700; font-size: 24px;
  letter-spacing: -.4px; line-height: 1.2; }}
.mg-class span {{ display: block; font-size: 14px; line-height: 1.45; color: {MUTED};
  margin-top: 6px; max-width: 200px; }}
.mg-ladder {{ display: flex; gap: 4px; margin-top: 30px; align-items: flex-end; }}
.mg-ladder div {{ width: 44px; text-align: center; font-size: 12px; color: {MUTED}; }}
.mg-ladder i {{ display: block; height: 6px; opacity: .4; margin-bottom: 8px; }}
.mg-ladder .on {{ color: {SPRUCE}; font-weight: 700; }}
.mg-ladder .on i {{ height: 14px; opacity: 1; margin-bottom: 4px; }}
.mg-noassets {{ border-top: 1px solid {LINE}; margin-top: 26px; padding-top: 20px; }}
.mg-noassets div {{ display: flex; gap: 18px; align-items: center; margin-top: 4px; }}
.mg-noassets b {{ font-family: {HEAD}; font-weight: 700; font-size: 34px; letter-spacing: -.8px;
  white-space: nowrap; }}
.mg-noassets span {{ font-size: 14px; line-height: 1.45; color: {MUTED}; }}
.mg-horizons {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 24px 40px;
  margin-top: 10px; padding-bottom: 26px; }}
.mg-horizons label {{ display: block; font-size: 14px; color: {MUTED}; }}
.mg-horizons b {{ display: block; font-family: {HEAD}; font-weight: 700; font-size: 46px;
  letter-spacing: -1.4px; line-height: 1.25; white-space: nowrap; }}
.mg-track {{ position: relative; height: 4px; background: {LINE}; margin: 6px 0 10px;
  max-width: 208px; }}
.mg-track i {{ position: absolute; inset: 0 auto 0 0; }}
.mg-track u {{ position: absolute; top: -4px; bottom: -4px; width: 2px; background: {MUTED}; }}
.mg-horizons small {{ font-size: 13px; color: {MUTED}; }}
.mg-reasons {{ border-top: 1px solid {LINE}; padding-top: 20px; }}
.mg-reason {{ display: grid; grid-template-columns: 150px 1fr auto; gap: 4px 20px;
  align-items: baseline; padding: 14px 0; border-bottom: 1px solid {LINE}; }}
.mg-reason:last-child {{ border-bottom: 0; padding-bottom: 0; }}
.mg-reason span {{ font-size: 13px; color: {MUTED}; }}
.mg-reason p {{ font-size: 16px; font-weight: 500; margin: 0; color: {SPRUCE}; }}
.mg-reason em {{ font-style: normal; font-size: 13px; font-weight: 600; color: {WARN}; }}
.mg-reason em.down {{ color: {GREEN}; }}
.mg-events {{ padding-top: 22px; }}
.mg-strip {{ position: relative; height: 112px; margin: 6px 8px 0; }}
.mg-strip::before {{ content: ""; position: absolute; left: -8px; right: -8px; top: 56px;
  border-top: 1px solid {AXIS}; }}
.mg-ev {{ position: absolute; top: 51px; width: 10px; height: 10px; margin-left: -5px;
  border-radius: 50%; background: {SPRUCE}; }}
.mg-ev.warn {{ background: {WARN}; }}
.mg-ev span {{ position: absolute; left: 50%; transform: translateX(-50%); bottom: 16px;
  text-align: center; white-space: nowrap; font-size: 13px; font-weight: 600;
  color: {SPRUCE}; line-height: 1.25; }}
.mg-ev.below span {{ bottom: auto; top: 16px; }}
.mg-ev.first span {{ left: -5px; transform: none; text-align: left; }}
.mg-ev.last span {{ left: auto; right: -5px; transform: none; text-align: right; }}
.mg-ev span small {{ display: block; font-size: 12px; font-weight: 400; color: {MUTED}; }}
.mg-ends {{ display: flex; justify-content: space-between; font-size: 12px; color: {MUTED}; }}
.mg-evlist {{ display: none; margin: 8px 0 0; padding: 0; list-style: none; }}
.mg-evlist li {{ display: flex; gap: 14px; padding: 8px 0; border-bottom: 1px solid {LINE};
  font-size: 14px; }}
.mg-evlist li small {{ color: {MUTED}; font-size: 13px; min-width: 70px; }}
.mg-empty {{ font-size: 14px; color: {MUTED}; margin: 8px 0 0; }}

[class*="st-key-sheet_"] [data-baseweb="textarea"],
[class*="st-key-sheet_"] [data-baseweb="base-input"],
[class*="st-key-sheet_"] [data-testid="stFileUploaderDropzone"] {{ background: {PAPER}; }}
[class*="st-key-sheet_"] [data-baseweb="textarea"],
[class*="st-key-sheet_"] [data-testid="stFileUploaderDropzone"] {{ border: 1px solid {LINE}; }}

/* Kennzahlen, Tabellen, Reiter */
[data-testid="stMetric"] {{ border-top: 1px solid {SPRUCE}; padding-top: 14px; }}
[data-testid="stMetricLabel"] p {{ color: {MUTED}; font-size: 14px; }}
[data-testid="stMetricValue"] {{ font-family: {HEAD}; font-weight: 700; font-size: 40px;
  letter-spacing: -1px; color: {SPRUCE}; }}
[data-testid="stMetricDelta"] {{ font-size: 13px; color: {MUTED}; }}
[data-testid="stMetricDelta"] svg {{ display: none; }}
.stTabs [data-baseweb="tab-list"] {{ gap: 32px !important; border-bottom: 1px solid {LINE}; }}
.stTabs [data-baseweb="tab"] {{ padding: 12px 0; }}
.stTabs [data-baseweb="tab"] p {{ font-size: 16px; font-weight: 500; color: {MUTED}; }}
.stTabs [aria-selected="true"] p {{ color: {SPRUCE}; font-weight: 600; }}
.stTabs [data-baseweb="tab-highlight"] {{ background: {SPRUCE}; }}
.stTabs [data-baseweb="tab-panel"] {{ padding-top: 28px; }}
.stApp a {{ color: {GREEN}; }}
.stApp :focus-visible {{ outline: 2px solid {GREEN}; outline-offset: 2px; }}

/* Fuss */
.mg-foot {{ background: {SPRUCE}; color: {MIST}; margin-top: 96px; }}
.mg-foot .mg-in {{ display: flex; justify-content: space-between; gap: 24px 64px;
  flex-wrap: wrap; padding-top: 44px; padding-bottom: 52px; }}
.stApp .mg-foot p {{ font-size: 14px; line-height: 1.6; max-width: 620px; margin: 14px 0 0;
  color: {MIST}; }}
.stApp .mg-foot a {{ color: {PAPER}; font-size: 14px; font-weight: 500; text-decoration: none;
  display: block; margin-bottom: 10px; }}

@media (max-width: 900px) {{
  .mg-hero-img {{ inset: 0; opacity: .32; }}
  .mg-hero-img::after {{ background: linear-gradient(180deg, rgba(14,42,35,.2), {SPRUCE}); }}
  .mg-nav nav {{ display: none; }}
  .mg-body {{ grid-template-columns: 1fr; }}
  .mg-left {{ border-right: 0; border-bottom: 1px solid {LINE}; padding-right: 0; }}
  .mg-right {{ padding-left: 0; }}
  .mg-strip, .mg-ends {{ display: none; }}
  .mg-evlist {{ display: block; }}
}}
@media (max-width: 640px) {{
  .stMainBlockContainer, .mg-in {{ padding-left: 16px; padding-right: 16px; }}
  .mg-stats {{ flex-direction: column; gap: 14px; }}
  .mg-stats span {{ max-width: none; }}
  .mg-scalecard {{ padding: 18px 16px 20px; }}
  .mg-scalehead span, .mg-seg span em {{ display: none; }}
  .mg-sheet, [class*="st-key-sheet_"] {{ padding: 24px 18px; }}
  .stApp .mg-sheet h3 {{ font-size: 28px; }}
  .mg-letter {{ font-size: 150px; }}
  .mg-horizons {{ grid-template-columns: 1fr; }}
  .mg-reason {{ grid-template-columns: 1fr auto; }}
  .mg-reason span {{ grid-column: 1 / -1; }}
  .st-key-mg_search input {{ font-size: 22px; }}
}}
@media (prefers-reduced-motion: reduce) {{ .stMain {{ scroll-behavior: auto; }} }}
</style>
"""

# Zeichen: ein Grat mit dem Munggi als Wachposten (Punkt) auf dem Vorgipfel
MARK = (
    '<svg width="40" height="30" viewBox="0 0 40 30" aria-hidden="true">'
    f'<path d="M0 30 L12 11 L18 18 L27 4 L40 30 Z" fill="{PAPER}"/>'
    f'<circle cx="12" cy="4" r="4" fill="{SIGNAL}"/></svg>'
)


@lru_cache(maxsize=1)
def hero_image_css() -> str:
    """Das Bild im Kopf, direkt eingebettet, damit die App ohne weitere Dateien läuft."""
    if not HERO_IMAGE.exists():
        return ""
    data = base64.b64encode(HERO_IMAGE.read_bytes()).decode()
    return f"<style>.mg-hero-img{{background-image:url(data:image/jpeg;base64,{data})}}</style>"


def _nav(links: list[tuple[str, str]], tagline: str = "") -> str:
    tag = f"<small>{escape(tagline)}</small>" if tagline else ""
    items = "".join(f'<a href="{href}" target="_self">{escape(t)}</a>' for t, href in links)
    return (
        f'<div class="mg-nav"><div class="mg-logo">{MARK}<span>Munggi{tag}</span></div>'
        f"<nav>{items}</nav></div>"
    )


def hero(
    title: str, text: str, stats: list[tuple[str, str, bool]], links: list[tuple[str, str]]
) -> str:
    """Kopf mit Bild: Titel, Einleitung und bis zu drei Kennzahlen ``(Wert, Erklärung, Akzent)``."""
    figures = "".join(
        f'<div><b class="{"sig" if accent else ""}">{escape(v)}</b><span>{escape(t)}</span></div>'
        for v, t, accent in stats
    )
    return (
        f'<div class="mg-bleed mg-hero"><div class="mg-hero-img"></div><div class="mg-in">'
        f'{_nav(links)}<h1>{escape(title)}</h1><p class="mg-lead">{escape(text)}</p>'
        f'<div class="mg-stats">{figures}</div></div></div>'
    )


def slim_header(tagline: str) -> str:
    """Schmaler Kopf ohne Bild für die interne Fassung."""
    return (
        f'<div class="mg-bleed mg-hero mg-slim"><div class="mg-in">{_nav([], tagline)}</div></div>'
    )


def scale_card(shares: dict[str, float], title: str, note: str) -> str:
    """Die Ratingskala als Band: Die Breite jedes Felds ist der Anteil der Firmen in der Klasse."""
    segs = []
    last = RATING_CLASSES[-1][0]
    for code, _, label in RATING_CLASSES:
        share = float(shares.get(code, 0.0))
        pct = f"{100 * share:.0f} %" if share >= 0.01 else f"{100 * share:.1f} %"
        word = f" <em>{label} ·</em>" if share >= 0.14 else ""
        tiny = share < 0.035
        colour = f' style="color:{COLORS[code]}"' if tiny else ""
        # Schmale Felder: Nur das letzte bekommt eine (abgesetzte) Beschriftung, sonst Tooltip.
        text = (
            f"<span{colour}><bdi><b>{code}</b>{word} {pct}</bdi></span>"
            if not tiny or code == last
            else ""
        )
        segs.append(
            f'<div class="mg-seg{" tiny" if tiny else ""}" style="flex:{max(share, 0.001):.4f} 1 0"'
            f' title="Klasse {code} ({label}): {pct} der Firmen">'
            f'<i style="background:{COLORS[code]}"></i>{text}</div>'
        )
    return (
        f'<div class="mg-scalecard"><div class="mg-scalehead">{escape(title)}'
        f'<span>{escape(note)}</span></div><div class="mg-scale" role="img" '
        f'aria-label="Verteilung der Firmen auf die Ratingklassen A bis G">{"".join(segs)}</div>'
        f"</div>"
    )


def section(anchor: str, title: str, note: str = "") -> str:
    return (
        f'<div class="mg-section" id="{anchor}"><h2>{escape(title)}</h2><p>{escape(note)}</p></div>'
    )


def cap(text: str) -> str:
    return f'<div class="mg-cap">{escape(text)}</div>'


_CATEGORIES = [
    ("Betreibungen", ("konkursandrohung", "zahlungsbefehl", "betreibung", "pfändung")),
    ("Umfeld", ("verbundene firma", "waren schon bei", "derselben adresse")),
    ("Adresse", ("adresse", "domizil", "c/o")),
    ("Revision", ("revision",)),
    ("Personen", ("person", "leitung", "verwaltungsrat", "geschäftsführ", "zeichnungs")),
    ("Kapital", ("kapital", "liberier", "einbezahlt", "sacheinlage")),
    ("Sitz", ("sitz",)),
    ("Zweck", ("zweck", "branche")),
    ("Alter", ("seit", "jahr", "gegründet")),
]


def category(reason: str) -> str:
    """Rubrik einer Begründung, damit die Liste als Tabelle lesbar wird."""
    low = reason.lower()
    return next((name for name, keys in _CATEGORIES if any(k in low for k in keys)), "Register")


@dataclass
class Event:
    """Eine Meldung auf dem Zeitstrahl: Lage von 0 (vor 24 Monaten) bis 1 (heute)."""

    pos: float
    date: str
    text: str
    warn: bool = False


def _strip(events: list[Event], start: str) -> str:
    if not events:
        return '<p class="mg-empty">Keine Meldung in den letzten 24 Monaten.</p>'
    dots, last_at = [], {True: -1.0, False: -1.0}
    for i, e in enumerate(events):
        below = i % 2 == 1
        label = e.pos - last_at[below] >= 0.17  # sonst überlappen sich die Beschriftungen
        if label:
            last_at[below] = e.pos
        edge = " first" if e.pos < 0.08 else " last" if e.pos > 0.92 else ""
        cls = f"mg-ev{' warn' if e.warn else ''}{' below' if below else ''}{edge}"
        text = f"<span><small>{e.date}</small>{escape(e.text)}</span>" if label else ""
        dots.append(
            f'<div class="{cls}" style="left:{100 * e.pos:.1f}%" '
            f'title="{e.date}: {escape(e.text)}">{text}</div>'
        )
    items = "".join(f"<li><small>{e.date}</small>{escape(e.text)}</li>" for e in reversed(events))
    return (
        f'<div class="mg-strip">{"".join(dots)}</div>'
        f'<div class="mg-ends"><span>{start}</span><span>heute</span></div>'
        f'<ul class="mg-evlist">{items}</ul>'
    )


def dossier(
    *,
    name: str,
    meta: list[str],
    as_of: str,
    code: str,
    label: str,
    percentile: int,
    horizons: list[tuple[str, float, float]],
    reasons: list[str],
    protective: list[str],
    events: list[Event],
    window_start: str,
    noassets: float | None = None,
    notice: str = "",
) -> str:
    """Das Auskunftsblatt einer Firma: Klasse, Wahrscheinlichkeiten, Gründe und Meldungen."""
    colour = COLORS[code]
    ladder = "".join(
        f'<div class="{"on" if c == code else ""}"><i style="background:{COLORS[c]}"></i>{c}</div>'
        for c in RATING_ORDER
    )
    full = max(0.16, *(p for _, p, _ in horizons))  # Balken: voll bei der Grenze zu Klasse G
    cols = []
    for i, (text, p, avg) in enumerate(horizons):
        main = i == len(horizons) - 1
        tone = colour if main else SPRUCE
        cols.append(
            f'<div><label>{text}</label><b style="color:{tone}">{100 * p:.1f} %</b>'
            f'<div class="mg-track"><i style="width:{100 * min(1, p / full):.1f}%;'
            f'background:{tone}"></i><u style="left:{100 * min(1, avg / full):.1f}%"></u></div>'
            f"<small>Durchschnitt aller Firmen {100 * avg:.1f} %</small></div>"
        )
    rows = [
        f'<div class="mg-reason"><span>{category(r)}</span><p>{escape(r)}</p><em>erhöht</em></div>'
        for r in reasons
    ] + [
        f'<div class="mg-reason"><span>{category(r)}</span><p>{escape(r)}</p>'
        f'<em class="down">senkt</em></div>'
        for r in protective
    ]
    loss = (
        f'<div class="mg-noassets">{cap("Falls es zum Konkurs kommt")}<div>'
        f"<b>{100 * noassets:.0f} %</b><span>enden ohne Aktiven. Ungesicherte Forderungen "
        f"gehen dann ganz verloren.</span></div></div>"
        if noassets is not None
        else ""
    )
    warn = f'<p class="mg-empty" style="color:{WARN}">{escape(notice)}</p>' if notice else ""
    return (
        f'<div class="mg-sheet"><div class="mg-sheethead">{cap("Risikoauskunft")}'
        f"<span>Stand {as_of}, Quelle: Schweizerisches Handelsamtsblatt</span></div>"
        f'<h3>{escape(name)}</h3><div class="mg-meta">{escape(" · ".join(meta))}</div>'
        f'<div class="mg-body"><div class="mg-left">{cap("Ratingklasse")}'
        f'<div class="mg-class"><div class="mg-letter" style="color:{colour}">{code}</div>'
        f"<div><b>{RISK_WORDS.get(label, label)}</b><span>riskanter als {percentile} % der "
        f'bewerteten Firmen</span></div></div><div class="mg-ladder">{ladder}</div>{warn}{loss}'
        f'</div><div class="mg-right">{cap("Konkurswahrscheinlichkeit")}'
        f'<div class="mg-horizons">{"".join(cols)}</div>'
        f'<div class="mg-reasons">{cap("Warum diese Einstufung?")}{"".join(rows)}</div></div>'
        f'</div><div class="mg-events">{cap("Meldungen im Handelsamtsblatt, letzte 24 Monate")}'
        f"{_strip(events, window_start)}</div></div>"
    )


def footer(text: str, links: list[tuple[str, str]]) -> str:
    items = "".join(f'<a href="{href}">{escape(t)}</a>' for t, href in links)
    return (
        f'<div class="mg-bleed mg-foot"><div class="mg-in"><div><div class="mg-logo">{MARK}'
        f"<span>Munggi</span></div><p>{escape(text)}</p></div><div>{items}</div></div></div>"
    )


def install_plotly() -> None:
    """Einheitliches Aussehen aller Diagramme über eine Plotly-Vorlage."""
    import plotly.graph_objects as go
    import plotly.io as pio

    axis = dict(gridcolor="#EEF1ED", linecolor=AXIS, zeroline=False, tickfont=dict(color=MUTED))
    pio.templates["munggi"] = go.layout.Template(
        layout=dict(
            font=dict(family=FONT, color=SPRUCE, size=13),
            title=dict(font=dict(size=15, color=SPRUCE), x=0, xanchor="left", pad=dict(l=4)),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            hoverlabel=dict(font=dict(family=FONT)),
            xaxis=axis,
            yaxis=axis,
        )
    )
    pio.templates.default = "plotly_white+munggi"


TILES = {
    "SH": (4, 0),
    "BS": (1, 1), "BL": (2, 1), "AG": (3, 1), "ZH": (4, 1), "TG": (5, 1),
    "JU": (0, 2), "SO": (1, 2), "LU": (3, 2), "ZG": (4, 2), "SG": (6, 2), "AR": (7, 2),
    "NE": (0, 3), "BE": (1, 3), "OW": (3, 3), "NW": (4, 3), "SZ": (5, 3), "GL": (6, 3),
    "AI": (7, 3),
    "VD": (0, 4), "FR": (1, 4), "UR": (4, 4), "GR": (6, 4),
    "GE": (0, 5), "VS": (2, 5), "TI": (4, 5),
}  # fmt: skip


def canton_map(risk: dict[str, float], firms: dict[str, int] | None = None) -> str:
    """Kachelkarte der Kantone: je dunkler das Feld, desto höher das mittlere Risiko (in %)."""
    shown = {k: v for k, v in risk.items() if k in TILES}
    if not shown:
        return ""
    lo, hi = min(shown.values()), max(shown.values())
    size = 58
    font = "font-family:'Hanken Grotesk',sans-serif;text-anchor:middle"
    cells = []
    for code, value in shown.items():
        col, row = TILES[code]
        a = 0.08 + 0.84 * ((value - lo) / (hi - lo) if hi > lo else 0.5)
        ink, sub = ("#fff", "rgba(255,255,255,.78)") if a > 0.5 else ("#17201C", MUTED)
        n = (", " + f"{int(firms[code]):,}".replace(",", "'") + " Firmen") if firms else ""
        cells.append(
            f'<g transform="translate({col * size},{row * size})">'
            f"<title>{code}: {value:.2f} %{n}</title>"
            f'<rect x="1.5" y="1.5" width="{size - 3}" height="{size - 3}" rx="3" '
            f'fill="rgba(14,42,35,{a:.3f})"/>'
            f'<text x="{size / 2}" y="{size / 2 - 3}" style="{font};font-size:12px;'
            f'font-weight:600;fill:{ink}">{code}</text>'
            f'<text x="{size / 2}" y="{size / 2 + 13}" style="{font};font-size:11px;'
            f'fill:{sub}">{value:.1f}</text></g>'
        )
    return (
        f'<svg viewBox="0 0 {8 * size} {6 * size}" role="img" '
        'aria-label="Mittleres Konkursrisiko je Kanton" '
        f'style="display:block;width:100%;max-width:520px;height:auto;margin:4px 0 18px">'
        f"{''.join(cells)}</svg>"
    )
