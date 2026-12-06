from pathlib import Path
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Bookings Dashboard", page_icon="📊", layout="wide")
CSV = Path(__file__).parent / "bookings.csv"


@st.cache_data
def load(src):
    raw = pd.read_csv(src, dtype=str)
    n_raw = len(raw)
    d = raw.copy()
    b = d["booked_at"].str.strip()
    iso = pd.to_datetime(b, format="%Y-%m-%d %H:%M:%S", errors="coerce")
    dmy = pd.to_datetime(b, format="%d/%m/%Y %H:%M", errors="coerce")
    d["booked_at"] = iso.fillna(dmy)
    d["scheduled_for"] = pd.to_datetime(d["scheduled_for"], errors="coerce")
    d["status"] = d["status"].str.strip().str.lower().map(
        {"completed": "Completed", "pending": "Pending", "in progress": "In Progress",
         "cancelled": "Cancelled", "no-show": "No-show"}).fillna("Other")
    d["quoted_price_pkr"] = pd.to_numeric(d["quoted_price_pkr"], errors="coerce")
    bad_price = (d.quoted_price_pkr <= 0) | (d.quoted_price_pkr >= 9_999_999)
    n_bad_price = int(bad_price.sum())
    d.loc[bad_price, "quoted_price_pkr"] = np.nan
    n_dupes = int(d.duplicated("booking_id").sum())
    d = d.drop_duplicates("booking_id")
    d["lead_days"] = (d["scheduled_for"] - d["booked_at"].dt.normalize()).dt.days
    d["month"] = d["booked_at"].dt.to_period("M").dt.to_timestamp()
    q = {"rows_raw": n_raw, "dupes": n_dupes, "bad_price": n_bad_price,
         "bad_dates": int(d["booked_at"].isna().sum()),
         "neg_lead": int((d["lead_days"] < 0).sum()),
         "placeholder": int((d["customer_id"] == "C99999").sum())}
    return d, q


st.title("📊 Bookings Dashboard")
up = st.sidebar.file_uploader("Doosri CSV upload karein (optional)", type="csv")
df, q = load(up if up else CSV)

st.sidebar.header("Filters")
dmin, dmax = df["booked_at"].min().date(), df["booked_at"].max().date()
rng = st.sidebar.date_input("Booking date", (dmin, dmax), min_value=dmin, max_value=dmax)
if len(rng) == 2:
    df = df[(df.booked_at.dt.date >= rng[0]) & (df.booked_at.dt.date <= rng[1])]
for col, label in [("area", "Area"), ("channel", "Channel"), ("status", "Status"), ("service_id", "Service")]:
    opts = sorted(df[col].dropna().unique())
    sel = st.sidebar.multiselect(label, opts)
    if sel:
        df = df[df[col].isin(sel)]

if df.empty:
    st.warning("In filters ke saath koi data nahi mila.")
    st.stop()

tot = len(df)
comp = df[df.status == "Completed"]
pct = lambda s: f"{(df.status == s).mean():.1%}"
k = st.columns(6)
k[0].metric("Total bookings", f"{tot:,}")
k[1].metric("Completed", pct("Completed"))
k[2].metric("Cancelled", pct("Cancelled"))
k[3].metric("No-show", pct("No-show"))
k[4].metric("Revenue (completed)", f"PKR {comp.quoted_price_pkr.sum():,.0f}")
k[5].metric("Avg price", f"PKR {df.quoted_price_pkr.mean():,.0f}")

t1, t2, t3, t4 = st.tabs(["Overview", "Area & Channel", "Services & Providers", "Data & Quality"])

with t1:
    c1, c2 = st.columns([2, 1])
    m = df.groupby(["month", "status"]).size().reset_index(name="bookings")
    c1.plotly_chart(px.bar(m, x="month", y="bookings", color="status", title="Bookings per month"),
                    width="stretch")
    s = df.status.value_counts().reset_index()
    c2.plotly_chart(px.pie(s, names="status", values="count", hole=.45, title="Status mix"),
                    width="stretch")
    lead = df[(df.lead_days >= 0) & (df.lead_days < 60)]
    st.plotly_chart(px.histogram(lead, x="lead_days", nbins=40,
                                 title="Lead time (scheduled_for − booked_at, din)"),
                    width="stretch")

with t2:
    c1, c2 = st.columns(2)
    a = df.groupby("area").agg(bookings=("booking_id", "size"),
                               revenue=("quoted_price_pkr", lambda x: x[df.loc[x.index, "status"] == "Completed"].sum())
                               ).sort_values("bookings")
    c1.plotly_chart(px.bar(a, x="bookings", y=a.index, orientation="h", title="Bookings by area"),
                    width="stretch")
    c2.plotly_chart(px.bar(a.sort_values("revenue"), x="revenue", y=a.sort_values("revenue").index,
                           orientation="h", title="Completed revenue by area (PKR)"),
                    width="stretch")
    ch = df.groupby(["channel", "status"]).size().reset_index(name="bookings")
    st.plotly_chart(px.bar(ch, x="channel", y="bookings", color="status", barmode="group",
                           title="Channel × status"), width="stretch")
    heat = df.pivot_table(index="area", columns="status", values="booking_id", aggfunc="count", fill_value=0)
    heat = heat.div(heat.sum(axis=1), axis=0)
    st.plotly_chart(px.imshow(heat, text_auto=".0%", aspect="auto", title="Status share per area"),
                    width="stretch")

with t3:
    c1, c2 = st.columns(2)
    sv = df.groupby("service_id").agg(bookings=("booking_id", "size"),
                                      avg_price=("quoted_price_pkr", "mean")).reset_index()
    c1.plotly_chart(px.bar(sv.sort_values("bookings"), x="bookings", y="service_id", orientation="h",
                           title="Bookings by service"), width="stretch")
    c2.plotly_chart(px.box(df, x="service_id", y="quoted_price_pkr", title="Price spread by service"),
                    width="stretch")
    pv = df.groupby("provider_id").agg(
        bookings=("booking_id", "size"),
        completion=("status", lambda s: (s == "Completed").mean()),
        cancel_noshow=("status", lambda s: s.isin(["Cancelled", "No-show"]).mean()),
        revenue=("quoted_price_pkr", "sum")).reset_index()
    mn = st.slider("Provider ke minimum bookings", 1, 50, 10)
    st.subheader("Provider leaderboard")
    st.dataframe(pv[pv.bookings >= mn].sort_values("completion", ascending=False),
                 width="stretch", hide_index=True,
                 column_config={"completion": st.column_config.ProgressColumn("completion", format="%.0f%%", min_value=0, max_value=1),
                                "cancel_noshow": st.column_config.NumberColumn(format="%.1f%%")})

with t4:
    st.subheader("Data cleaning report")
    st.markdown(f"""
- Raw rows: **{q['rows_raw']:,}**, duplicate booking_id hataye: **{q['dupes']}**
- Mixed date formats (ISO aur dd/mm/yyyy) parse kiye; unparsable dates: **{q['bad_dates']}**
- Status ka case normalise kiya (`completed` → `Completed` etc.)
- Invalid prices (≤0 ya 9,999,999 sentinel) → blank: **{q['bad_price']}** (averages/revenue mein shamil nahi)
- Scheduled date booking se pehle wali rows: **{q['neg_lead']}**
- Placeholder customer `C99999` ki rows: **{q['placeholder']}**
""")
    st.dataframe(df, width="stretch", hide_index=True)
    st.download_button("Filtered data CSV download", df.to_csv(index=False).encode(),
                       "bookings_filtered.csv", "text/csv")
