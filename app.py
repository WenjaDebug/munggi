"""Einstieg für die öffentliche Fassung (Streamlit Cloud): Barometer, Beispielfirmen, Güte.

Zeigt nie echte Firmenbewertungen. Lokal: ``streamlit run app.py``.
"""

import os
import runpy
from pathlib import Path

ROOT = Path(__file__).parent
os.environ.setdefault("MUNGGI_PUBLIC", "1")
os.environ.setdefault("MUNGGI_BAROMETER_DIR", str(ROOT / "public"))
runpy.run_path(str(ROOT / "src" / "munggi" / "app" / "streamlit_app.py"), run_name="__main__")
