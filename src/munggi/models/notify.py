"""E-Mail-Alarm für die Watchlist: Wer Kunden beobachtet, will nicht täglich nachschauen.

Versand über einen beliebigen SMTP-Server. Ohne Konfiguration passiert nichts. Einstellungen
(Umgebungsvariablen): ``FR_SMTP_HOST``, ``FR_SMTP_PORT`` (Standard 587), ``FR_SMTP_USER``,
``FR_SMTP_PASSWORD``, ``FR_MAIL_FROM`` und ``FR_ALERT_TO`` (mehrere Adressen mit Komma).
"""

from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage

import pandas as pd


def build_mail(alerts: pd.DataFrame, day: str, sender: str, to: list[str]) -> EmailMessage | None:
    """Nachricht mit den Veränderungen auf der Watchlist; ``None``, wenn nichts zu melden ist."""
    if alerts.empty:
        return None
    lines = [f"Munggi hat am {day} folgende Veränderungen auf Ihrer Watchlist festgestellt:", ""]
    for r in alerts.itertuples():
        before = getattr(r, "rating_before", None)
        change = f"{before} → {r.rating}" if isinstance(before, str) else f"Klasse {r.rating}"
        lines.append(f"• {r.company_name} ({r.uid}): {r.alarm}, {change}")
        reasons = getattr(r, "reasons", None)
        if isinstance(reasons, str) and reasons:
            lines.append(f"  Gründe: {reasons}")
    lines += [
        "",
        "Die Einstufung ist ein Hinweis zur Prüfung, kein Urteil über die einzelne Firma.",
    ]
    msg = EmailMessage()
    msg["Subject"] = f"Munggi: {len(alerts)} Veränderung(en) auf der Watchlist"
    msg["From"] = sender
    msg["To"] = ", ".join(to)
    msg.set_content("\n".join(lines))
    return msg


def send_watch_alerts(alerts: pd.DataFrame, day: str) -> bool:
    """Verschickt den Alarm, falls SMTP konfiguriert ist. Gibt zurück, ob gesendet wurde."""
    host, to = os.environ.get("FR_SMTP_HOST"), os.environ.get("FR_ALERT_TO")
    if not host or not to:
        return False
    user = os.environ.get("FR_SMTP_USER", "")
    sender = os.environ.get("FR_MAIL_FROM", user)
    msg = build_mail(alerts, day, sender, [a.strip() for a in to.split(",") if a.strip()])
    if msg is None:
        return False
    with smtplib.SMTP(host, int(os.environ.get("FR_SMTP_PORT", "587")), timeout=30) as smtp:
        smtp.starttls()
        if user:
            smtp.login(user, os.environ.get("FR_SMTP_PASSWORD", ""))
        smtp.send_message(msg)
    return True
