"""
MEMBER 1 - EXTRACT
NASA JPL APIs -> data/bronze (raw data, everything is still text)

Run: python extract/extract.py
Files that are already downloaded are skipped. Delete one to download it again.
"""
import json
import os
import tempfile
import time
from pathlib import Path

import duckdb
import requests

HERE = Path(__file__).resolve().parent
BRONZE = HERE.parent / "data" / "bronze"
JPL = "https://ssd-api.jpl.nasa.gov/"

# 2 years only, nothing from 2026
START_DATE = "2024-01-01"
END_DATE = "2025-12-31T23:59:59"

SBDB_FIELDS = ("full_name,pdes,pha,H,diameter,albedo,rot_per,class,e,a,q,i,"
               "per_y,moid,condition_code,first_obs,last_obs")


def get_json(endpoint, params=None):
    """One request at a time. If NASA says slow down (429) or is down (5xx), wait and retry."""
    for attempt in range(5):
        response = requests.get(JPL + endpoint, params=params, timeout=120)
        if response.status_code != 429 and response.status_code < 500:
            response.raise_for_status()
            return response.json()
        wait = 10 * (attempt + 1)
        print(f"  got {response.status_code}, waiting {wait}s")
        time.sleep(wait)
    raise RuntimeError(f"{endpoint} still failing after 5 tries")


def save_bronze(name, rows):
    """Save a list of dicts as parquet, all columns as text."""
    if not rows:
        raise ValueError(f"No rows received for {name}, nothing saved")
    columns = {key: "VARCHAR" for key in rows[0]}

    with tempfile.TemporaryDirectory() as folder:
        temp_file = os.path.join(folder, "rows.json")
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(rows, f)
        duckdb.sql(f"""
            COPY (SELECT * FROM read_json('{temp_file}', columns={columns}))
            TO '{BRONZE / name}.parquet' (FORMAT PARQUET)
        """)
    print(f"  saved {name}: {len(rows)} rows")


def to_dicts(payload):
    """CAD and SBDB send the column names and the values separately."""
    return [dict(zip(payload["fields"], row)) for row in payload["data"]]


def extract_close_approaches():
    # dist-max 0.5 au is the same reach as our old NeoWs data
    payload = get_json("cad.api", {
        "date-min": START_DATE, "date-max": END_DATE,
        "dist-max": "0.5", "fullname": "true",
    })
    save_bronze("close_approaches", to_dicts(payload))


def extract_asteroids():
    payload = get_json("sbdb_query.api", {"fields": SBDB_FIELDS, "sb-group": "neo"})
    save_bronze("asteroids", to_dicts(payload))


def extract_sentry():
    save_bronze("sentry", get_json("sentry.api")["data"])


def extract_old_neows():
    duckdb.sql(f"""
        COPY (SELECT * FROM read_csv('{HERE / "old_asteroid_data.csv"}', all_varchar=true))
        TO '{BRONZE / "old_neows"}.parquet' (FORMAT PARQUET)
    """)
    print("  saved old_neows")


def extract_renamed():
    """Some old asteroids got a new name since then, so ask NASA for the current one."""
    old = duckdb.sql(f"""
        SELECT asteroid_id, name
        FROM '{BRONZE}/old_neows.parquet'
        WHERE COALESCE(NULLIF(regexp_extract(name, '^(\\d+) ', 1), ''), trim(name, '() '))
              NOT IN (SELECT pdes FROM '{BRONZE}/asteroids.parquet')
    """).fetchall()

    rows = []
    for asteroid_id, name in old:
        found = get_json("sbdb.api", {"sstr": asteroid_id}).get("object", {})
        rows.append({"asteroid_id": asteroid_id, "old_name": name, "new_designation": found.get("des")})
        time.sleep(0.5)
    save_bronze("renamed", rows)


if __name__ == "__main__":
    BRONZE.mkdir(parents=True, exist_ok=True)
    steps = [  # renamed is last because it reads the asteroids and old_neows files
        ("close_approaches", extract_close_approaches),
        ("asteroids", extract_asteroids),
        ("sentry", extract_sentry),
        ("old_neows", extract_old_neows),
        ("renamed", extract_renamed),
    ]
    for name, step in steps:
        if (BRONZE / f"{name}.parquet").exists():
            print(f"{name}: already downloaded, skipping")
        else:
            print(f"{name}: downloading")
            step()
