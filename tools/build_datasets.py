"""Convert the CSV files written by export_reference.R into the bundled Parquet datasets.

Usage: python tools/build_datasets.py <folder with the CSV files>
"""

import sys
from pathlib import Path

import polars as pl

DATA = Path(__file__).parents[1] / "src" / "disposition_effect" / "data"

for path in sorted(Path(sys.argv[1]).glob("*.csv")):
    text = {"investor": pl.String, "type": pl.String, "asset": pl.String, "datetime": pl.String}
    df = pl.read_csv(path, infer_schema_length=None, schema_overrides=text)
    df = df.with_columns(
        pl.col("datetime").str.to_datetime("%Y-%m-%dT%H:%M:%S", time_unit="us", time_zone="UTC"),
        pl.col(pl.Int64).cast(pl.Float64),
    )
    df.write_parquet(DATA / f"{path.stem}.parquet", compression="zstd", compression_level=19)
    print(path.stem, df.shape)
