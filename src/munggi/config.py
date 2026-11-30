"""Zentrale Einstellungen. Alles, was sich zwischen Laptop, RunPod und GitHub Actions
unterscheidet, lässt sich über Umgebungsvariablen mit Präfix ``FR_`` überschreiben."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.environ.get(f"FR_{name}", default)


@dataclass(frozen=True)
class Settings:
    # API
    base_url: str = field(default_factory=lambda: _env("BASE_URL", "https://amtsblattportal.ch"))
    user_agent: str = field(
        default_factory=lambda: _env("USER_AGENT", "munggi/0.1 (research project; polite crawler)")
    )
    # Höflichkeit: maximale Anfragen pro Sekunde und gleichzeitige Verbindungen
    rate_per_sec: float = field(default_factory=lambda: float(_env("RATE", "4")))
    concurrency: int = field(default_factory=lambda: int(_env("CONCURRENCY", "4")))
    page_size: int = field(default_factory=lambda: int(_env("PAGE_SIZE", "200")))
    timeout_s: float = field(default_factory=lambda: float(_env("TIMEOUT", "30")))
    max_retries: int = field(default_factory=lambda: int(_env("MAX_RETRIES", "6")))

    # Speicherorte
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", "data")))

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def listing_dir(self) -> Path:
        return self.raw_dir / "listing"

    @property
    def xml_dir(self) -> Path:
        return self.raw_dir / "xml"

    @property
    def interim_dir(self) -> Path:
        return self.data_dir / "interim"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def state_db(self) -> Path:
        return self.data_dir / "state.sqlite"


def get_settings() -> Settings:
    return Settings()
