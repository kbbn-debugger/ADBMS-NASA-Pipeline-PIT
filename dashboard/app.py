import streamlit as st
from database import gold_is_ready, run_query

st.set_page_config(page_title="NASA Asteroid Dashboard", layout="wide")
st.title("NASA Near-Earth Asteroids Dashboard")
st.write("Close approaches to Earth from 2024 to 2025. Data from NASA JPL.")

if not gold_is_ready():
    st.warning("No gold data yet. Pull data/gold from GitHub or run: python transform/gold.py")
    st.stop()



# filters side bar
st.sidebar.header("Filters")

hazard_choice = st.sidebar.selectbox("Hazardous?", ["All", "Hazardous only", "Not hazardous"])

classes = dict(run_query("SELECT DISTINCT orbit_class, orbit_class_meaning FROM approaches ORDER BY orbit_class"))
class_choice = st.sidebar.selectbox("Orbit class", ["All"] + list(classes))
if class_choice != "All":
    st.info(f"**{class_choice}:** {classes[class_choice]}")

min_date, max_date = run_query("SELECT MIN(approach_date), MAX(approach_date) FROM approaches")[0]
start_date = st.sidebar.date_input("Start date", min_date, min_value=min_date, max_value=max_date)
end_date = st.sidebar.date_input("End date", max_date, min_value=min_date, max_value=max_date)

where = "WHERE approach_date BETWEEN ? AND ?"
params = [start_date, end_date]

if hazard_choice == "Hazardous only":
    where += " AND is_potentially_hazardous"
elif hazard_choice == "Not hazardous":
    where += " AND NOT is_potentially_hazardous"

if class_choice != "All":
    where += " AND orbit_class = ?"
    params.append(class_choice)



# summary
total, asteroids, hazardous, avg_speed, closest = run_query(f"""
    SELECT
        COUNT(*),
        COUNT(DISTINCT designation),
        COUNT(DISTINCT designation) FILTER (is_potentially_hazardous),
        AVG(relative_velocity_kps),
        MIN(miss_distance_lunar)
    FROM approaches
    {where}
""", params)[0]

if total == 0:
    st.warning("No asteroids found for these filters.")
    st.stop()

col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("Close Approaches", f"{total:,}")
col2.metric("Asteroids", f"{asteroids:,}")
col3.metric("Hazardous", f"{hazardous:,}")
col4.metric("Avg Speed (km/s)", f"{avg_speed:.2f}")
col5.metric("Closest (Moon distances)", f"{closest:.3f}")
st.caption("1 Moon distance = 384,400 km, measured from the center of the Earth.")

st.divider()



def bar(column, title, sql, **options):
    """Bar chart for a query that returns (label, count)."""
    rows = run_query(sql, params)
    column.subheader(title)
    column.bar_chart({"label": [r[0] for r in rows], "count": [r[1] for r in rows]},
                     x="label", y="count", x_label="", **options)


# univariate
st.header("Univariate Analysis")
col1, col2 = st.columns(2)

bar(col1, "Relative Velocity (km/s)", f"""
    SELECT FLOOR(relative_velocity_kps / 2) * 2 AS label, COUNT(*)
    FROM approaches {where} GROUP BY label ORDER BY label
""")
bar(col2, "Miss Distance (million km)", f"""
    SELECT FLOOR(miss_distance_km / 5000000) * 5 AS label, COUNT(*)
    FROM approaches {where} GROUP BY label ORDER BY label
""")
col2.caption("The drop at 30 million km is from the data source, not from space. "
             "NASA lists few far approaches for newly found asteroids.")

col1, col2 = st.columns(2)

bar(col1, "Orbit Class", f"""
    SELECT orbit_class, COUNT(*) AS total
    FROM approaches {where} GROUP BY orbit_class ORDER BY total DESC
""", sort=False)
bar(col2, "Impact Scale (if it hit Earth, worst case)", f"""
    SELECT impact_scale, COUNT(*)
    FROM approaches {where} GROUP BY impact_scale ORDER BY MIN(energy_mt_max)
""", sort=False)

st.divider()



# bivariate
st.header("Bivariate Analysis")

st.subheader("Size vs Velocity")
rows = run_query(f"""
    SELECT log10(diameter_max_m), relative_velocity_kps,
           CASE WHEN is_potentially_hazardous THEN 'Hazardous' ELSE 'Not Hazardous' END
    FROM approaches
    {where} AND diameter_max_m IS NOT NULL
""", params)
st.scatter_chart({
    "size": [r[0] for r in rows],
    "velocity": [r[1] for r in rows],
    "type": [r[2] for r in rows],
}, x="size", y="velocity", color="type",
    x_label="Max diameter, log10 of meters (1 = 10 m, 2 = 100 m, 3 = 1 km)", y_label="Velocity (km/s)")

st.divider()



# monthly (this table is for all asteroids, so the filters do not change it)
st.header("Monthly Summary")
st.caption("All asteroids. The sidebar filters do not apply here. "
           "Later months are missing more far approaches (over 30 million km).")
rows = run_query("SELECT month, approaches, closer_than_moon FROM monthly ORDER BY month")
col1, col2 = st.columns(2)
col1.subheader("Approaches per Month")
col1.line_chart({"month": [r[0] for r in rows], "approaches": [r[1] for r in rows]},
                x="month", y="approaches")
col2.subheader("Closer Than the Moon")
col2.line_chart({"month": [r[0] for r in rows], "closer than the Moon": [r[2] for r in rows]},
                x="month", y="closer than the Moon")

st.divider()



# sentry
st.header("Sentry Risk List")
st.write("Asteroids that NASA cannot fully rule out hitting Earth in the future. "
         "The Palermo scale combines chance and size: below -2 means no likely consequences.")
rows = run_query(f"""
    SELECT full_name, MAX(palermo_scale) AS palermo, MAX(impact_probability),
           MAX(impact_years), MAX(diameter_max_m)
    FROM approaches
    {where} AND impact_probability IS NOT NULL
    GROUP BY designation, full_name
    ORDER BY palermo DESC
    LIMIT 10
""", params)
st.dataframe([{
    "Name": r[0],
    "Palermo Scale": r[1],
    "Chance of Impact": f"1 in {1 / r[2]:,.0f}",
    "Possible Years": r[3],
    "Max Diameter (m)": round(r[4], 1),
} for r in rows], width="stretch")

st.divider()



# search
st.header("Search an Asteroid")
search = st.text_input("Type part of the asteroid name (ex: Apophis, 2024 YR4)")
if search:
    rows = run_query("""
        SELECT full_name, approach_date, is_potentially_hazardous, orbit_class,
               ROUND(diameter_max_m, 1), ROUND(miss_distance_lunar, 2), impact_scale
        FROM approaches
        WHERE contains(lower(full_name), lower(?))
        ORDER BY approach_date
        LIMIT 50
    """, [search])
    st.write(f"Showing {len(rows)} result(s), 50 at most")
    st.dataframe([{
        "Name": r[0],
        "Approach Date": r[1],
        "Hazardous": r[2],
        "Orbit Class": r[3],
        "Max Diameter (m)": r[4],
        "Miss Distance (Moon distances)": r[5],
        "Impact Scale": r[6],
    } for r in rows], width="stretch")
