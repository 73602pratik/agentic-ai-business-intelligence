"""Convert the Online Retail II workbook to Parquet for Databricks."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import pyarrow.parquet as pq
from profile_dataset import load_dataset

DEFAULT_SOURCE = (
    Path(__file__).resolve().parents[2]
    / "data_engineering"
    / "data"
    / "raw"
    / "online_retail_II.xlsx"
)
EXPECTED_ROWS = 1_067_371


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", default=DEFAULT_SOURCE)
    source = parser.parse_args().source
    output = source.with_name("online_retail_ii.parquet")

    try:
        df = load_dataset(source)
        if len(df) != EXPECTED_ROWS:
            raise ValueError(f"Expected {EXPECTED_ROWS:,} rows, found {len(df):,}")

        for column in ("invoice_no", "stock_code", "description", "country"):
            df[column] = df[column].astype("string")
        df["customer_id"] = df["customer_id"].astype("Int64").astype("string")
        df["invoice_date"] = pd.to_datetime(df["invoice_date"], errors="raise")

        with TemporaryDirectory(dir=output.parent) as staging_dir:
            staged_output = Path(staging_dir) / output.name
            df.to_parquet(
                staged_output,
                engine="pyarrow",
                compression="snappy",
                index=False,
                coerce_timestamps="us",
            )
            metadata = pq.read_metadata(staged_output)
            if metadata.num_rows != EXPECTED_ROWS:
                raise ValueError(f"Parquet row count mismatch: {metadata.num_rows:,}")
            schema = pq.read_schema(staged_output)
            staged_output.replace(output)
    except (OSError, TypeError, ValueError) as error:
        raise SystemExit(f"Conversion failed: {error}") from error

    print(f"\nWrote {metadata.num_rows:,} records and {metadata.num_columns} columns")
    print(f"Output: {output.resolve()}")
    print(f"Excel: {source.stat().st_size / 1024**2:.2f} MiB")
    print(f"Parquet: {output.stat().st_size / 1024**2:.2f} MiB")
    print("\nRecords by worksheet")
    print(df.groupby("source_sheet").size().to_string())
    print("\nParquet schema")
    print(schema.remove_metadata())


if __name__ == "__main__":
    main()
