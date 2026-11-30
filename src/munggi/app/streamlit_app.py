"""Munggi – Oberfläche: Firma prüfen, Watchlist, Überblick.

Start:  streamlit run src/munggi/app/streamlit_app.py
Daten:  FR_DATA_DIR zeigt auf den Datenordner mit processed/scores.parquet.
        Ohne Daten (oder mit MUNGGI_DEMO=1) zeigt die App einen erfundenen Beispielbestand.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from munggi.app import barometer as baro
from munggi.app import theme
from munggi.app.data import (
    RATING_ORDER,
    Bestand,
    demo_data,
    firm_history,
    listed,
    load,
    parse_entries,
    search,
    timeline,
    watchlist,
)
from munggi.models.reasons import LEGAL_FORMS, SECTORS
from munggi.models.scoring import RATING_CLASSES

st.set_page_config(page_title="Munggi – Konkurs-Frühwarnung", page_icon="⛰️", layout="wide")

COLORS = theme.COLORS  # Farbe je Klasse: von Alpweide-Grün (A) bis Alpenglühen-Rot (G)
BOUNDS = [0.0] + [u for _, u, _ in RATING_CLASSES[:-1]]  # untere Grenze je Klasse

st.markdown(theme.CSS, unsafe_allow_html=True)
theme.install_plotly()


@st.cache_data(show_spinner="Bewertungen laden …")
def _load(data_dir: str, demo: bool) -> Bestand:
    path = Path(data_dir)
    if demo or not (path / "processed" / "scores.parquet").exists():
        return demo_data()
    return load(path)


def _pct(v: float, d: int = 1) -> str:
    return f"{v * 100:.{d}f} %"


def _history_chart(h: pd.DataFrame) -> go.Figure:
    """Verlauf auf logarithmischer Achse: Jede Klasse (doppeltes Risiko) ist gleich hoch."""
    fig = go.Figure()
    lo, hi = 0.0025, max(0.32, float(h["p_12m"].max()) * 1.3)
    for (code, upper, _), lower in zip(RATING_CLASSES, BOUNDS, strict=True):
        y0, y1 = max(lower, lo), min(upper, hi)
        fig.add_hrect(
            y0=y0 * 100,
            y1=y1 * 100,
            fillcolor=COLORS[code],
            opacity=0.10,
            line_width=0,
        )
        if y1 > y0:  # Beschriftung in der Bandmitte (Log-Achse: Annotationen in log10)
            fig.add_annotation(
                x=1.0,
                xref="paper",
                xanchor="left",
                y=np.log10(np.sqrt(y0 * y1) * 100),
                text=f" {code}",
                showarrow=False,
                font=dict(color=COLORS[code], size=12),
            )
    fig.add_trace(
        go.Scatter(
            x=h["snapshot"],
            y=(h["p_12m"].clip(lower=lo)) * 100,
            mode="lines+markers",
            line=dict(color=theme.SPRUCE, width=2.5),
            customdata=h["rating"],
            hovertemplate="%{x|%d.%m.%Y}: %{y:.1f} % (Klasse %{customdata})<extra></extra>",
        )
    )
    fig.update_layout(
        height=280,
        margin=dict(l=10, r=30, t=10, b=10),
        showlegend=False,
        yaxis=dict(
            type="log",
            range=[np.log10(lo * 100), np.log10(hi * 100)],
            tickvals=[0.5, 1, 2, 4, 8, 16, 32],
            ticksuffix=" %",
            title="Konkursrisiko 12 Mt.",
        ),
    )
    return fig


def _events(t: pd.DataFrame, as_of: str) -> tuple[list[theme.Event], str]:
    """Meldungen der letzten 24 Monate für den Zeitstrahl (älteste zuerst)."""
    end = pd.Timestamp(as_of)
    start = end - pd.DateOffset(months=24)
    out = []
    if len(t):
        recent = t[(t["Datum"] >= start) & (t["Datum"] <= end)].sort_values("Datum")
        for row in recent.itertuples():
            kind, detail = str(row.Meldung), str(getattr(row, "Änderung", "") or "")
            text = f"{kind}: {detail}" if detail and detail != "nan" else kind
            out.append(
                theme.Event(
                    pos=float((row.Datum - start) / (end - start)),
                    date=f"{row.Datum:%m.%Y}",
                    text=text,
                    warn=kind not in ("Mutation", "Neueintragung"),
                )
            )
    return out, f"{start:%m.%Y}"


def firm_view(b: Bestand, default: str = "") -> None:
    with st.container(key="mg_search"):
        c1, c2 = st.columns([8, 1], vertical_alignment="bottom")
        q = c1.text_input(
            "Firma oder UID",
            value=default,
            placeholder="Firma oder UID, z. B. CHE-000.456.789",
            label_visibility="collapsed",
        )
        c2.button("Prüfen", use_container_width=True)
    hits = search(b.scores, q) if q else b.scores.head(0)
    if q and hits.empty:
        st.info(
            "Keine Firma gefunden. Bewertet werden Firmen mit mindestens einer "
            "Handelsregister-Meldung seit 2019. Einzelunternehmen werden aus Gründen des "
            "Datenschutzes nicht einzeln ausgewiesen."
        )
        return
    if hits.empty:
        return
    labels = [f"{r.company_name} · {r.seat} · {r.uid}" for r in hits.itertuples()]
    pick = (
        st.selectbox(f"{len(hits)} Treffer", range(len(hits)), format_func=lambda i: labels[i])
        if len(hits) > 1
        else 0
    )
    r = hits.iloc[pick]
    t = timeline(b, r["uid"])
    events, window_start = _events(t, b.as_of)
    meta = [
        str(r["uid"]),
        f"{r['seat']} {r['canton']}",
        LEGAL_FORMS.get(str(r["legal_form"]).zfill(4), str(r["legal_form"])),
    ]
    if "sector" in r and pd.notna(r["sector"]):
        meta.append(SECTORS.get(str(r["sector"]), str(r["sector"])))
    horizons = [
        (f"in {m} Monaten", float(r[c]), float(b.scores[c].mean()))
        for m, c in ((3, "p_3m"), (6, "p_6m"), (12, "p_12m"))
        if c in r and pd.notna(r[c])
    ]
    st.markdown(
        theme.dossier(
            name=str(r["company_name"]),
            meta=meta,
            as_of=f"{pd.Timestamp(b.as_of):%d.%m.%Y}",
            code=r["rating"],
            label=str(r["rating_label"]),
            percentile=min(99, int(r["risk_percentile"] * 100)),
            horizons=horizons,
            reasons=[x for x in str(r["reasons"]).split(" · ") if x],
            protective=[str(r["protective"])] if r.get("protective") else [],
            events=events,
            window_start=window_start,
            noassets=float(r["p_noassets"])
            if "p_noassets" in r and pd.notna(r["p_noassets"])
            else None,
            notice="Die Firma ist bereits aufgelöst oder in Liquidation."
            if r.get("status") == "in Auflösung"
            else "",
        ),
        unsafe_allow_html=True,
    )
    h = firm_history(b.history, r["uid"])
    if len(h) > 1:
        with st.container(key="sheet_history"):
            st.markdown(theme.cap("Verlauf der Einstufung"), unsafe_allow_html=True)
            st.plotly_chart(_history_chart(h), use_container_width=True, theme=None)
    with st.container(key="mg_link"):
        if len(t) and not b.demo:
            with st.expander("Alle Meldungen mit Link zum Amtsblatt"):
                st.dataframe(
                    t,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "Datum": st.column_config.DateColumn(format="DD.MM.YYYY"),
                        "Original": st.column_config.LinkColumn(display_text="im SHAB öffnen"),
                    },
                )
        try:
            from munggi.app.pdf import firm_pdf

            st.download_button(
                "Bericht als PDF herunterladen",
                firm_pdf(r, t, b.as_of),
                file_name=f"munggi_{r['uid']}.pdf",
                mime="application/pdf",
            )
        except ImportError:  # reportlab ist optional
            pass


def watch_view(b: Bestand) -> None:
    st.markdown(
        "Kunden oder Lieferanten eintragen (eine UID oder ein Firmenname pro Zeile) "
        "oder eine CSV-Datei mit einer Spalte `uid` hochladen. Mit einer offenen Forderung "
        "nach einem Strichpunkt (`CHE-000.456.789; 25000`, in der CSV Spalte `forderung`) "
        "rechnet Munggi den erwarteten Verlust."
    )
    demo_rows = [0, 8, len(b.scores) // 4, len(b.scores) // 2]
    demo_amounts = [18_000, 42_500, 7_200, 120_000]
    example = (
        "\n".join(
            f"{b.scores['uid'].iloc[i]}; {a}" for i, a in zip(demo_rows, demo_amounts, strict=True)
        )
        if b.demo
        else ""
    )
    text = st.text_area("Kunden und Forderungen", value=example, height=140)
    up = st.file_uploader("CSV hochladen", type="csv")
    lines = text.splitlines()
    if up is not None:
        df = pd.read_csv(up, sep=None, engine="python")
        col = "uid" if "uid" in df else df.columns[0]
        amount_col = next((c for c in df.columns if str(c).lower().startswith("forder")), None)
        for i, uid in enumerate(df[col].astype(str)):
            lines.append(f"{uid}; {df[amount_col].iloc[i]}" if amount_col else uid)
    entries, amounts = parse_entries(lines)
    if not entries:
        return
    other = 0.9
    if amounts:
        other = (
            st.slider(
                "Annahme: Verlust in Prozent, wenn das Konkursverfahren durchgeführt wird",
                0,
                100,
                90,
                help="Wird ein Konkurs mangels Aktiven eingestellt, rechnet Munggi mit 100 %.",
            )
            / 100
        )
    t = watchlist(b, entries, amounts, other)
    if "Erwarteter Verlust CHF" in t:
        total, loss = t["Forderung CHF"].sum(), t["Erwarteter Verlust CHF"].sum()
        risky = t.loc[t["Klasse"].isin(["E", "F", "G"]), "Forderung CHF"].sum()
        m1, m2, m3 = st.columns(3)
        m1.metric("Offene Forderungen", f"CHF {total:,.0f}".replace(",", "'"))
        m2.metric(
            "Erwarteter Verlust in 12 Monaten",
            f"CHF {loss:,.0f}".replace(",", "'"),
            f"{loss / total:.1%} der Forderungen" if total else None,
            delta_color="off",
        )
        m3.metric(
            "Forderungen in Klasse E bis G",
            f"CHF {risky:,.0f}".replace(",", "'"),
            f"{risky / total:.0%}" if total else None,
            delta_color="off",
        )
    worse = int((t.get("Veränderung", pd.Series(dtype=int)) > 0).sum())
    if worse:
        firms = "1 Firma ist" if worse == 1 else f"{worse} Firmen sind"
        st.error(f"{firms} seit dem Vorquartal in eine schlechtere Klasse gerutscht.")
    st.dataframe(
        t,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Risiko 12 Mt.": st.column_config.ProgressColumn(
                format="%.1f %%", min_value=0, max_value=50
            ),
            "Risiko 3 Mt.": st.column_config.NumberColumn(format="%.1f %%"),
            "Forderung CHF": st.column_config.NumberColumn(format="%.0f"),
            "Erwarteter Verlust CHF": st.column_config.NumberColumn(format="%.0f"),
            "Veränderung": st.column_config.NumberColumn(
                help="Klassen schlechter (+) oder besser (−)"
            ),
        },
    )
    st.download_button(
        "Als CSV herunterladen", t.to_csv(index=False).encode(), "munggi_watchlist.csv"
    )


def overview_view(b: Bestand) -> None:
    s = b.scores
    counts = s["rating"].value_counts().reindex(RATING_ORDER).fillna(0)
    fig = go.Figure(
        go.Bar(
            x=[f"{c}<br>{lab}" for c, _, lab in RATING_CLASSES],
            y=counts.values,
            marker_color=[COLORS[c] for c in RATING_ORDER],
            hovertemplate="%{y:,} Firmen<extra></extra>",
        )
    )
    fig.update_layout(
        height=300,
        margin=dict(l=10, r=10, t=30, b=10),
        title="Bewertete Firmen je Klasse",
    )
    c1, c2 = st.columns([1.3, 1])
    c1.plotly_chart(fig, use_container_width=True, theme=None)
    by = s.groupby("canton", observed=True)["p_12m"].mean().sort_values(ascending=False) * 100
    fig2 = go.Figure(
        go.Bar(
            x=by.values,
            y=by.index,
            orientation="h",
            marker_color=theme.GREEN,
            hovertemplate="%{y}: %{x:.2f} %<extra></extra>",
        )
    )
    fig2.update_layout(
        height=300,
        margin=dict(l=10, r=10, t=30, b=10),
        title="Mittleres 12-Monats-Risiko je Kanton (%)",
        yaxis_autorange="reversed",
    )
    c2.plotly_chart(fig2, use_container_width=True, theme=None)
    st.markdown("**Riskanteste aktive Firmen**")
    active = s["status"] == "aktiv" if "status" in s else pd.Series(True, index=s.index)
    top = listed(s[active]).head(25).assign(p_12m=lambda d: d["p_12m"] * 100)
    show = top[["rating", "company_name", "seat", "canton", "p_12m", "reasons"]].rename(
        columns={
            "rating": "Klasse",
            "company_name": "Firma",
            "seat": "Sitz",
            "canton": "Kanton",
            "p_12m": "Risiko 12 Mt.",
            "reasons": "Gründe",
        }
    )
    st.dataframe(
        show,
        use_container_width=True,
        hide_index=True,
        column_config={"Risiko 12 Mt.": st.column_config.NumberColumn(format="%.1f %%")},
    )


def _bars(df: pd.DataFrame, title: str, top: int = 12) -> go.Figure:
    d = df.head(top)
    fig = go.Figure(
        go.Bar(
            x=d["Mittleres Risiko 12 Mt."],
            y=d["Gruppe"],
            orientation="h",
            marker_color=theme.GREEN,
            customdata=d[["Firmen"]],
            hovertemplate="%{y}: %{x:.2f} % (%{customdata[0]:,} Firmen)<extra></extra>",
        )
    )
    fig.update_layout(
        height=max(260, 22 * len(d) + 80),
        margin=dict(l=10, r=10, t=40, b=10),
        title=title,
        yaxis_autorange="reversed",
        xaxis_ticksuffix=" %",
    )
    return fig


def barometer_view(bm: baro.Barometer) -> None:
    """Öffentliches Konkursbarometer: nur Durchschnittswerte, keine einzelne Firma."""
    m1, m2, m3 = st.columns(3)
    m1.metric("Bewertete Firmen", f"{bm.firms:,}".replace(",", "'"))
    m2.metric("Mittleres Konkursrisiko in 12 Monaten", _pct(bm.mean_risk, 2))
    high = bm.ratings.reindex(["F", "G"]).sum() / max(1, bm.firms)
    m3.metric("Firmen in Klasse F oder G", _pct(high))
    ch = bm.trend[bm.trend["canton"] == "CH"] if len(bm.trend) else bm.trend
    if len(ch) > 1:
        fig = go.Figure(
            go.Scatter(
                x=pd.to_datetime(ch["snapshot"]),
                y=100 * ch["rate"],
                mode="lines+markers",
                line=dict(color=theme.WARN, width=2.5),
                hovertemplate="%{x|%d.%m.%Y}: %{y:.2f} %<extra></extra>",
            )
        )
        fig.update_layout(
            height=280,
            margin=dict(l=10, r=10, t=40, b=10),
            title="Anteil der Firmen, die in den folgenden 12 Monaten in Konkurs gingen",
            yaxis_ticksuffix=" %",
        )
        st.plotly_chart(fig, use_container_width=True, theme=None)
    c1, c2 = st.columns(2)
    cantons = baro.labelled(bm, "canton")
    c1.markdown(
        theme.cap("Risiko je Kanton in Prozent. Je dunkler das Feld, desto höher das Risiko.")
        + theme.canton_map(
            dict(zip(cantons["Gruppe"], cantons["Mittleres Risiko 12 Mt."], strict=True)),
            dict(zip(cantons["Gruppe"], cantons["Firmen"], strict=True)),
        ),
        unsafe_allow_html=True,
    )
    c2.plotly_chart(
        _bars(cantons, "Die zwölf Kantone mit dem höchsten Risiko"),
        use_container_width=True,
        theme=None,
    )
    groups = [
        (dim, title)
        for dim, title in (("sector", "Risiko je Branche"), ("legal_form", "Risiko je Rechtsform"))
        if len(getattr(bm, dim))
    ]
    for col, (dim, title) in zip(st.columns(2), groups, strict=False):
        col.plotly_chart(_bars(baro.labelled(bm, dim), title), use_container_width=True, theme=None)
    st.caption(
        "Mittlere geschätzte Konkurswahrscheinlichkeit der Firmen einer Gruppe. Gruppen mit "
        "weniger als 200 Firmen werden nicht gezeigt. Das Barometer enthält keine einzelne Firma."
    )


def quality_view(m: dict) -> None:
    """«Wie gut ist es?»: die wichtigsten Kennzahlen des zeitlich getrennten Tests."""
    t = m["test_lightgbm"]
    n = f"{t['n']:,}".replace(",", "'")
    st.markdown(
        f"Geprüft wie in der Praxis: trainiert mit Daten bis {m['config']['train_end']}, "
        f"getestet an {n} späteren Firmen-Zeitpunkten ab {m['config']['test_start']}, "
        f"die das Modell nie gesehen hat."
    )
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Konkurse im riskantesten Zehntel", f"{t['recall_top10']:.0%}", "Zufall: 10 %", "off")
    c2.metric(
        "Trefferquote im riskantesten 1 %",
        f"{t['precision_top1']:.0%}",
        f"{t['lift_top1']:.0f}-mal die Basisrate",
        "off",
    )
    v = (m.get("validation") or {}).get("discrimination") or {}
    c3.metric(
        "Gini", f"{v.get('gini', 2 * t['roc_auc'] - 1):.2f}", f"ROC-AUC {t['roc_auc']:.3f}", "off"
    )
    c4.metric("Konkursrate im Test", f"{t['base_rate']:.1%}")
    rt = pd.DataFrame(m.get("rating_test", []))
    if len(rt):
        fig = go.Figure(
            [
                go.Bar(
                    x=rt["rating"],
                    y=100 * rt["observed"],
                    name="tatsächlich",
                    marker_color=[COLORS[c] for c in rt["rating"]],
                    hovertemplate="Klasse %{x}: %{y:.1f} %<extra>tatsächlich</extra>",
                ),
                go.Scatter(
                    x=rt["rating"],
                    y=100 * rt["predicted"],
                    name="vorhergesagt",
                    mode="markers",
                    marker=dict(color=theme.SPRUCE, size=11, symbol="line-ew-open", line_width=3),
                    hovertemplate="Klasse %{x}: %{y:.1f} %<extra>vorhergesagt</extra>",
                ),
            ]
        )
        fig.update_layout(
            height=320,
            margin=dict(l=10, r=10, t=40, b=10),
            title="Konkursrate je Ratingklasse: Vorhersage und Wirklichkeit",
            yaxis_ticksuffix=" %",
            legend=dict(orientation="h", y=1.0, x=0.0),
        )
        st.plotly_chart(fig, use_container_width=True, theme=None)
    lead = (m.get("validation") or {}).get("lead_time") or []
    if lead:
        far = lead[-1]
        st.markdown(
            f"**Vorwarnzeit:** Von den Firmen, deren Konkurs noch {far['until_bankruptcy']} "
            f"entfernt war, standen {far['share_warn_class']:.0%} bereits in Klasse E bis G."
        )
    eco = (m.get("economics") or {}).get("rows") or []
    row = next((r for r in eco if r["top_share_pct"] == 5), None)
    if row:
        st.markdown(
            f"**Wirtschaftlich:** Prüft ein Portfolio von 10'000 Geschäftskunden die "
            f"riskantesten 5 %, erkennt es {row['caught']:.0f} statt "
            f"{row['bankruptcies_in_portfolio'] * 0.05:.0f} Konkurse."
        )


def _example(b: Bestand) -> str:
    """Eine Beispielfirma mit erhöhtem Risiko, damit die erste Ansicht sofort etwas zeigt."""
    hit = b.scores[(b.scores["rating"] == "F") & (b.scores["status"] == "aktiv")]
    return str((hit if len(hit) else b.scores).iloc[0]["company_name"]).replace(" (Beispiel)", "")


def _swiss(n: int) -> str:
    return f"{n:,}".replace(",", "'")


def public_main() -> None:
    """Öffentliche Fassung (``MUNGGI_PUBLIC=1``): zuerst das Produkt an erfundenen Firmen, dann
    das Barometer mit echten Durchschnittswerten und die Güte des Modells. Keine echte Firma."""
    import json

    path = Path(os.environ.get("MUNGGI_BAROMETER_DIR", "public"))
    bm = baro.load(path)
    real = bm is not None
    b = demo_data()
    if not real:
        bm = baro.from_scores(b.scores, min_firms=1)
        bm.trend = baro.demo_trend()
    metrics = path / "metrics.json"
    m = json.loads(metrics.read_text()) if metrics.exists() else None
    n = _swiss(bm.firms)
    stats = [(n, "Firmen täglich neu bewertet", False)]
    links = [("Firma prüfen", "#firma"), ("Portfolio", "#portfolio"), ("Barometer", "#barometer")]
    if m:
        t = m["test_lightgbm"]
        stats += [
            (
                f"{t['recall_top10']:.0%}".replace("%", " %"),
                "der Konkurse stehen im riskantesten Zehntel",
                False,
            ),
            (
                f"{t['lift_top1']:.0f}×",
                "mehr Konkurse im obersten Prozent als im Durchschnitt",
                True,
            ),
        ]
        links.append(("Methode", "#methode"))
    st.markdown(
        theme.hero_image_css()
        + theme.hero(
            "Munggi pfeift, bevor der Konkurs im Amtsblatt steht.",
            "Jeden Morgen liest Munggi die neuen Meldungen im Schweizerischen Handelsamtsblatt "
            "und schätzt für jede Firma, wie wahrscheinlich ein Konkurs in den nächsten zwölf "
            "Monaten ist. Mit Klasse von A bis G und den Gründen dafür.",
            stats,
            links,
        )
        + theme.scale_card(
            (bm.ratings / max(1, bm.firms)).to_dict(),
            f"So verteilen sich die {n} Firmen auf die Risikoklassen",
            "Breite = Anteil der Firmen",
        ),
        unsafe_allow_html=True,
    )
    note = "Beispielfirmen, frei erfunden. Echte Einzelbewertungen werden nicht veröffentlicht."
    st.markdown(theme.section("firma", "Eine Firma prüfen", note), unsafe_allow_html=True)
    firm_view(b, default=_example(b))

    st.markdown(
        theme.section(
            "portfolio",
            "Ein Portfolio überwachen",
            "Kunden und offene Forderungen eintragen: Munggi rechnet den erwarteten Verlust.",
        ),
        unsafe_allow_html=True,
    )
    with st.container(key="sheet_portfolio"):
        watch_view(b)

    st.markdown(
        theme.section(
            "barometer",
            "Konkursbarometer",
            "Echte Durchschnittswerte aus allen bewerteten Firmen."
            if real
            else "Vorführmodus: erfundene Werte.",
        ),
        unsafe_allow_html=True,
    )
    with st.container(key="sheet_barometer"):
        barometer_view(bm)

    if m:
        st.markdown(
            theme.section("methode", "Wie gut ist Munggi?", "Zeitlich getrennter Test"),
            unsafe_allow_html=True,
        )
        with st.container(key="sheet_quality"):
            quality_view(m)
    repo = os.environ.get("MUNGGI_REPO_URL", "https://github.com/WenjaDebug/munggi")
    st.markdown(
        theme.footer(
            "Munggi wertet nur öffentliche Meldungen des Handelsamtsblatts aus. Eine hohe Klasse "
            "ist ein Hinweis zur Prüfung, kein Urteil. Keine Bewertung von Personen.",
            [
                ("Code auf GitHub", repo),
                ("Model Card", f"{repo}/blob/main/docs/MODEL_CARD.md"),
                ("Auswertungsbericht", f"{repo}/blob/results/reports/REPORT.md"),
            ],
        ),
        unsafe_allow_html=True,
    )


def main() -> None:
    if os.environ.get("MUNGGI_PUBLIC") == "1":
        public_main()
        return
    data_dir = os.environ.get("FR_DATA_DIR", "data")
    b = _load(data_dir, os.environ.get("MUNGGI_DEMO") == "1")
    n = _swiss(len(b.scores))
    st.markdown(
        theme.slim_header(
            "Vorführmodus mit erfundenen Firmen" if b.demo else f"Datenstand {b.as_of}"
        )
        + theme.scale_card(
            b.scores["rating"].value_counts(normalize=True).to_dict(),
            f"So verteilen sich die {n} Firmen auf die Risikoklassen",
            "Breite = Anteil der Firmen",
        ),
        unsafe_allow_html=True,
    )
    st.write("")
    t1, t2, t3, t4 = st.tabs(["Firma prüfen", "Watchlist", "Überblick", "Barometer"])
    with t1:
        firm_view(b)
    with t2:
        watch_view(b)
    with t3:
        overview_view(b)
    with t4:
        bm = baro.from_scores(b.scores, min_firms=1 if b.demo else 200)
        trend = Path(data_dir) / "models" / "barometer_trend.csv"
        bm.trend = (
            baro.demo_trend()
            if b.demo
            else (pd.read_csv(trend) if trend.exists() else pd.DataFrame())
        )
        barometer_view(bm)
    st.markdown(
        theme.footer(
            "Eine hohe Klasse ist ein Hinweis zur Prüfung, kein Urteil. Munggi sieht nur "
            "öffentliche SHAB-Meldungen, keine Bilanzen oder Zahlungserfahrungen. Keine "
            "Bewertung von Personen.",
            [],
        ),
        unsafe_allow_html=True,
    )


main()
