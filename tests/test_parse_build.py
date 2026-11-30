"""Zusammenführen der Teil-Dateien beim Parsen."""

import pandas as pd
import pyarrow.parquet as pq

from munggi.parse.build import _merge_parts


def test_merge_parts_with_different_columns(tmp_path):
    # Eine Spalte, die nur im zweiten Block vorkommt, darf das Zusammenführen nicht abbrechen.
    pd.DataFrame({"id": ["a", "b"], "x": [1, 2]}).to_parquet(tmp_path / "p1.parquet", index=False)
    pd.DataFrame({"id": ["b", "c"], "x": [3, 4], "chg": [True, None]}).to_parquet(
        tmp_path / "p2.parquet", index=False
    )
    n = _merge_parts([tmp_path / "p1.parquet", tmp_path / "p2.parquet"], tmp_path / "out.parquet")
    out = pq.read_table(tmp_path / "out.parquet").to_pandas().set_index("id")
    assert n == 3
    assert out.loc["b", "x"] == 3  # der spätere Block gewinnt
    assert pd.isna(out.loc["a", "chg"])
