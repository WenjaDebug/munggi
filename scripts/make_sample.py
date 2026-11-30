"""Schreibt eine Stichprobe der geparsten Tabellen und pusht sie auf den Branch 'sample-data'.

Aufruf auf dem Pod:  python scripts/make_sample.py
"""

import os
import subprocess
from pathlib import Path

import pandas as pd

data = Path(os.environ.get("FR_DATA_DIR", "/workspace/munggi-data"))
src = data / "interim"
out = Path("sample")
out.mkdir(exist_ok=True)

for f in sorted(src.glob("publications_*.parquet")):
    df = pd.read_parquet(f)
    print(f.name, df.shape, f"{f.stat().st_size / 1e6:.0f} MB")
    df.sample(min(len(df), 15_000), random_state=0).to_parquet(out / f.name, index=False)
    print("  Spalten:", ", ".join(df.columns))

EMAIL = "343926189+WenjaDebug@users.noreply.github.com"
ident = ["-c", "user.name=WenjaDebug", "-c", f"user.email={EMAIL}"]
subprocess.run(["git", "checkout", "-B", "sample-data"], check=True)
subprocess.run(["git", "add", "-f", "sample"], check=True)
subprocess.run(["git", *ident, "commit", "-m", "Stichprobe der geparsten Tabellen"], check=True)
subprocess.run(["git", "push", "-f", "origin", "sample-data"], check=True)
subprocess.run(["git", "checkout", "main"], check=True)
