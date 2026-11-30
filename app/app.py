"""
app.py  |  Apparel sourcing risk dashboard
Run from the project root:  streamlit run app/app.py
"""
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis as an  # noqa: E402

INK, MUTED, ACCENT = "#1f2933", "#6b7280", "#b4472f"
PALETTE = ["#b4472f", "#2f5d62", "#d9a441", "#4a6fa5", "#8a6f9e", "#6b9080", "#c97b84", "#7d7461", "#b8b8b8"]

# Streamlit changed how "stretch to full width" is spelled (1.50+). Support both so the app runs on either.
_VER = tuple(int(x) for x in st.__version__.split(".")[:2] if x.isdigit())
STRETCH = {"width": "stretch"} if _VER >= (1, 50) else {"use_container_width": True}

st.set_page_config(page_title="Who really makes America's clothes?", layout="wide")
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Source+Serif+4:wght@600;700&family=Inter:wght@400;500&display=swap');
html, body, [class*="css"] { font-family: 'Inter', sans-serif; color: #1f2933; }
h1, h2, h3 { font-family: 'Source Serif 4', Georgia, serif !important; letter-spacing: -0.01em; }
h1 { font-size: 2.3rem !important; line-height: 1.15; }
.kicker { text-transform: uppercase; letter-spacing: .12em; font-size: .75rem; color: #b4472f; margin-bottom: .25rem; }
.dek { color: #6b7280; font-size: 1.05rem; max-width: 52rem; }
.takeaway { border-left: 3px solid #b4472f; padding: .15rem 0 .15rem .8rem; margin: .4rem 0 1rem 0; color: #1f2933; }
.small { color: #6b7280; font-size: .85rem; }
</style>""", unsafe_allow_html=True)


@st.cache_data
def load(path: str):
    return an.load_gold(Path(path))


gold_path = st.sidebar.text_input("Gold data folder", str(an.GOLD_DEFAULT))
try:
    G = load(gold_path)
except FileNotFoundError:
    st.error(f"No gold tables found in {gold_path}. Run build_gold.py first.")
    st.stop()
fc, uv, df_ = G["mart_family_country"], G["mart_unit_value"], G["mart_duty_freight"]
years = an.full_years(fc)
fams = an.families(fc)

st.sidebar.header("Explore")
family = st.sidebar.selectbox("Garment family", fams)
y0, y1 = st.sidebar.select_slider("Years", options=years, value=(years[0], years[-1]))
include_partial = st.sidebar.checkbox("Include the partial latest year", value=False,
                                      help="The latest year only runs through the most recent month released.")
top_n = st.sidebar.slider("Suppliers shown", 4, 12, 8)

# ---------- headline ----------
hs = an.headline_stats(fc)
st.markdown('<div class="kicker">US apparel imports, 2013 to now</div>', unsafe_allow_html=True)
st.title(f"China's share of US apparel imports fell from {hs['china_first']:.0%} to {hs['china_last']:.0%}. "
         f"Who filled the gap?")
st.markdown(f'<div class="dek">Official US customs data covering {hs["first_year"]} to {hs["last_year"]}. '
            f'In {hs["last_year"]}, the US imported ${hs["total_usd_last"] / 1e9:,.0f} billion of knitted and woven apparel. '
            f'Largest gainer in share: {hs["top_gainer"]} (+{hs["top_gainer_pp"]:.1f} points). '
            f'Largest loser: {hs["top_loser"]} ({hs["top_loser_pp"]:.1f} points).</div>', unsafe_allow_html=True)
st.write("")

# ---------- 1. who supplies ----------
st.header("1. Who supplies the US")
sw = an.share_wide(fc, family, top_n, include_partial)
sw = sw[(sw.index >= y0) & (sw.index <= y1)]
fig = go.Figure()
for i, col in enumerate(sw.columns):
    fig.add_trace(go.Scatter(x=sw.index, y=sw[col] * 100, name=col, mode="lines", stackgroup="one",
                             line=dict(width=0.5, color="white"), fillcolor=PALETTE[i % len(PALETTE)],
                             hovertemplate="%{y:.1f}%<extra>" + col + "</extra>"))
fig.update_layout(height=430, margin=dict(l=0, r=0, t=10, b=0), yaxis=dict(title="Share of US import value (%)", ticksuffix="%"),
                  xaxis=dict(dtick=1), legend=dict(orientation="h", y=-0.15), plot_bgcolor="white")
st.plotly_chart(fig, **STRETCH)
ch = an.share_change(fc, family, y0, y1)
if len(ch):
    up, dn = ch.iloc[-1], ch.iloc[0]
    st.markdown(f'<div class="takeaway">In <b>{family.lower()}</b>, <b>{ch.index[-1]}</b> gained the most share between {y0} and {y1} '
                f'({up["change_pp"]:+.1f} points); <b>{ch.index[0]}</b> lost the most ({dn["change_pp"]:+.1f} points).</div>',
                unsafe_allow_html=True)

# ---------- 2. concentration ----------
st.header("2. How concentrated is sourcing?")
st.caption("HHI (Herfindahl-Hirschman Index): near 0 means many small suppliers, 10,000 means a single supplier. As a rule of thumb, the 2023 US merger guidelines treat a market above 1,800 as highly concentrated (the 2010 guidelines used 2,500). Applied here to suppliers, not firms.")
hs_ = an.hhi_series(fc, family, include_partial)
hs_ = hs_[(hs_.index >= y0) & (hs_.index <= y1)]
fig2 = px.line(x=hs_.index, y=hs_.values, markers=True, color_discrete_sequence=[ACCENT])
fig2.update_layout(height=320, margin=dict(l=0, r=0, t=10, b=0), yaxis_title="HHI", xaxis_title=None, xaxis=dict(dtick=1), plot_bgcolor="white")
st.plotly_chart(fig2, **STRETCH)
ct = an.concentration_table(fc, y1 if y1 in years else years[-1]).sort_values("hhi", ascending=False)
ct["imports_usd"] = (ct["imports_usd"] / 1e9).round(2)
for c in ("top1_share", "top3_share"):
    ct[c] = (ct[c] * 100).round(1)
ct["hhi"] = ct["hhi"].round(0)
st.dataframe(ct.rename(columns={"family": "Family", "imports_usd": "Imports ($bn)", "hhi": "HHI", "top_supplier": "Top supplier",
                                "top1_share": "Top-1 share %", "top3_share": "Top-3 share %", "suppliers_over_1pct": "Suppliers >1%"}),
             hide_index=True, **STRETCH)

# ---------- 3. price ----------
st.header("3. What do they charge?")
units = sorted(uv.loc[uv["garment_family"] == family, "unit"].unique()) if family not in (an.ALL, an.ALL_INCL) else []
if family in (an.ALL, an.ALL_INCL):
    st.info("Prices are only comparable within a family and unit (dozens, pieces, dozen pairs). Pick a family in the sidebar.")
elif units:
    unit = st.radio("Unit", units, horizontal=True, help="DOZ = dozens, NO = single pieces, DPR = dozen pairs")
    top_c = an.share_wide(fc, family, 5, False).columns.drop("All other", errors="ignore").tolist()
    chosen = st.multiselect("Countries", sorted(uv["country"].unique()), default=["World"] + top_c[:4])
    pv = an.unit_value_series(uv, family, unit, chosen, include_partial)
    pv = pv[(pv.index >= y0) & (pv.index <= y1)]
    fig3 = px.line(pv, markers=True, color_discrete_sequence=PALETTE)
    fig3.update_layout(height=340, margin=dict(l=0, r=0, t=10, b=0), yaxis_title=f"US$ per {unit}", xaxis_title=None,
                       xaxis=dict(dtick=1), legend_title=None, plot_bgcolor="white")
    st.plotly_chart(fig3, **STRETCH)

# ---------- 4. duty and freight ----------
st.header("4. What does it cost to get here?")
yr = st.select_slider("Year", options=years, value=years[-1], key="dfyear")
d = df_[(df_["year"] == yr) & (df_["value_usd"] > 0)]
d = d[d["garment_family"] == family] if family not in (an.ALL, an.ALL_INCL) else d.groupby("country", as_index=False)[
    ["value_usd", "freight_usd", "dutiable_value_usd", "calculated_duty_usd"]].sum()
d = d.assign(freight_pct=d["freight_usd"] / d["value_usd"] * 100, duty_pct=d["calculated_duty_usd"] / d["value_usd"] * 100)
d = d.nlargest(25, "value_usd")
fig4 = px.scatter(d, x="freight_pct", y="duty_pct", size="value_usd", text="country", color_discrete_sequence=[ACCENT])
fig4.update_traces(textposition="top center", marker=dict(opacity=0.75, color=ACCENT))
fig4.update_layout(height=430, margin=dict(l=0, r=0, t=10, b=0), xaxis_title="Freight and insurance, % of import value",
                   yaxis_title="Reported duty, % of import value", plot_bgcolor="white")
st.plotly_chart(fig4, **STRETCH)
st.caption("Top 25 suppliers by value; bubble size = import value. Duty is what US Customs reports as calculated duty, so it may not capture every additional tariff.")

# ---------- 5. scenario ----------
st.header("5. What if a supplier changes?")
if family in (an.ALL, an.ALL_INCL) or not units:
    st.info("Choose a single garment family in the sidebar to use the scenario tool.")
else:
    c1, c2, c3 = st.columns(3)
    cs = an.share_wide(fc, family, 12, False).columns.drop("All other", errors="ignore").tolist()
    frm = c1.selectbox("Current supplier", cs, index=0)
    to = c2.selectbox("Alternative supplier", [c for c in cs if c != frm], index=0)
    sy = c3.select_slider("Based on year", options=years, value=years[-1], key="scyear")
    s1, s2, s3 = st.columns(3)
    t_from = s1.slider(f"Extra tariff on {frm} (points)", 0, 60, 0)
    t_to = s2.slider(f"Extra tariff on {to} (points)", 0, 60, 0)
    fmult = s3.slider("Freight cost multiplier", 0.5, 3.0, 1.0, 0.1)
    res = an.scenario(uv, df_, family, unit, frm, to, sy, t_from, t_to, fmult)
    if res is None:
        st.warning("Not enough data for that combination in the chosen year.")
    else:
        a, b = res["from"], res["to"]
        m1, m2, m3 = st.columns(3)
        m1.metric(f"{frm}: landed cost per {unit}", f"${a['landed']:,.2f}", f"${a['landed'] - a['landed_base']:+.2f} vs. today")
        m2.metric(f"{to}: landed cost per {unit}", f"${b['landed']:,.2f}")
        m3.metric(f"Switching to {to}", f"{res['change_pct']:+.1%}", f"${res['gap_usd']:+.2f} per {unit}", delta_color="inverse")
        st.markdown(f'<div class="small">Landed cost = price × (1 + reported duty share + extra tariff + freight share). '
                    f'{frm}: price ${a["price"]:.2f}, duty {a["duty_pct"]:.1%}, freight {a["freight_pct"]:.1%}. '
                    f'{to}: price ${b["price"]:.2f}, duty {b["duty_pct"]:.1%}, freight {b["freight_pct"]:.1%}. '
                    f'This ignores quality, lead time, minimum orders, and switching costs.</div>', unsafe_allow_html=True)

# ---------- notes ----------
st.divider()
st.subheader("Data and limitations")
st.markdown("""
- **Source:** US Census Bureau International Trade API, imports by 10-digit product and country, annual (December year-to-date). Cross-checked: detail countries add up to Census's own total row in every year.
- **Garment families** group the 10-digit product codes by garment type; the mapping is in `dim_garment_family.csv`. "All apparel" leaves out the **Protective & medical** family (nonwoven, mostly disposable clinical garments), whose 2020 pandemic surge would distort the trends; pick "All apparel incl. protective & medical" to include it.
- **Prices** are import values divided by quantity, shown only within one unit. They are customs values, not retail prices, and they reflect product mix as well as price. A few large rows with implausible prices (mostly pieces reported as dozens) are left out of prices only.
- **Duty** is the calculated duty reported by Customs divided by import value. It is a reported average, not a tariff rate for any one product. The series moves where tariff measures took effect (China in 2019, all major suppliers in 2025), so it appears to include additional tariffs; this was not checked rate by rate.
- **Partial year:** the latest year stops at the most recent release and is left out of trends unless you tick the box.
- Trade data shows where goods were shipped from, not where every input was made. It cannot show brands or factories.
""")
