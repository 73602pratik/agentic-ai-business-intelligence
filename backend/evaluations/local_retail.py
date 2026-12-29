"""Run the retail benchmark through the real chat workflow with a local SQL engine."""

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from app.schemas.analytics import ChatRequest
from app.services.chat_service import ChatService

SOURCE = Path(__file__).resolve().parents[2] / "data_engineering/data/raw/online_retail_ii.parquet"


@contextmanager
def local_chat():
    """Build only the gold projections needed by these questions, in memory."""
    import duckdb  # Optional evaluation dependency, never used by the server.

    if not SOURCE.is_file():
        raise FileNotFoundError(f"Missing local retail file: {SOURCE}")

    with duckdb.connect(config={"threads": 2}) as db:
        db.read_parquet(str(SOURCE)).create_view("raw")
        db.execute("""
            ATTACH ':memory:' AS workspace;
            CREATE SCHEMA workspace.retail_gold;
            CREATE MACRO DATEDIFF(day_end, day_start) AS (day_end - day_start);
            CREATE TABLE eligible AS
            SELECT coalesce(cast(customer_id AS VARCHAR), 'UNKNOWN') AS customer_key,
                   trim(stock_code) AS product_key, trim(description) AS label,
                   trim(country) AS country_key, invoice_no,
                   cast(invoice_date AS DATE) AS transaction_date,
                   CASE WHEN quantity > 0 THEN 'SALE' ELSE 'CANCELLATION' END AS transaction_type,
                   quantity * cast(unit_price AS DECIMAL(16,4)) AS signed_revenue
            FROM raw
            WHERE unit_price > 0
              AND ((invoice_no LIKE 'C%' AND quantity < 0)
                OR (invoice_no NOT LIKE 'C%' AND quantity > 0))
              AND (source_sheet = 'Year 2010-2011' OR invoice_date < DATE '2010-12-01');
            CREATE TABLE workspace.retail_gold.fact_sales AS
                SELECT *, transaction_date AS date_key, greatest(0, signed_revenue) AS gross_sales
                FROM eligible;
            CREATE TABLE workspace.retail_gold.dim_date AS
                SELECT DISTINCT transaction_date AS date_key, year(transaction_date) AS year,
                       strftime(transaction_date, '%Y-%m') AS year_month FROM eligible;
            CREATE TABLE workspace.retail_gold.dim_customer AS
                SELECT DISTINCT customer_key, nullif(customer_key, 'UNKNOWN') AS customer_id
                FROM eligible;
            CREATE TABLE workspace.retail_gold.dim_product AS
                SELECT product_key, product_key AS stock_code,
                       mode(label ORDER BY label) AS description
                FROM eligible GROUP BY product_key;
            CREATE TABLE workspace.retail_gold.dim_country AS
                SELECT DISTINCT country_key, country_key AS country_name FROM eligible;
        """)

        @contextmanager
        def local_connection():
            yield db

        with (
            patch("app.query_engine.executor.get_connection", local_connection),
            patch("app.llm.gateway.get_llm", side_effect=AssertionError("Unexpected model call")),
            patch("app.services.chat_service.get_cached_response", return_value=None),
            patch("app.services.chat_service.store_cached_response"),
        ):
            service = ChatService()

            def submit(question: str) -> dict:
                response = service.chat(ChatRequest(question=question), owner_id="offline")
                return response.model_dump(mode="json")

            yield submit
