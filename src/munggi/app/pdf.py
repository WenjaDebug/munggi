"""Firmenbericht als PDF: eine Seite zum Ablegen im Kundendossier oder Kreditantrag."""

from __future__ import annotations

from io import BytesIO

import pandas as pd

from munggi.models.reasons import LEGAL_FORMS
from munggi.models.scoring import RATING_CLASSES

COLORS = dict(
    zip(
        [c for c, _, _ in RATING_CLASSES],
        ["#1b7f4b", "#4c9a5f", "#94b55d", "#d9b44a", "#e08a3c", "#d0563b", "#a3242f"],
        strict=True,
    )
)
DISCLAIMER = (
    "Munggi wertet ausschliesslich öffentliche Meldungen des Schweizerischen Handelsamtsblatts "
    "aus. Die Einstufung ist eine statistische Schätzung für Gruppen ähnlicher Firmen und ein "
    "Hinweis zur Prüfung, kein Urteil über die einzelne Firma. Bilanzen und Zahlungserfahrungen "
    "sind nicht berücksichtigt."
)


def _pct(v: float, d: int = 1) -> str:
    return f"{100 * float(v):.{d}f} %"


def firm_pdf(r: pd.Series, timeline: pd.DataFrame | None = None, as_of: str = "") -> bytes:
    """Bericht zu einer Firma. ``r`` ist eine Zeile der Bewertungen, ``timeline`` ihre Meldungen."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    base = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=base["BodyText"], fontSize=10, leading=14)
    small = ParagraphStyle("small", parent=body, fontSize=8, leading=11, textColor="#6b7280")
    h1 = ParagraphStyle("h1", parent=base["Title"], fontSize=18, alignment=0, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=base["Heading2"], fontSize=11, spaceBefore=10, spaceAfter=4)
    badge = ParagraphStyle(
        "badge", parent=body, fontSize=30, leading=34, alignment=TA_CENTER, textColor="white"
    )
    grey = colors.HexColor("#e5e7eb")

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=16 * mm,
        title=f"Munggi Firmenbericht {r['uid']}",
        author="Munggi",
    )
    form = LEGAL_FORMS.get(str(r.get("legal_form", "")).zfill(4), "")
    head = Table(
        [
            [
                Paragraph(f"<b>{r['rating']}</b>", badge),
                [
                    Paragraph(str(r["company_name"]), h1),
                    Paragraph(
                        " · ".join(x for x in (str(r["uid"]), str(r.get("seat", "")), form) if x),
                        small,
                    ),
                ],
            ]
        ],
        colWidths=[22 * mm, 148 * mm],
        rowHeights=[22 * mm],
    )
    head.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), colors.HexColor(COLORS[r["rating"]])),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (1, 0), (1, 0), 10),
            ]
        )
    )
    story = [
        Paragraph("Munggi · Konkurs-Frühwarnung", small),
        Spacer(1, 4),
        head,
        Spacer(1, 8),
        Paragraph(
            f"<b>Klasse {r['rating']} – {r['rating_label']}</b>, riskanter als "
            f"{min(99, int(float(r['risk_percentile']) * 100))} % der bewerteten Firmen.",
            body,
        ),
    ]
    cells = [("in 12 Monaten", _pct(r["p_12m"]))]
    if "p_6m" in r and pd.notna(r["p_6m"]):
        cells = [("in 3 Monaten", _pct(r["p_3m"])), ("in 6 Monaten", _pct(r["p_6m"])), *cells]
    if "p_noassets" in r and pd.notna(r["p_noassets"]):
        cells.append(("falls Konkurs: ohne Aktiven", _pct(r["p_noassets"], 0)))
    probs = Table(
        [[c[0] for c in cells], [c[1] for c in cells]],
        colWidths=[170 * mm / len(cells)] * len(cells),
    )
    probs.setStyle(
        TableStyle(
            [
                ("FONTSIZE", (0, 0), (-1, 0), 8),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#6b7280")),
                ("FONTSIZE", (0, 1), (-1, 1), 15),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 8),
                ("LINEBELOW", (0, 1), (-1, 1), 0.5, grey),
            ]
        )
    )
    story += [Paragraph("Konkurswahrscheinlichkeit", h2), probs]
    if r.get("status") == "in Auflösung":
        story.append(Paragraph("Die Firma ist bereits aufgelöst oder in Liquidation.", body))

    story.append(Paragraph("Warum diese Einstufung?", h2))
    for reason in str(r["reasons"]).split(" · "):
        story.append(Paragraph(f"– {reason}", body))
    if r.get("protective"):
        story.append(Paragraph(f"+ {r['protective']} (entlastet)", body))

    if timeline is not None and len(timeline):
        story.append(Paragraph("Belege: jüngste Meldungen im Handelsamtsblatt", h2))
        rows = [["Datum", "Meldung", "Änderung"]]
        for t in timeline.head(10).itertuples(index=False):
            rows.append([pd.Timestamp(t[0]).strftime("%d.%m.%Y"), str(t[1]), str(t[2] or "")])
        tab = Table(rows, colWidths=[26 * mm, 74 * mm, 70 * mm])
        tab.setStyle(
            TableStyle(
                [
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#6b7280")),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.4, grey),
                ]
            )
        )
        story.append(tab)

    story += [
        Spacer(1, 12),
        Paragraph(f"Datenstand {as_of}. {DISCLAIMER}", small),
    ]
    doc.build(story)
    return buf.getvalue()
