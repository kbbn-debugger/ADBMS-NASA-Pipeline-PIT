import sys
from pathlib import Path

import duckdb

DATA = Path(__file__).resolve().parent.parent / "data"
BRONZE = DATA / "bronze"
SILVER = DATA / "silver"

for name in ["asteroids", "close_approaches", "sentry", "old_neows", "renamed"]:
    if not (BRONZE / f"{name}.parquet").exists():
        sys.exit(f"Missing data/bronze/{name}.parquet. Pull it from GitHub or run: python extract/extract.py")

conn = duckdb.connect()

conn.execute("""
    CREATE TABLE orbit_classes (
        class_code VARCHAR PRIMARY KEY,
        class_name VARCHAR NOT NULL,
        description VARCHAR NOT NULL
    );

    CREATE TABLE asteroids (
        designation VARCHAR PRIMARY KEY,
        full_name VARCHAR NOT NULL,
        class_code VARCHAR REFERENCES orbit_classes (class_code),
        is_potentially_hazardous BOOLEAN,
        absolute_magnitude DOUBLE,
        diameter_km DOUBLE,
        albedo DOUBLE,
        rotation_hours DOUBLE,
        eccentricity DOUBLE,
        semi_major_axis_au DOUBLE,
        perihelion_au DOUBLE,
        inclination_deg DOUBLE,
        period_years DOUBLE,
        moid_au DOUBLE,
        orbit_uncertainty INTEGER,
        first_observed DATE
    );

    CREATE TABLE close_approaches (
        designation VARCHAR REFERENCES asteroids (designation),
        approach_date DATE CHECK (approach_date BETWEEN '2024-01-01' AND '2025-12-31'),
        approach_time TIMESTAMP,
        miss_distance_km DOUBLE NOT NULL CHECK (miss_distance_km > 0),
        relative_velocity_kps DOUBLE NOT NULL CHECK (relative_velocity_kps > 0),
        source VARCHAR NOT NULL,
        PRIMARY KEY (designation, approach_date)
    );

    CREATE TABLE sentry_risks (
        designation VARCHAR PRIMARY KEY REFERENCES asteroids (designation),
        impact_probability DOUBLE,
        palermo_scale DOUBLE,
        torino_scale INTEGER,
        possible_impacts INTEGER,
        impact_years VARCHAR
    );
""")

conn.execute("""
    INSERT INTO orbit_classes VALUES
        ('APO', 'Apollo', 'Crosses Earth orbit, year longer than Earth'),
        ('ATE', 'Aten', 'Crosses Earth orbit, year shorter than Earth'),
        ('AMO', 'Amor', 'Comes near Earth orbit from outside, does not cross it'),
        ('IEO', 'Atira', 'Always stays inside Earth orbit'),
        ('JFc', 'Jupiter-family comet', 'A comet, not an asteroid')
""")

conn.execute(f"""
    CREATE TEMP TABLE old_rows AS
    SELECT DISTINCT ON (designation, approach_date)
        COALESCE(
            r.new_designation,
            NULLIF(regexp_extract(o.name, '^(\\d+) ', 1), ''),
            trim(o.name, '() ')
        ) AS designation,
        o.name,
        CAST(o.close_approach_date AS DATE) AS approach_date,
        CAST(o.is_potentially_hazardous AS BOOLEAN) AS is_potentially_hazardous,
        CAST(o.absolute_magnitude AS DOUBLE) AS absolute_magnitude,
        CAST(o.miss_distance_km AS DOUBLE) AS miss_distance_km,
        CAST(o.relative_velocity_kps AS DOUBLE) AS relative_velocity_kps
    FROM '{BRONZE}/old_neows.parquet' o
    LEFT JOIN '{BRONZE}/renamed.parquet' r USING (asteroid_id)
    ORDER BY designation, approach_date, o.asteroid_id
""")

# 1 au = 149,597,870.7 km
conn.execute(f"""
    CREATE TEMP TABLE new_rows AS
    SELECT
        des AS designation,
        strptime(cd, '%Y-%b-%d %H:%M') AS approach_time,
        CAST(dist AS DOUBLE) * 149597870.7 AS miss_distance_km,
        CAST(v_rel AS DOUBLE) AS relative_velocity_kps
    FROM '{BRONZE}/close_approaches.parquet'
""")

# only asteroids that passed near Earth in our 2 years
conn.execute(f"""
    INSERT INTO asteroids
    SELECT
        pdes, trim(full_name), class, pha = 'Y',
        CAST(H AS DOUBLE), CAST(diameter AS DOUBLE), CAST(albedo AS DOUBLE), CAST(rot_per AS DOUBLE),
        CAST(e AS DOUBLE), CAST(a AS DOUBLE), CAST(q AS DOUBLE), CAST(i AS DOUBLE),
        CAST(per_y AS DOUBLE), CAST(moid AS DOUBLE), CAST(condition_code AS INTEGER),
        CAST(first_obs AS DATE)
    FROM '{BRONZE}/asteroids.parquet'
    WHERE pdes IN (SELECT designation FROM new_rows UNION SELECT designation FROM old_rows)
""")

# keeping asteroids that are not in the new API
conn.execute("""
    INSERT INTO asteroids (designation, full_name, is_potentially_hazardous, absolute_magnitude)
    SELECT DISTINCT ON (designation) designation, name, is_potentially_hazardous, absolute_magnitude
    FROM old_rows
    WHERE designation NOT IN (SELECT designation FROM asteroids)
""")

conn.execute("""
    INSERT INTO close_approaches
    SELECT designation, CAST(approach_time AS DATE), approach_time,
           miss_distance_km, relative_velocity_kps, 'JPL CAD'
    FROM new_rows
""")

# add the old rows that the new API does not have (1 day apart = same approach)
conn.execute("""
    INSERT INTO close_approaches
    SELECT designation, approach_date, NULL, miss_distance_km, relative_velocity_kps, 'Old NeoWs'
    FROM old_rows o
    WHERE NOT EXISTS (
        SELECT 1 FROM new_rows n
        WHERE n.designation = o.designation
          AND abs(date_diff('day', CAST(n.approach_time AS DATE), o.approach_date)) <= 1
    )
""")

conn.execute(f"""
    INSERT INTO sentry_risks
    SELECT des, CAST(ip AS DOUBLE), CAST(ps_cum AS DOUBLE), CAST(ts_max AS INTEGER),
           CAST(n_imp AS INTEGER), "range"
    FROM '{BRONZE}/sentry.parquet'
    WHERE des IN (SELECT designation FROM asteroids)
""")

SILVER.mkdir(parents=True, exist_ok=True)
for table in ["orbit_classes", "asteroids", "close_approaches", "sentry_risks"]:
    conn.execute(f"COPY (SELECT * FROM {table} ORDER BY ALL) TO '{SILVER / table}.parquet' (FORMAT PARQUET)")
    print(table, conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], "rows")
