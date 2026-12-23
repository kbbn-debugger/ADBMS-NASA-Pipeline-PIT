import sys
from pathlib import Path

import duckdb

DATA = Path(__file__).resolve().parent.parent / "data"
SILVER = DATA / "silver"
GOLD = DATA / "gold"

for name in ["asteroids", "close_approaches", "sentry_risks", "orbit_classes"]:
    if not (SILVER / f"{name}.parquet").exists():
        sys.exit(f"Missing data/silver/{name}.parquet. Pull it from GitHub or run: python transform/silver.py")

conn = duckdb.connect()

# Size: use the measured one if NASA has it. If not, estimate from brightness:
#   diameter (m) = 1329000 / sqrt(albedo) * 10^(-H / 5)
#   albedo 0.25 (shiny) gives the smallest size, 0.05 (dark) gives the biggest. NeoWs does the same.
# Energy: same formula as our Final Eda (worst case, density 2000 kg/m3, 1 megaton = 4.184e15 J)
conn.execute(f"""
    CREATE TABLE approaches_enriched AS
    WITH sized AS (
        SELECT
            *,
            COALESCE(diameter_km * 1000, 1329000 / sqrt(0.25) * pow(10, -absolute_magnitude / 5)) AS diameter_min_m,
            COALESCE(diameter_km * 1000, 1329000 / sqrt(0.05) * pow(10, -absolute_magnitude / 5)) AS diameter_max_m
        FROM '{SILVER}/asteroids.parquet'
    ),
    joined AS (
        SELECT
            c.designation,
            s.full_name,
            c.approach_date,
            c.approach_time,
            c.miss_distance_km,
            c.miss_distance_km / 384400 AS miss_distance_lunar,
            c.relative_velocity_kps,
            s.is_potentially_hazardous,
            COALESCE(o.class_name, 'Unknown') AS orbit_class,
            COALESCE(o.description, 'No orbit information from NASA') AS orbit_class_meaning,
            s.absolute_magnitude,
            s.diameter_min_m,
            s.diameter_max_m,
            s.diameter_km IS NOT NULL AS is_size_measured,
            0.5 * (4.0 / 3.0 * pi() * pow(s.diameter_max_m / 2, 3) * 2000)
                * pow(c.relative_velocity_kps * 1000, 2) / 4.184e15 AS energy_mt_max,
            s.moid_au,
            s.first_observed,
            r.impact_probability,
            r.palermo_scale,
            r.impact_years,
            c.source
        FROM '{SILVER}/close_approaches.parquet' c
        JOIN sized s USING (designation)
        LEFT JOIN '{SILVER}/orbit_classes.parquet' o USING (class_code)
        LEFT JOIN '{SILVER}/sentry_risks.parquet' r USING (designation)
    )
    SELECT
        *,
        CASE
            WHEN energy_mt_max IS NULL THEN 'Unknown'
            WHEN energy_mt_max <= 0.000001 THEN 'Fireball'
            WHEN energy_mt_max <= 0.015 THEN 'Hiroshima Scale'
            WHEN energy_mt_max <= 10 THEN 'City Killer (Tunguska)'
            WHEN energy_mt_max <= 50 THEN 'Tsar Bomba'
            ELSE 'Civilization Threat'
        END AS impact_scale
    FROM joined
""")

conn.execute("""
    CREATE TABLE monthly_summary AS
    SELECT
        CAST(date_trunc('month', approach_date) AS DATE) AS month,
        COUNT(*) AS approaches,
        COUNT(*) FILTER (is_potentially_hazardous) AS hazardous_approaches,
        COUNT(*) FILTER (miss_distance_lunar < 1) AS closer_than_moon,
        MIN(miss_distance_lunar) AS closest_lunar,
        AVG(relative_velocity_kps) AS avg_velocity_kps
    FROM approaches_enriched
    GROUP BY month
""")

# joins must not add or lose any approach
silver_count = conn.execute(f"SELECT COUNT(*) FROM '{SILVER}/close_approaches.parquet'").fetchone()[0]
gold_count = conn.execute("SELECT COUNT(*) FROM approaches_enriched").fetchone()[0]
assert silver_count == gold_count, f"silver has {silver_count} approaches but gold has {gold_count}"

GOLD.mkdir(parents=True, exist_ok=True)
for table in ["approaches_enriched", "monthly_summary"]:
    conn.execute(f"COPY (SELECT * FROM {table} ORDER BY ALL) TO '{GOLD / table}.parquet' (FORMAT PARQUET)")
    print(table, conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], "rows")
