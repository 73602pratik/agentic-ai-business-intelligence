"""Rebuild the public, aggregate-only sample using Python + DuckDB.

Source: Chen, D. (2012). Online Retail II. UCI Machine Learning Repository.
https://doi.org/10.24432/C5CG6D (CC BY 4.0, https://creativecommons.org/licenses/by/4.0/).
The overlapping source sheets were reconciled and eligible lines aggregated.
No invoice numbers, customer IDs or line-level records are exported.
"""

import json
from decimal import Decimal
from pathlib import Path

import duckdb

frontend = Path(__file__).resolve().parents[1]
source = frontend.parent / "data_engineering/data/raw/online_retail_ii.parquet"
output = frontend / "src/lib/sample/aggregates.json"
db = duckdb.connect(config={"threads": 2})
db.read_parquet(str(source)).create_view("raw")

# Use only the later worksheet for December 2010. Keep within-sheet repeats.
db.execute("""
    CREATE TEMP TABLE sales AS
    SELECT strftime(invoice_date, '%Y-%m') AS m, invoice_no, customer_id,
           CAST(invoice_date AS DATE) AS transaction_date,
           trim(country) AS country, trim(stock_code) AS product,
           trim(description) AS label, quantity,
           quantity * CAST(unit_price AS DECIMAL(16,4)) AS revenue
    FROM raw
    WHERE unit_price > 0
      AND ((invoice_no LIKE 'C%' AND quantity < 0)
        OR (invoice_no NOT LIKE 'C%' AND quantity > 0))
      AND (source_sheet = 'Year 2010-2011' OR invoice_date < DATE '2010-12-01')
""")

# Compute each distinct count at its own grain. Annual counts cannot be
# recovered by adding distinct customer or invoice counts across months.
measures = """
    count(*) AS matched_records,
    sum(revenue) AS net_revenue,
    sum(greatest(0, revenue)) AS gross_sales,
    count(DISTINCT invoice_no) FILTER (quantity > 0) AS total_orders,
    count(DISTINCT customer_id) FILTER (quantity > 0) AS unique_customers,
    sum(greatest(0, quantity)) AS units_sold,
    sum(greatest(0, -quantity)) AS units_returned
"""


def query(sql):
    rows = db.execute(sql)
    return [dict(zip((c[0] for c in rows.description), row)) for row in rows.fetchall()]


periods = {}
for group in ["m", "left(m,4)", "left(m,4) || '-Q' || quarter(CAST(m||'-01' AS DATE))"]:
    for row in query(f"SELECT {group} AS period, {measures} FROM sales GROUP BY 1 ORDER BY 1"):
        periods[row.pop("period")] = row

for year, reference in [("2010", "9247284.544"), ("2011", "9020933.034")]:
    assert periods[year]["net_revenue"] == Decimal(reference)

# Keep the complete countries and a compact union of the best sellers by
# value. The representative name is the most frequent label per stock code.
groups = {}
for year in (2010, 2011):
    for end in (11, 12):
        period = f"{year}-01:{year}-{end}"
        window = f"m BETWEEN '{year}-01' AND '{year}-{end}'"
        periods[period] = query(f"SELECT {measures} FROM sales WHERE {window}")[0]
        groups[period] = {
            "country": query(f"""
                SELECT country, {measures} FROM sales WHERE {window}
                GROUP BY country ORDER BY country
            """),
            "product": query(f"""
                SELECT product, mode(label ORDER BY label) AS product_description,
                       {measures}
                FROM sales WHERE {window}
                GROUP BY product
                QUALIFY row_number() OVER (ORDER BY net_revenue DESC, product) <= 10
                     OR row_number() OVER (ORDER BY gross_sales DESC, product) <= 10
                     OR row_number() OVER (ORDER BY units_sold DESC, product) <= 10
                ORDER BY product
            """),
        }


def customer_summary(first, last, key):
    # Only sales establish membership, recency and invoice frequency. Net
    # spend includes credits from those buyers within the same window.
    db.execute("""
        CREATE OR REPLACE TEMP TABLE buyers AS
        SELECT customer_id,
               least(last_day(CAST(? AS DATE)), DATE '2011-12-09')
                   - max(transaction_date) FILTER (quantity > 0) AS recency,
               count(DISTINCT invoice_no) FILTER (quantity > 0) AS frequency,
               sum(revenue) AS monetary
        FROM sales
        WHERE customer_id IS NOT NULL AND m BETWEEN ? AND ?
        GROUP BY customer_id
        HAVING count(*) FILTER (quantity > 0) > 0
    """, [last + "-01", first, last])
    summary = query("""
        SELECT count(*) AS buyers, countif(frequency >= 2) AS repeat_customers,
               countif(recency >= 90) AS inactive_customers,
               avg(recency) AS customer_recency, avg(frequency) AS purchase_frequency,
               avg(monetary) AS customer_monetary_value
        FROM buyers
    """)[0]
    summary["segments"] = dict(db.execute("""
        SELECT CASE WHEN recency >= 90 THEN 'Inactive'
                    WHEN frequency >= 2 AND monetary >= 1000 THEN 'High value'
                    WHEN frequency >= 2 THEN 'Repeat'
                    ELSE 'One-time' END AS segment, count(*)
        FROM buyers GROUP BY 1 ORDER BY 1
    """).fetchall())
    assert summary["buyers"] == periods[key]["unique_customers"] == sum(summary["segments"].values())

    # A missing prior cohort is different from a measured zero retention rate.
    # Match the same calendar days in the prior year, including the partial
    # final month. Do not count new buyers from 10–31 December 2010.
    prior_first = str(int(first[:4]) - 1) + first[4:]
    prior, retained = (0, 0)
    if prior_first >= "2009-12":
        prior, retained = db.execute("""
            SELECT count(DISTINCT s.customer_id), count(DISTINCT b.customer_id)
            FROM sales s LEFT JOIN buyers b USING (customer_id)
            WHERE s.quantity > 0 AND s.m >= ?
              AND s.transaction_date <=
                  least(last_day(CAST(? AS DATE)), DATE '2011-12-09') - INTERVAL 1 YEAR
        """, [prior_first, last + "-01"]).fetchone()
    summary.update(prior_customers=prior, retained_customers=retained)

    if key in groups:
        # Keep independent top values. No buyer identifiers or linked profiles
        # are needed to demonstrate the distribution of the leading ranks.
        summary["rankings"] = query("""
            SELECT max(recency, 10) AS customer_recency,
                   max(frequency, 10) AS purchase_frequency,
                   max(monetary, 10) AS customer_monetary_value
            FROM buyers
        """)[0]
    return summary


customers = {}
for key in periods:
    if ":" in key:
        first, last = key.split(":")
    elif "-Q" in key and not key.startswith("2009"):
        year, quarter = key.split("-Q")
        first = f"{year}-{int(quarter) * 3 - 2:02}"
        last = f"{year}-{int(quarter) * 3:02}"
    elif len(key) == 7 and "-Q" not in key:
        first = last = key
    else:
        continue
    customers[f"{first}:{last}"] = customer_summary(first, last, key)

annual = customers["2011-01:2011-12"]
assert (annual["buyers"], annual["repeat_customers"]) == (4219, 2717)
assert (annual["prior_customers"], annual["retained_customers"]) == (4199, 2642)

output.parent.mkdir(exist_ok=True, parents=True)
sample = {"periods": periods, "groups": groups, "customers": customers}
output.write_text(json.dumps(sample, default=float, separators=(",", ":")) + "\n", encoding="utf-8")
