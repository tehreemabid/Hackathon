from pathlib import Path
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Bookings, Payments & Customers", page_icon="📊", layout="wide")
HERE = Path(__file__).parent


@st.cache_data
def load_bookings(src):
    d = pd.read_csv(src, dtype=str)
    b = d["booked_at"].str.strip()
    iso = pd.to_datetime(b, format="%Y-%m-%d %H:%M:%S", errors="coerce")
    dmy = pd.to_datetime(b, format="%d/%m/%Y %H:%M", errors="coerce")
    d["booked_at"] = iso.fillna(dmy)
    d["scheduled_for"] = pd.to_datetime(d["scheduled_for"], errors="coerce")
    d["status"] = d["status"].str.strip().str.lower().map(
        {"completed": "Completed", "pending": "Pending", "in progress": "In Progress",
         "cancelled": "Cancelled", "no-show": "No-show"}).fillna("Other")
    d["quoted_price_pkr"] = pd.to_numeric(d["quoted_price_pkr"], errors="coerce")
    bad = (d.quoted_price_pkr <= 0) | (d.quoted_price_pkr >= 9_999_999)
    n_bad = int(bad.sum())
    d.loc[bad, "quoted_price_pkr"] = np.nan
    n_dupes = int(d.duplicated("booking_id").sum())
    d = d.drop_duplicates("booking_id")
    d["month"] = d["booked_at"].dt.to_period("M").dt.to_timestamp()
    return d, {"dupes": n_dupes, "bad_price": n_bad}


@st.cache_data
def load_payments(src):
    d = pd.read_csv(src, dtype=str)
    n_text = int((~d["amount_pkr"].str.match(r"^\d+(\.\d+)?$")).sum())
    d["amount_pkr"] = pd.to_numeric(d["amount_pkr"].str.replace(r"[^\d.\-]", "", regex=True), errors="coerce")
    d["paid_at"] = pd.to_datetime(d["paid_at"], errors="coerce")
    m = d["method"].str.strip().str.lower().str.replace(" ", "")
    d["method"] = m.map({"jazzcash": "JazzCash", "easypaisa": "Easypaisa", "card": "Card",
                         "cashonservice": "Cash on Service", "raast": "Raast",
                         "sahulatwallet": "Sahulat Wallet"}).fillna(d["method"])
    d["is_flagged_fraud"] = d["is_flagged_fraud"].astype(int)
    d["month"] = d["paid_at"].dt.to_period("M").dt.to_timestamp()
    return d, {"text_amounts": n_text}


@st.cache_data
def load_customers(src):
    d = pd.read_csv(src, dtype=str)
    n_dupes = int(d.duplicated("customer_id").sum())
    d = d.drop_duplicates("customer_id")
    d["city"] = d["city"].replace({"KHI": "Karachi"})
    d["area"] = d["area"].str.replace(" ", "-").str.title().replace({"Fb-Area": "Fb Area", "Dha": "Dha", "Pechs": "Pechs"})
    d["signup_date"] = pd.to_datetime(d["signup_date"], errors="coerce")
    d["signup_month"] = d["signup_date"].dt.to_period("M").dt.to_timestamp()
    return d, {"dupes": n_dupes}


st.title("📊 Bookings, Payments & Customers")

st.sidebar.header("Data files")
ub = st.sidebar.file_uploader("Bookings CSV (optional)", type="csv")
up = st.sidebar.file_uploader("Payments CSV (optional)", type="csv")
uc = st.sidebar.file_uploader("Customers CSV (optional)", type="csv")
bk, qb = load_bookings(ub if ub else HERE / "bookings.csv")
pay, qp = load_payments(up if up else HERE / "payments.csv")
cu, qc = load_customers(uc if uc else HERE / "customers.csv")

st.sidebar.header("Filters")
dmin, dmax = bk["booked_at"].min().date(), bk["booked_at"].max().date()
rng = st.sidebar.date_input("Booking date", (dmin, dmax), min_value=dmin, max_value=dmax)
if len(rng) == 2:
    bk = bk[(bk.booked_at.dt.date >= rng[0]) & (bk.booked_at.dt.date <= rng[1])]
for col, label in [("area", "Area"), ("channel", "Channel"), ("status", "Status")]:
    sel = st.sidebar.multiselect(label, sorted(bk[col].dropna().unique()))
    if sel:
        bk = bk[bk[col].isin(sel)]
methods = st.sidebar.multiselect("Payment method", sorted(pay["method"].unique()))
if methods:
    pay = pay[pay["method"].isin(methods)]

# Payments restricted to the filtered bookings for the joined views
pay_b = pay.merge(bk, on="booking_id", how="inner")
bk_c = bk.merge(cu, on="customer_id", how="left", suffixes=("", "_cust"))

if bk.empty:
    st.warning("No data matches these filters.")
    st.stop()

k = st.columns(6)
k[0].metric("Bookings", f"{len(bk):,}")
k[1].metric("Completed rate", f"{(bk.status == 'Completed').mean():.1%}")
k[2].metric("Payments (matched)", f"{len(pay_b):,}")
k[3].metric("Collected (PKR)", f"{pay_b.amount_pkr.sum():,.0f}")
k[4].metric("Flagged fraud", f"{int(pay_b.is_flagged_fraud.sum()):,}")
k[5].metric("Customers", f"{len(cu):,}")

t1, t2, t3, t4, t5 = st.tabs(["Bookings", "Payments", "Customers", "Combined", "Data & Quality"])

with t1:
    c1, c2 = st.columns([2, 1])
    m = bk.groupby(["month", "status"]).size().reset_index(name="bookings")
    c1.plotly_chart(px.bar(m, x="month", y="bookings", color="status", title="Bookings per month"), width="stretch")
    s = bk.status.value_counts().reset_index()
    c2.plotly_chart(px.pie(s, names="status", values="count", hole=.45, title="Status mix"), width="stretch")
    c1, c2 = st.columns(2)
    a = bk.area.value_counts().sort_values().reset_index()
    c1.plotly_chart(px.bar(a, x="count", y="area", orientation="h", title="Bookings by area"), width="stretch")
    ch = bk.groupby(["channel", "status"]).size().reset_index(name="bookings")
    c2.plotly_chart(px.bar(ch, x="channel", y="bookings", color="status", barmode="group",
                           title="Channel by status"), width="stretch")

with t2:
    c1, c2 = st.columns(2)
    me = pay.groupby("method").agg(payments=("payment_id", "size"), amount=("amount_pkr", "sum"),
                                   fraud=("is_flagged_fraud", "sum")).reset_index()
    c1.plotly_chart(px.bar(me.sort_values("amount"), x="amount", y="method", orientation="h",
                           title="Amount collected by method (PKR)"), width="stretch")
    c2.plotly_chart(px.bar(me.assign(fraud_rate=me.fraud / me.payments).sort_values("fraud_rate"),
                           x="fraud_rate", y="method", orientation="h",
                           title="Fraud flag rate by method"), width="stretch")
    pm = pay.groupby("month").agg(amount=("amount_pkr", "sum")).reset_index()
    st.plotly_chart(px.line(pm, x="month", y="amount", markers=True, title="Amount collected per month (PKR)"),
                    width="stretch")
    st.plotly_chart(px.histogram(pay[pay.amount_pkr < pay.amount_pkr.quantile(.99)], x="amount_pkr", nbins=50,
                                 title="Payment amount distribution (below 99th percentile)"), width="stretch")
    st.subheader("Flagged payments")
    st.dataframe(pay[pay.is_flagged_fraud == 1].sort_values("amount_pkr", ascending=False),
                 width="stretch", hide_index=True)

with t3:
    c1, c2 = st.columns(2)
    c1.plotly_chart(px.pie(cu, names="preferred_language", hole=.45, title="Preferred language"), width="stretch")
    c2.plotly_chart(px.pie(cu, names="gender", hole=.45, title="Gender"), width="stretch")
    c1, c2 = st.columns(2)
    ca = cu.area.value_counts().sort_values().reset_index()
    c1.plotly_chart(px.bar(ca, x="count", y="area", orientation="h", title="Customers by area"), width="stretch")
    sg = cu.groupby("signup_month").size().reset_index(name="signups")
    c2.plotly_chart(px.line(sg, x="signup_month", y="signups", markers=True, title="Signups per month"),
                    width="stretch")
    top = bk.groupby("customer_id").agg(bookings=("booking_id", "size"),
                                        completed=("status", lambda s: (s == "Completed").sum())).reset_index()
    top = top.merge(cu[["customer_id", "full_name", "area", "preferred_language"]], on="customer_id", how="left")
    st.subheader("Most active customers")
    st.dataframe(top.sort_values("bookings", ascending=False).head(25), width="stretch", hide_index=True)

with t4:
    c1, c2 = st.columns(2)
    x = pay_b.groupby("channel").agg(amount=("amount_pkr", "sum")).reset_index()
    c1.plotly_chart(px.bar(x, x="channel", y="amount", title="Collected by booking channel (PKR)"), width="stretch")
    x = pay_b.groupby(["status", "method"]).size().reset_index(name="payments")
    c2.plotly_chart(px.bar(x, x="status", y="payments", color="method",
                           title="Payments by booking status and method"), width="stretch")
    c1, c2 = st.columns(2)
    x = bk_c.dropna(subset=["preferred_language"]).groupby(["preferred_language", "channel"]).size().reset_index(name="bookings")
    c1.plotly_chart(px.bar(x, x="preferred_language", y="bookings", color="channel", barmode="group",
                           title="Channel by customer language"), width="stretch")
    x = bk_c.dropna(subset=["gender"]).groupby(["gender", "status"]).size().reset_index(name="bookings")
    c2.plotly_chart(px.bar(x, x="gender", y="bookings", color="status", barmode="group",
                           title="Booking status by customer gender"), width="stretch")
    pq = pay_b.dropna(subset=["quoted_price_pkr"])
    pq = pq.assign(diff=pq.amount_pkr - pq.quoted_price_pkr)
    st.plotly_chart(px.histogram(pq[pq["diff"].abs() < 5000], x="diff", nbins=50,
                                 title="Paid amount minus quoted price (PKR)"), width="stretch")

with t5:
    st.subheader("Data quality report")
    st.markdown(f"""
**Bookings**
- Duplicate booking_id rows removed: **{qb['dupes']}**
- Invalid prices (zero, negative or 9,999,999 placeholder) blanked: **{qb['bad_price']}**
- Mixed date formats (ISO and dd/mm/yyyy) parsed; status casing normalised

**Payments**
- Amounts written as text such as "1570 PKR" converted to numbers: **{qp['text_amounts']}**
- Method spellings unified (for example "jazz cash" to "JazzCash")
- Payments whose booking_id is not in the bookings file: **{int((~pay.booking_id.isin(bk.booking_id)).sum())}** (excluded from combined views)

**Customers**
- Duplicate customer_id rows removed: **{qc['dupes']}**
- City "KHI" unified to "Karachi"; area spelling variants unified
- Bookings whose customer_id is not in the customers file: **{int((~bk.customer_id.isin(cu.customer_id)).sum())}** (includes the placeholder C99999)
""")
    which = st.radio("Table", ["Bookings", "Payments", "Customers"], horizontal=True)
    tbl = {"Bookings": bk, "Payments": pay, "Customers": cu}[which]
    st.dataframe(tbl, width="stretch", hide_index=True)
    st.download_button(f"Download {which} (CSV)", tbl.to_csv(index=False).encode(),
                       f"{which.lower()}_filtered.csv", "text/csv")
