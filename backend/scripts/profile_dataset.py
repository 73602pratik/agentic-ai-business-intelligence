
"""Profile the Online Retail II dataset before Databricks ingestion."""

import argparse
from pathlib import Path

import pandas as pd

COLUMN_MAPPING = {
    "Invoice": "invoice_no",
    "InvoiceNo": "invoice_no",
    "StockCode": "stock_code",
    "Description": "description",
    "Quantity": "quantity",
    "InvoiceDate": "invoice_date",
    "Price": "unit_price",
    "UnitPrice": "unit_price",
    "Customer ID": "customer_id",
    "CustomerID": "customer_id",
    "Country": "country",
}

REQUIRED_COLUMNS = [
    "invoice_no",
    "stock_code",
    "description",
    "quantity",
    "invoice_date",
    "unit_price",
    "customer_id",
    "country",
]


def load_dataset(file_path: Path) -> pd.DataFrame:
    """Load and combine all retail worksheets."""

    if not file_path.is_file():
        raise FileNotFoundError(f"Dataset not found: {file_path}")

    frames = []

    with pd.ExcelFile(file_path, engine="openpyxl") as workbook:

        print("\n===== EXCEL WORKSHEETS =====")
        print(workbook.sheet_names)

        for sheet in workbook.sheet_names:

            df = pd.read_excel(workbook, sheet_name=sheet)

            df.columns = df.columns.str.strip()
            df = df.rename(columns=COLUMN_MAPPING)

            missing = set(REQUIRED_COLUMNS) - set(df.columns)

            if missing:
                raise ValueError(
                    f"Missing columns in {sheet}: {missing}"
                )

            if not df.columns.is_unique:
                raise ValueError(
                    f"Duplicate column names in {sheet}"
                )

            extra = set(df.columns) - set(REQUIRED_COLUMNS)

            if extra:
                print(f"Additional columns in {sheet}: {extra}")

            df = df[REQUIRED_COLUMNS].copy()

            # Preserve worksheet information for lineage.
            df["source_sheet"] = sheet

            # Preserve original Excel row numbers.
            df["source_row"] = range(2, len(df) + 2)

            frames.append(df)

            print(f"{sheet}: {len(df):,} rows")

    return pd.concat(frames, ignore_index=True)


def profile_dataset(df: pd.DataFrame) -> None:
    """Inspect dataset quality without deleting records."""

    print("\n===== DATASET OVERVIEW =====")

    print(f"Total records: {len(df):,}")
    print(f"Business columns: {len(REQUIRED_COLUMNS)}")

    print("\n===== FIRST FIVE RECORDS =====")
    print(df.head().to_string(index=False))

    print("\n===== ORIGINAL DATA TYPES =====")
    print(df.dtypes)

    print("\n===== MISSING VALUES =====")

    missing_report = pd.DataFrame({
        "missing_count": df[REQUIRED_COLUMNS].isna().sum(),
        "missing_percentage": (
            df[REQUIRED_COLUMNS].isna().mean() * 100
        ).round(2),
    })

    print(missing_report)

    print("\n===== DUPLICATE ANALYSIS =====")

    duplicates = df.duplicated(
        subset=REQUIRED_COLUMNS
    ).sum()

    within_sheet = df.duplicated(
        subset=["source_sheet", *REQUIRED_COLUMNS]
    ).sum()

    print(f"Combined duplicate candidates: {duplicates:,}")
    print(f"Within-sheet duplicates: {within_sheet:,}")
    print(
        "Additional cross-sheet duplicates:",
        f"{duplicates - within_sheet:,}",
    )

    # Convert values for profiling only.
    quantity = pd.to_numeric(
        df["quantity"], errors="coerce"
    )

    price = pd.to_numeric(
        df["unit_price"], errors="coerce"
    )

    dates = pd.to_datetime(
        df["invoice_date"], errors="coerce"
    )

    invoices = (
        df["invoice_no"]
        .astype("string")
        .str.strip()
        .str.upper()
    )

    cancellation = invoices.str.startswith(
        "C", na=False
    )

    print("\n===== DATA QUALITY CHECKS =====")

    print("Invalid or missing quantity:", quantity.isna().sum())
    print("Invalid or missing price:", price.isna().sum())
    print("Invalid or missing dates:", dates.isna().sum())
    print("Negative quantities:", quantity.lt(0).sum())
    print("Zero quantities:", quantity.eq(0).sum())
    print("Negative prices:", price.lt(0).sum())
    print("Zero prices:", price.eq(0).sum())
    print("Cancellation records:", cancellation.sum())

    print("\n===== BUSINESS DATA COVERAGE =====")

    print("First transaction:", dates.min())
    print("Last transaction:", dates.max())
    print("Unique invoices:", df["invoice_no"].nunique())
    print("Unique products:", df["stock_code"].nunique())
    print("Known customers:", df["customer_id"].nunique())
    print("Countries:", df["country"].nunique())

    print("\n===== DATE COVERAGE BY WORKSHEET =====")

    coverage = df.assign(
        parsed_date=dates
    ).groupby("source_sheet")["parsed_date"].agg(
        ["min", "max"]
    )

    print(coverage)

    print("\n===== PRELIMINARY LINE VALUE ANALYSIS =====")

    line_value = quantity * price

    sales_candidates = (
        quantity.gt(0)
        & price.gt(0)
        & ~cancellation
        & invoices.notna()
    )

    cancellation_candidates = (
        cancellation
        & quantity.lt(0)
        & price.gt(0)
    )

    gross_candidate = line_value[sales_candidates].sum()

    credit_candidate = abs(
        line_value[cancellation_candidates].sum()
    )

    print(f"Candidate gross sales: GBP {gross_candidate:,.2f}")
    print(f"Candidate cancellation credits: GBP {credit_candidate:,.2f}")

    print(
        "\nThese are preliminary values before "
        "deduplication and transaction classification."
    )

    print("\n===== PROFILING COMPLETED =====")
    print("No transaction records were deleted.")
    print("The original Excel file remains unchanged.")


def main() -> None:
    """Execute the dataset profiling workflow."""

    parser = argparse.ArgumentParser(
        description="Profile Online Retail II transactions."
    )

    parser.add_argument("dataset", type=Path)

    args = parser.parse_args()

    try:
        df = load_dataset(args.dataset)
        profile_dataset(df)

    except (FileNotFoundError, ValueError, OSError) as error:
        raise SystemExit(f"Profiling failed: {error}") from error


if __name__ == "__main__":
    main()
