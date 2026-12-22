# ADBMS NASA Pipeline PIT

ETL pipeline of asteroids that passed near Earth from January 1, 2024 to December 31, 2025.
NASA JPL API -> bronze -> silver -> gold -> Streamlit. All queries are DuckDB SQL.

## Run

```
pip install -r requirements.txt
python extract/extract.py
python transform/silver.py
python transform/gold.py
streamlit run dashboard/app.py
```

The `data` folder is included, so each part can run alone without running the ones before it.

## Parts

| Part | Folder | Reads | Writes |
|---|---|---|---|
| Member 1: Extract and diagrams | `extract/` | NASA API, old CSV | `data/bronze` |
| Member 2: Transform | `transform/` | `data/bronze` | `data/silver`, `data/gold` |
| Member 3: Dashboard | `dashboard/` | `data/gold` | - |

No folder imports code from another folder. They only share the parquet files,
so tell the others before you rename a column.

The ERD and process diagrams are in `extract/pipeline_diagrams.ipynb`.

## Data sources

| API | What it gives |
|---|---|
| [CAD](https://ssd-api.jpl.nasa.gov/doc/cad.html) | close approaches: date, distance, speed |
| [SBDB Query](https://ssd-api.jpl.nasa.gov/doc/sbdb_query.html) | asteroid details: orbit, brightness, size, hazard |
| [Sentry](https://ssd-api.jpl.nasa.gov/doc/sentry.html) | chance of future impact |
| [SBDB](https://ssd-api.jpl.nasa.gov/doc/sbdb.html) | current name of renamed asteroids |
| `extract/old_asteroid_data.csv` | our old NeoWs data (January to February 2024) |

No API key is needed. Requests are sent one at a time, and downloaded files are not requested again.

## Limits of the data

- Only approaches within 0.5 au (about 75 million km), same as our old data.
- The CAD API does not have every far approach: 70 rows from January to February 2024 are only in our old data.
  March 2024 onwards has no old data to fill this.
- Asteroids first seen in 2024 or later mostly appear only when they pass within 0.2 au (about 30 million km).
  So the miss distance chart drops there, and later months look lower than they should.
  For fair comparisons between months, use approaches closer than 30 million km.
- Most asteroids have no measured size. It is estimated from brightness, so impact energy is a rough worst case.
