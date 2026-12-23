from pathlib import Path

import duckdb

GOLD = Path(__file__).resolve().parent.parent / "data" / "gold"
APPROACHES = GOLD / "approaches_enriched.parquet"
MONTHLY = GOLD / "monthly_summary.parquet"


def gold_is_ready():
    return APPROACHES.exists() and MONTHLY.exists()


def run_query(sql, params=None):
    conn = duckdb.connect()
    conn.execute(f"CREATE VIEW approaches AS SELECT * FROM '{APPROACHES}'")
    conn.execute(f"CREATE VIEW monthly AS SELECT * FROM '{MONTHLY}'")
    result = conn.execute(sql, params or []).fetchall()
    conn.close()
    return result
