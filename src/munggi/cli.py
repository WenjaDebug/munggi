"""Kommandozeile. Übersicht: ``munggi --help``.

Typischer Ablauf:
    munggi probe                      # Erreichbarkeit und Tempo der API messen
    munggi listing --since 2019-01-01 # Welle 1: Metadaten
    munggi select --rubric KK         # Welle 2 auswählen
    munggi details                    # Welle 2: Volltexte laden
    munggi parse                      # XML -> Parquet
    munggi status                     # Fortschritt
    munggi features                   # Firmen-Panel mit Merkmalen und Label
    munggi train                      # Modell trainieren, testen, alle Firmen bewerten
"""

from __future__ import annotations

import asyncio
import logging
import statistics
import time
from datetime import date

import typer

from munggi.config import get_settings
from munggi.ingest.client import ShabClient
from munggi.ingest.details import run_details
from munggi.ingest.listing import run_listing
from munggi.ingest.state import State
from munggi.parse.build import build_tables

app = typer.Typer(add_completion=False, help="Konkurs-Frühwarnung aus SHAB-Daten.")
RUBRICS = ["HR", "KK", "SB"]


@app.callback()
def _main(verbose: bool = typer.Option(False, "--verbose", "-v")) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx loggt jede Anfrage auf INFO: bei Millionen Abrufen nur Lärm
    logging.getLogger("httpx").setLevel(logging.DEBUG if verbose else logging.WARNING)


@app.command()
def probe(n: int = typer.Option(20, help="Anzahl Volltext-Abrufe für die Messung")) -> None:
    """Prüft die API: Antwortformat, Felder der Liste, Latenz und Drosselung."""
    s = get_settings()

    async def go() -> None:
        async with ShabClient(s) as c:
            page = await c.list_publications(rubrics=["HR"], size=max(n, 20))
            items = page.get("content", [])
            typer.echo(f"Liste ok: total HR = {page.get('total')}, Einträge = {len(items)}")
            if items:
                typer.echo(f"Felder in meta: {sorted(items[0].get('meta', {}).keys())}")
            lat: list[float] = []
            for it in items[:n]:
                t0 = time.perf_counter()
                xml = await c.publication_xml(it["meta"]["id"])
                lat.append(time.perf_counter() - t0)
            if lat:
                typer.echo(
                    f"XML ok: {len(lat)} Abrufe, Median {statistics.median(lat):.2f}s, "
                    f"max {max(lat):.2f}s, letztes XML {len(xml)} Zeichen"
                )
            st = c.stats
            typer.echo(
                f"Anfragen {st.requests}, Wiederholungen {st.retries}, gebremst {st.throttled}, "
                f"Rate jetzt {c.limiter.rate:.1f}/s"
            )

    asyncio.run(go())


@app.command()
def listing(
    since: str = typer.Option("2019-01-01", help="Startdatum JJJJ-MM-TT"),
    until: str = typer.Option(date.today().isoformat(), help="Enddatum JJJJ-MM-TT"),
    rubric: list[str] = typer.Option(RUBRICS, help="Rubriken, mehrfach angebbar"),
) -> None:
    """Welle 1: Metadaten aller Meldungen in die Zustandsdatenbank laden (fortsetzbar)."""
    s = get_settings()
    state = State(s.state_db)

    async def go() -> None:
        async with ShabClient(s) as c:
            await run_listing(
                c, state, rubric, date.fromisoformat(since), date.fromisoformat(until)
            )

    try:
        asyncio.run(go())
    finally:
        state.close()


@app.command()
def select(
    rubric: list[str] = typer.Option(..., help="Rubriken für den Volltext"),
    since: str = typer.Option("2019-01-01", help="Nur Meldungen ab diesem Datum"),
    until: str = typer.Option(None, help="Optional: nur Meldungen bis zu diesem Datum"),
    sub_rubric: list[str] = typer.Option([], help="Optional: nur diese Unterrubriken"),
) -> None:
    """Markiert Meldungen für Welle 2."""
    s = get_settings()
    state = State(s.state_db)
    where = f"rubric IN ({','.join('?' * len(rubric))}) AND pub_date >= ?"
    params: tuple = (*rubric, since)
    if until:
        where += " AND substr(pub_date, 1, 10) <= ?"
        params += (until,)
    if sub_rubric:
        where += f" AND sub_rubric IN ({','.join('?' * len(sub_rubric))})"
        params += tuple(sub_rubric)
    n = state.select(where, params)
    typer.echo(f"{n} Meldungen für den Volltext ausgewählt.")
    state.close()


@app.command()
def details(limit: int = typer.Option(None, help="Höchstens so viele Meldungen laden")) -> None:
    """Welle 2: Volltext-XML aller ausgewählten, noch offenen Meldungen laden."""
    s = get_settings()
    state = State(s.state_db)

    async def go() -> None:
        async with ShabClient(s) as c:
            await run_details(c, state, s.xml_dir, limit=limit)

    try:
        asyncio.run(go())
    finally:
        state.close()


@app.command("reset-failed")
def reset_failed() -> None:
    """Fehlgeschlagene Meldungen wieder auf offen setzen."""
    s = get_settings()
    state = State(s.state_db)
    n = state.conn.execute("UPDATE publications SET fetched=0 WHERE fetched=-1").rowcount
    state.conn.commit()
    typer.echo(f"{n} Meldungen wieder offen.")
    state.close()


@app.command()
def parse() -> None:
    """Alle geladenen XML-Shards zu Parquet-Tabellen verarbeiten."""
    s = get_settings()
    counts = build_tables(s.xml_dir, s.interim_dir)
    for rubric, n in sorted(counts.items()):
        typer.echo(f"{rubric}: {n:,} Meldungen -> {s.interim_dir}/publications_{rubric}.parquet")


@app.command()
def status() -> None:
    """Fortschritt beider Wellen."""
    s = get_settings()
    state = State(s.state_db)
    typer.echo(
        f"{'Rubrik':<6} {'Meldungen':>10} {'von':>11} {'bis':>11} "
        f"{'gewählt':>9} {'geladen':>9} {'Fehler':>7}"
    )
    for rubric, n, lo, hi, sel, ok, bad in state.summary():
        typer.echo(
            f"{rubric:<6} {n:>10,} {lo or '-':>11} {hi or '-':>11} "
            f"{sel or 0:>9,} {ok or 0:>9,} {bad or 0:>7,}"
        )
    state.close()


@app.command()
def embed(
    backend: str = typer.Option("auto", help="auto, transformer oder tfidf"),
) -> None:
    """Zweckbeschreibungen einbetten: Zweck-Profil und Zweck-Gruppen für die Merkmale."""
    from munggi.features.purpose import build_purpose_table

    s = get_settings()
    t0 = time.time()
    table = build_purpose_table(s.interim_dir / "publications_HR.parquet", s.interim_dir, backend)
    typer.echo(f"Zweck-Tabelle: {len(table):,} Zwecke in {time.time() - t0:.0f}s")


@app.command()
def features(
    horizon_days: int = typer.Option(365, help="Vorhersagehorizont in Tagen"),
    min_snapshot: str = typer.Option(
        "2021-07-01", help="Erster Bewertungszeitpunkt (Tageslauf: letzte ~2 Jahre)"
    ),
) -> None:
    """Firmen-Panel (Firma x Quartal) mit Merkmalen und Konkurs-Label bauen."""
    from munggi.features.panel import build_panel, load_events, write_parquet_chunked

    s = get_settings()
    t0 = time.time()
    events = load_events(s.interim_dir)
    typer.echo(
        f"Geladen: {len(events.hr):,} HR, {len(events.kk):,} KK, {len(events.sb):,} SB "
        f"mit UID, Datenstand {events.data_end:%Y-%m-%d}"
    )
    panel = build_panel(
        events, horizon_days=horizon_days, min_snapshot=min_snapshot, consume=True
    )
    s.processed_dir.mkdir(parents=True, exist_ok=True)
    write_parquet_chunked(panel, s.processed_dir / "panel.parquet")
    known = panel[panel["label_known"]]
    typer.echo(
        f"Panel: {len(panel):,} Zeilen, {panel['uid'].nunique():,} Firmen, {time.time() - t0:.0f}s"
    )
    by = known.groupby(known["snapshot"].dt.strftime("%Y-%m-%d"))["y"].agg(["size", "sum", "mean"])
    typer.echo("Schnappschuss    Firmen  Konkurse  Rate")
    for snap, row in by.iterrows():
        typer.echo(f"{snap}  {int(row['size']):>9,} {int(row['sum']):>8,}  {row['mean']:.2%}")
    typer.echo(f"Heute aktiv bewertet: {int(panel['is_latest'].sum()):,} Firmen")


def _load_panel(s):
    import pandas as pd
    import pyarrow.parquet as pq

    from munggi.features.panel import FEATURES

    path = s.processed_dir / "panel.parquet"
    meta = ["uid", "snapshot", "y", "y_3m", "y_6m", "label_known", "is_latest"]
    meta += ["company_name", "seat"]
    names = set(pq.read_schema(path).names)
    cols = [c for c in dict.fromkeys([*meta, *FEATURES]) if c in names]
    return pd.read_parquet(path, columns=cols)  # nur benötigte Spalten: spart Speicher


def _score_and_save(s, panel, booster, short: dict, neg_frac: float, loss=None):
    """Bewertung von heute, Verlauf und Alarme gegenüber dem letzten Stand speichern."""
    import json

    import pandas as pd

    from munggi.models.monitor import compare, summary, watch_alerts
    from munggi.models.train import score_history, score_latest

    scores = score_latest(panel, booster, neg_frac, short_boosters=short, loss_booster=loss)
    out = s.processed_dir / "scores.parquet"
    if out.exists():
        alerts = compare(pd.read_parquet(out), scores)
        alerts.to_parquet(s.processed_dir / "alerts.parquet", index=False)
        counts = summary(alerts)
        (s.models_dir / "alerts_summary.json").write_text(
            json.dumps(
                {"date": str(pd.Timestamp.now().date()), "counts": counts},
                ensure_ascii=False,
                indent=1,
            )
        )
        typer.echo(
            "Alarme seit letzter Bewertung: "
            + (", ".join(f"{k} {v:,}" for k, v in counts.items()) or "keine")
        )
        mine = watch_alerts(alerts, s.data_dir / "watchlist.csv")
        for r in mine.itertuples():
            typer.echo(f"  WATCHLIST {r.alarm}: {r.company_name} ({r.uid}) -> {r.rating}")
        from munggi.models.notify import send_watch_alerts

        try:
            if send_watch_alerts(mine, str(pd.Timestamp.now().date())):
                typer.echo(f"  E-Mail-Alarm verschickt ({len(mine)} Firmen)")
        except OSError as e:  # ein Mailproblem darf die Bewertung nicht abbrechen
            typer.echo(f"  E-Mail-Alarm fehlgeschlagen: {e}")
    scores.to_parquet(out, index=False)
    hist = score_history(panel, booster, neg_frac, scores.attrs["calibration_shift"])
    hist.to_parquet(s.processed_dir / "scores_history.parquet", index=False)
    from munggi.features.timeline import write_timeline

    n = write_timeline(s.interim_dir, s.processed_dir / "timeline.parquet")
    typer.echo(f"Zeitleiste für die App: {n:,} Meldungen")
    return scores


def _print_top(s, scores) -> None:
    typer.echo(f"Risiko-Liste: {len(scores):,} Firmen -> {s.processed_dir / 'scores.parquet'}")
    for r in scores[scores["status"] == "aktiv"].head(5).itertuples():
        p3 = f"{r.p_3m:6.1%}" if "p_3m" in scores else "   -  "
        typer.echo(f"  {r.rating} {p3} {r.p_12m:6.1%}  {str(r.company_name)[:36]:<36}  {r.reasons}")


@app.command()
def train(
    full: bool = typer.Option(
        False, "--full", help="Mit Parametersuche, Backtest, Merkmalsgruppen und Nutzenrechnung"
    ),
) -> None:
    """Out-of-time-Evaluation, Endmodell und Risiko-Liste aller aktiven Firmen."""
    from munggi.models.train import TrainConfig, fit_final, train_and_evaluate

    s = get_settings()
    panel = _load_panel(s)
    cfg = TrainConfig()
    if full:
        from munggi.models.report import (
            barometer_trend,
            full_evaluation,
            latest_barometer,
            summary_lines,
            write_markdown,
        )

        out = full_evaluation(panel, s.models_dir, cfg)
        res, cfg = out["result"], out["config"]
        for line in summary_lines(res):
            typer.echo(line)
    else:
        res = train_and_evaluate(panel, s.models_dir, cfg)
        for name in ("test_baseline_logit", "test_lightgbm"):
            m = res[name]
            typer.echo(
                f"{name:<20} AUC {m['roc_auc']:.3f}  PR-AUC {m['pr_auc']:.3f}  "
                f"Lift Top 1% {m['lift_top1']:.1f}x  Top 10% erfasst {m['recall_top10']:.0%}  "
                f"Brier {m['brier']:.4f}"
            )
    typer.echo(
        "Wichtigste Merkmale: "
        + ", ".join(f"{f['label']} {f['gain_share']:.0%}" for f in res["top_features"][:8])
    )
    booster = fit_final(panel, s.models_dir, res["best_iteration"], cfg)
    iters = {h["months"]: h["best_iteration"] for h in res.get("horizons", [])}
    short = {
        months: fit_final(panel, s.models_dir, iters.get(months, res["best_iteration"]), cfg, label)
        for months in (3, 6)
        if (label := f"y_{months}m") in panel
    }
    from munggi.models.loss import fit_final_loss

    loss_iter = (res.get("loss") or {}).get("best_iteration", 150)
    loss = fit_final_loss(panel, s.models_dir, loss_iter, cfg)
    scores = _score_and_save(s, panel, booster, short, cfg.neg_frac, loss)
    if full:
        import json

        latest_barometer(scores, s.models_dir)
        barometer_trend(panel, s.models_dir)
        mpath = s.models_dir / "metrics.json"
        m = json.loads(mpath.read_text())
        m["calibration_today"] = dict(scores.attrs)
        m["scored_firms"] = int(len(scores))
        mpath.write_text(json.dumps(m, indent=2, ensure_ascii=False, default=str))
        write_markdown(m, s.models_dir)
    _print_top(s, scores)


@app.command()
def score() -> None:
    """Tägliche Bewertung mit den gespeicherten Endmodellen (ohne neues Training) und Alarme."""
    import json

    import lightgbm as lgb

    s = get_settings()
    panel = _load_panel(s)
    cfg = json.loads((s.models_dir / "metrics.json").read_text())["config"]
    booster = lgb.Booster(model_file=str(s.models_dir / "model_final.txt"))
    short = {
        months: lgb.Booster(model_file=str(path))
        for months in (3, 6)
        if (path := s.models_dir / f"model_final_{months}m.txt").exists()
    }
    loss_path = s.models_dir / "model_final_noassets.txt"
    loss = lgb.Booster(model_file=str(loss_path)) if loss_path.exists() else None
    scores = _score_and_save(s, panel, booster, short, cfg["neg_frac"], loss)
    from munggi.models.report import latest_barometer

    latest_barometer(scores, s.models_dir)  # nur Durchschnittswerte für die öffentliche Seite
    _print_top(s, scores)


if __name__ == "__main__":
    app()
