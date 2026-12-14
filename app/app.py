"""
Who really makes America's clothes?
An editorial dashboard on US apparel imports. Run from the project root:

    python -m streamlit run app/app.py

Reads the gold tables built by build_gold.py (folder: data/gold, or set GOLD_DIR).
"""
import os
import sys
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis as an  # noqa: E402

# ---------------------------------------------------------------- design tokens
from theme import (PAPER, INK, MUTED, GRID, MADDER, INDIGO, OCHRE, SAGE, PLUM, TEAL, STONE,  # noqa: E402
                   COUNTRY_COLORS, FALLBACK)
EVENT_TOP = 72          # px of space above a plot whose events are labelled in two lines
EVENTS = [(2018.55, 2019.45, "2018-19<br>tariffs"), (2019.6, 2020.4, "2020<br>pandemic"), (2024.55, 2025.45, "2025<br>tariffs")]
STRETCH = {"width": "stretch"} if tuple(int(x) for x in st.__version__.split(".")[:2] if x.isdigit()) >= (1, 50) else {"use_container_width": True}


def color_for(name: str, i: int = 0) -> str:
    return COUNTRY_COLORS.get(name, FALLBACK[i % len(FALLBACK)])


def style(fig: go.Figure, height: int = 380, right: int = 110, legend=False, top=None) -> go.Figure:
    """legend: False, True/"top" (above the plot) or "bottom" (use when event labels sit above the plot).
    top: top margin in px; charts with two-line event labels pass EVENT_TOP so the labels are not clipped."""
    pos = dict(orientation="h", y=1.02, x=0, yanchor="bottom") if legend in (True, "top") else dict(orientation="h", y=-0.22, x=0, yanchor="top")
    default_top = 52 if legend in (True, "top") else 24
    fig.update_layout(height=height, margin=dict(l=14, r=right, t=top or default_top, b=60 if legend == "bottom" else 0),
                      paper_bgcolor=PAPER, plot_bgcolor=PAPER,
                      font=dict(family="DM Sans, sans-serif", size=14, color=INK), showlegend=bool(legend),
                      legend=dict(font=dict(color=INK), **pos),
                      hoverlabel=dict(bgcolor=INK, font=dict(color=PAPER, family="DM Sans, sans-serif")))
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor=INK, ticks="outside", tickcolor=INK, tickfont=dict(color=MUTED))
    fig.update_yaxes(gridcolor=GRID, zeroline=False, showline=False, tickfont=dict(color=MUTED))
    return fig


def spread(ys: dict, gap: float) -> dict:
    """Nudge end-of-line labels upward so they never overlap."""
    out, last = {}, None
    for k, v in sorted(ys.items(), key=lambda kv: kv[1]):
        y = v if last is None or v - last >= gap else last + gap
        out[k] = y
        last = y
    return out


def fmt_pct(v: float) -> str:
    return f"{v:.1f}%" if v < 10 else f"{v:.0f}%"


def mark_events(fig: go.Figure, lo: int, hi: int) -> None:
    for x0, x1, label in EVENTS:
        if x0 >= lo - 0.5 and x1 <= hi + 0.5:
            fig.add_vrect(x0=x0, x1=x1, fillcolor=INK, opacity=0.06, line_width=0, layer="below")
            fig.add_annotation(x=(x0 + x1) / 2, y=1.0, yref="paper", text=label, showarrow=False, yanchor="bottom",
                               align="center", font=dict(size=11, color=MUTED))


def line_chart(wide, fmt, suffix, y_title, height=400, events=True, right=130, highlight=("China",), min_gap=None, ytick_prefix="", hover_fmt=None):
    fig = go.Figure()
    last_x = wide.index.max()
    ends = {c: float(wide[c].iloc[-1]) for c in wide.columns}
    span = (wide.max().max() - min(0, wide.min().min())) or 1
    labels = spread(ends, min_gap or span * 0.055)
    for i, c in enumerate(wide.columns):
        col = color_for(c, i)
        fig.add_trace(go.Scatter(x=wide.index, y=wide[c], mode="lines", name=c, line=dict(color=col, width=4 if c in highlight else 2.4),
                                 hovertemplate=f"%{{x}}: {ytick_prefix}%{{y:{hover_fmt or fmt}}}{suffix}<extra>{c}</extra>"))
        fig.add_trace(go.Scatter(x=[last_x], y=[ends[c]], mode="markers", marker=dict(color=col, size=9), hoverinfo="skip", showlegend=False))
        fig.add_annotation(x=last_x, y=labels[c], xshift=12, text=f"<b>{c}</b>  {ytick_prefix}{ends[c]:{fmt}}{suffix}", showarrow=False,
                           xanchor="left", font=dict(color=col, size=13))
    fig.update_yaxes(title_text=y_title, ticksuffix=suffix, tickprefix=ytick_prefix, title_font=dict(color=MUTED, size=12))
    fig.update_xaxes(dtick=1, range=[wide.index.min() - 0.3, last_x + 0.15])
    if events:
        mark_events(fig, int(wide.index.min()), int(last_x))
    return style(fig, height + (EVENT_TOP - 24 if events else 0), right, top=EVENT_TOP if events else None)


def dumbbell(df, start_label, end_label, end_color, suffix="%", height=None, xtitle=""):
    """df: index = names, columns start, end. Hollow dot = start, solid dot = end."""
    names = df.index.tolist()
    fig = go.Figure()
    for n, r in df.iterrows():
        fig.add_trace(go.Scatter(x=[r["start"], r["end"]], y=[n, n], mode="lines", line=dict(color="#C9BFA6", width=5),
                                 hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(x=df["start"], y=names, mode="markers", name=str(start_label),
                             marker=dict(size=12, color=PAPER, line=dict(color=STONE, width=2.5)),
                             hovertemplate="%{y}: %{x:.1f}" + suffix + f"<extra>{start_label}</extra>"))
    pos = ["middle left" if e < s else "middle right" for s, e in zip(df["start"], df["end"])]
    fig.add_trace(go.Scatter(x=df["end"], y=names, mode="markers+text", name=str(end_label), text=[fmt_pct(v) if suffix == "%" else f"{v:.1f}" for v in df["end"]],
                             textposition=pos, textfont=dict(color=INK, size=13), marker=dict(size=14, color=end_color),
                             hovertemplate="%{y}: %{x:.1f}" + suffix + f"<extra>{end_label}</extra>"))
    fig.update_yaxes(range=[len(names) - 0.4, -0.6], gridcolor=GRID, tickfont=dict(color=INK, size=13), automargin=True)
    fig.update_xaxes(ticksuffix=suffix, title_text=xtitle, title_font=dict(color=MUTED, size=12), rangemode="tozero")
    return style(fig, height or 100 + 40 * len(names), right=30, legend=True)


# ---------------------------------------------------------------- page setup
st.set_page_config(page_title="Who really makes America's clothes?", layout="wide", initial_sidebar_state="collapsed")
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=DM+Sans:wght@400;500;700&display=swap');
html, body, [class*="css"], .stApp { font-family: 'DM Sans', sans-serif; color: #1B1B1B; }
[data-testid="stSidebar"], [data-testid="collapsedControl"], [data-testid="stSidebarCollapsedControl"] { display: none; }
.block-container { max-width: 1080px; padding-top: 3rem; padding-bottom: 5rem; }
h1, h2, h3 { font-family: 'Fraunces', Georgia, serif !important; color: #1B1B1B !important; letter-spacing: -0.015em; }
h2 { font-size: 1.95rem !important; margin-top: 3.2rem !important; line-height: 1.15 !important; }
.kicker { text-transform: uppercase; letter-spacing: .14em; font-size: .78rem; color: #A63D2A; font-weight: 700; margin-bottom: .6rem; }
.hero { font-family: 'Fraunces', Georgia, serif; font-weight: 700; font-size: 3.1rem; line-height: 1.06; letter-spacing: -0.02em; color: #1B1B1B; margin: 0 0 1rem 0; }
.dek { font-size: 1.15rem; line-height: 1.55; color: #3B372E; max-width: 46rem; }
.stat { border-top: 3px solid #1B1B1B; padding-top: .7rem; }
.stat .num { font-family: 'Fraunces', Georgia, serif; font-weight: 700; font-size: 2.35rem; line-height: 1.05; color: #1B1B1B; }
.stat .lab { font-size: .92rem; color: #5A5547; margin-top: .35rem; line-height: 1.35; }
.takeaway { border-left: 4px solid #A63D2A; padding: .35rem 0 .35rem 1rem; margin: 1rem 0 0 0; color: #1B1B1B; font-size: 1.05rem; line-height: 1.5; }
.small { color: #5A5547; font-size: .88rem; line-height: 1.45; }
.sentence { font-family: 'Fraunces', Georgia, serif; font-size: 1.55rem; line-height: 1.3; color: #1B1B1B; margin: .4rem 0 1rem 0; }
.sentence b { color: #A63D2A; }
div[data-testid="stPlotlyChart"] { margin-top: 1.1rem; }
div[data-testid="stExpander"] { border: 1px solid #DCD4C1; border-radius: 6px; background: #F6F1E7; }
</style>""", unsafe_allow_html=True)

gold_path = os.environ.get("GOLD_DIR", str(an.GOLD_DEFAULT))


@st.cache_data
def load(path: str):
    return an.load_gold(Path(path))


try:
    G = load(gold_path)
except FileNotFoundError:
    st.error(f"No gold tables found in {gold_path}. Run build_gold.py first, or set GOLD_DIR.")
    st.stop()
fc, uv, dfm = G["mart_family_country"], G["mart_unit_value"], G["mart_duty_freight"]
years = an.full_years(fc)
first, last = years[0], years[-1]
fams_all = an.families(fc)
fams_one = [f for f in fams_all if f not in (an.ALL, an.ALL_INCL, an.PROTECTIVE)]
H = an.headline(fc, dfm)

# ---------------------------------------------------------------- hero
changed = H["leader_last"] != H["leader_prev"]
st.markdown('<div class="kicker">US apparel imports, official customs data</div>', unsafe_allow_html=True)
st.markdown(f'<div class="hero">China supplied {H["china_first"]:.0f}% of the clothes America imported in {first}. '
            f'By {last}, it was {H["china_last"]:.0f}%.</div>', unsafe_allow_html=True)
lead = (f"{H['leader_last']} is now the biggest supplier at {H['leader_share_last']:.0f}%, "
        + (f"after overtaking {H['leader_prev']} in {last}. " if changed else f"as it was in {H['prev']}. "))
size_chg = H["total_usd_last"] / H["total_usd_first"] - 1
size_note = ("The market itself is about the same size, so this is a story about who makes the clothes, what each supplier costs, "
             "and what happened when tariffs moved. " if abs(size_chg) < 0.08 else
             f"The market itself changed in size by {size_chg:+.0%}, and the mix of suppliers changed alongside it. ")
st.markdown(f'<div class="dek">{lead}{size_note}Every figure below comes from {first} to {last} customs records, '
            f'down to the 10-digit product code.</div>', unsafe_allow_html=True)
st.write("")
c1, c2, c3, c4 = st.columns(4)
for col, num, lab in [
    (c1, f"{H['china_first']:.0f}% → {H['china_last']:.0f}%", f"China's share of US apparel imports, {first} to {last}"),
    (c2, f"{H['leader_last']}", f"largest supplier in {last}, with {H['leader_share_last']:.0f}% of imports" + (f" ({H['leader_prev']} led in {H['prev']})" if changed else "")),
    (c3, f"{H['duty_prev']:.0f}% → {H['duty_last']:.0f}%", f"duty paid as a share of import value, {H['prev']} to {last}"),
    (c4, f"${H['total_usd_last'] / 1e9:,.0f}B", f"imported in {last}, {size_chg:+.0%} vs {first}"),
]:
    col.markdown(f'<div class="stat"><div class="num">{num}</div><div class="lab">{lab}</div></div>', unsafe_allow_html=True)

# ---------------------------------------------------------------- 1. who supplies
st.markdown(f"## {H['leader_last']} took first place" if changed else "## Who supplies the US")
k1, k2, k3 = st.columns([2, 1, 1])
fam1 = k1.selectbox("Garment family", fams_all, key="s1_family")
n1 = k2.slider("Suppliers shown", 3, 10, 6, key="s1_n")
inc = k3.checkbox(f"Include partial {fc['year'].max()}", value=False, key="s1_partial",
                  help="The latest year stops at the most recent month released.")
top = an.leaders(fc, fam1, last, n1)
wide = an.share_lines(fc, fam1, top, include_partial=inc)
st.plotly_chart(line_chart(wide, ".1f", "%", "Share of US import value", height=430, min_gap=2.6), config={"displayModeBar": False}, **STRETCH)
ch = an.share_change(fc, fam1, first, last)
if len(ch):
    st.markdown(f'<div class="takeaway">In <b>{fam1.lower()}</b>, <b>{ch.index[-1]}</b> gained the most share from {first} to {last} '
                f'({ch["change_pp"].iloc[-1]:+.1f} points) and <b>{ch.index[0]}</b> lost the most ({ch["change_pp"].iloc[0]:+.1f} points).</div>',
                unsafe_allow_html=True)

# ---------------------------------------------------------------- 2. concentration
h = an.hhi_series(fc, an.ALL)
asia0, asia1 = an.group_share(fc, an.ALL, an.ASIA6, first), an.group_share(fc, an.ALL, an.ASIA6, last)
more_balanced = h.loc[last] < h.loc[first]
st.markdown("## " + ("Balanced by country, concentrated by region" if more_balanced and asia1 > asia0 else "How concentrated is sourcing?"))
st.markdown(f'<div class="dek" style="font-size:1.02rem">The Herfindahl-Hirschman Index adds up each supplier\'s squared share: near 0 means many small suppliers, '
            f'10,000 means one. It fell from <b>{h.loc[first]:,.0f}</b> to <b>{h.loc[last]:,.0f}</b> ({h.loc[last] / h.loc[first] - 1:+.0%}). '
            f'Over the same years Vietnam, Bangladesh, Cambodia, India, Indonesia and Pakistan together went from <b>{asia0:.0f}%</b> to <b>{asia1:.0f}%</b> of US apparel imports.</div>',
            unsafe_allow_html=True)
fig2 = go.Figure(go.Scatter(x=h.index, y=h.values, mode="lines+markers", line=dict(color=INK, width=3), marker=dict(size=8, color=INK),
                            hovertemplate="%{x}: %{y:,.0f}<extra>HHI</extra>"))
fig2.add_hline(y=1800, line=dict(color=MADDER, width=1.5, dash="dash"))
fig2.add_annotation(x=first, y=1800, text="1,800 is 'highly concentrated' in the 2023 US merger guidelines<br>(a rule of thumb, applied here to suppliers)",
                    showarrow=False, yanchor="bottom", xanchor="left", yshift=6, align="left", font=dict(color=MADDER, size=12))
for yr in (first, last):
    fig2.add_annotation(x=yr, y=float(h.loc[yr]), text=f"<b>{h.loc[yr]:,.0f}</b>", showarrow=False, yshift=-20, font=dict(size=14, color=INK))
fig2.update_yaxes(range=[0, max(2200, float(h.max()) * 1.15)], tickformat=",", title_text="HHI", title_font=dict(color=MUTED, size=12))
fig2.update_xaxes(dtick=1)
mark_events(fig2, first, last)
st.plotly_chart(style(fig2, 330 + EVENT_TOP - 24, right=20, top=EVENT_TOP), config={"displayModeBar": False}, **STRETCH)

st.markdown("#### One supplier, garment by garment")
d1, d2, d3 = st.columns([2, 1, 1])
suppliers = an.leaders(fc, an.ALL, last, 10)
who = d1.selectbox("Supplier", suppliers, index=suppliers.index("China") if "China" in suppliers else 0, key="s2_country")
ys = d2.selectbox("From", years, index=0, key="s2_y0")
ye = d3.selectbox("To", years, index=len(years) - 1, key="s2_y1")
db = an.family_dumbbell(fc, who, ys, ye)
st.plotly_chart(dumbbell(db[["start", "end"]], ys, ye, color_for(who), xtitle=f"{who}'s share of each garment family"), config={"displayModeBar": False}, **STRETCH)
if len(db):
    big = db["change_pp"].abs().idxmax()
    st.markdown(f'<div class="takeaway"><b>{who}</b> changed most in <b>{big.lower()}</b>: {db.loc[big, "start"]:.0f}% of that family in {ys}, '
                f'{db.loc[big, "end"]:.0f}% in {ye}. Families are ordered by import value in {ye}.</div>', unsafe_allow_html=True)

# ---------------------------------------------------------------- 3. duty and freight
st.markdown("## " + (f"Duties stepped up in {last}" if H["duty_last"] > H["duty_prev"] * 1.15 else "What duty and freight add"))
e1, e2, e3 = st.columns([2, 1, 1])
fam3 = e1.selectbox("Garment family", fams_all, key="s3_family")
y0 = e2.selectbox("From", years, index=len(years) - 2, key="s3_y0")
y1 = e3.selectbox("To", years, index=len(years) - 1, key="s3_y1")
tot = an.duty_total(dfm, fam3)
if y0 in tot.index and y1 in tot.index:
    st.markdown(f'<div class="sentence">Duty paid on {fam3.lower()} rose from <b>{tot.loc[y0, "duty_pct"]:.1f}%</b> of import value in {y0} to '
                f'<b>{tot.loc[y1, "duty_pct"]:.1f}%</b> in {y1}. Freight and insurance went from {tot.loc[y0, "freight_pct"]:.1f}% to {tot.loc[y1, "freight_pct"]:.1f}%.</div>',
                unsafe_allow_html=True)
dc = an.duty_by_country(dfm, fam3, y0, y1, 10)
tab_d, tab_f, tab_t = st.tabs(["Duty by supplier", "Freight by supplier", "Duty over time"])
with tab_d:
    st.plotly_chart(dumbbell(dc.rename(columns={"duty_start": "start", "duty_end": "end"})[["start", "end"]], y0, y1, MADDER,
                             xtitle="Duty as % of import value (top 10 suppliers by value)"), config={"displayModeBar": False}, **STRETCH)
with tab_f:
    st.plotly_chart(dumbbell(dc.rename(columns={"freight_start": "start", "freight_end": "end"})[["start", "end"]], y0, y1, OCHRE,
                             xtitle="Freight and insurance as % of import value"), config={"displayModeBar": False}, **STRETCH)
with tab_t:
    fig3 = go.Figure()
    for name, col, c in [("Duty", "duty_pct", MADDER), ("Freight and insurance", "freight_pct", OCHRE)]:
        fig3.add_trace(go.Scatter(x=tot.index, y=tot[col], mode="lines+markers", name=name, line=dict(color=c, width=3), marker=dict(size=7),
                                  hovertemplate="%{x}: %{y:.1f}%<extra>" + name + "</extra>"))
    fig3.update_yaxes(ticksuffix="%", title_text="% of import value", title_font=dict(color=MUTED, size=12), rangemode="tozero")
    fig3.update_xaxes(dtick=1)
    mark_events(fig3, years[0], years[-1])
    st.plotly_chart(style(fig3, 360 + EVENT_TOP - 24, right=20, legend="bottom", top=EVENT_TOP), config={"displayModeBar": False}, **STRETCH)
st.markdown('<div class="small">Duty is the calculated duty Customs reports, divided by import value. It moves in the years tariff measures took effect '
            '(China in 2019, every major supplier in 2025), so it appears to include additional tariffs, though this was not checked rate by rate.</div>',
            unsafe_allow_html=True)

# ---------------------------------------------------------------- 4. price
st.markdown("## What each supplier charges at the border")
f1, f2 = st.columns([2, 1])
fam4 = f1.selectbox("Garment family", fams_one, index=fams_one.index("Tops") if "Tops" in fams_one else 0, key="s4_family")
units = sorted(uv.loc[uv["garment_family"] == fam4, "unit"].unique())
UNIT_PLURAL = {"DOZ": "dozens", "NO": "single pieces", "DPR": "dozen pairs"}
UNIT_ONE = {"DOZ": "dozen", "NO": "piece", "DPR": "dozen pairs"}
unit = f2.radio("Counted in", units, format_func=lambda u: UNIT_PLURAL.get(u, u), horizontal=True, key="s4_unit") if units else None
if unit:
    pool = [c for c in an.leaders(fc, fam4, last, 6) if c in set(uv["country"])]
    chosen = st.multiselect("Suppliers", sorted(set(uv["country"])), default=(["World"] if "World" in set(uv["country"]) else []) + pool[:4], key="s4_countries")
    pv = an.unit_value_series(uv, fam4, unit, chosen)
    if not pv.empty:
        st.plotly_chart(line_chart(pv, ".0f", "", f"US$ per {UNIT_ONE.get(unit, unit)}",
                                   height=400, events=False, highlight=("World",), ytick_prefix="$", min_gap=None, hover_fmt=".2f"), config={"displayModeBar": False}, **STRETCH)
        a_, b_ = pv.index.min(), pv.index.max()
        moves = {c: (pv[c].dropna().iloc[-1] / pv[c].dropna().iloc[0] - 1) for c in pv.columns if pv[c].dropna().shape[0] > 1}
        if moves:
            hi, lo = max(moves, key=moves.get), min(moves, key=moves.get)
            st.markdown(f'<div class="takeaway">Between {a_} and {b_}, the price of {fam4.lower()} from <b>{hi}</b> moved {moves[hi]:+.0%} and from <b>{lo}</b> {moves[lo]:+.0%}. '
                        f'Prices are customs values per unit and mix products inside a family, so read the direction, not the decimals.</div>', unsafe_allow_html=True)

# ---------------------------------------------------------------- 5. scenario
st.markdown("## Change the supplier, change the tariff")
g1, g2 = st.columns([2, 1])
fam5 = g1.selectbox("Garment family", fams_one, index=fams_one.index("Tops") if "Tops" in fams_one else 0, key="s5_family")
units5 = sorted(uv.loc[uv["garment_family"] == fam5, "unit"].unique())
unit5 = g2.radio("Counted in", units5, format_func=lambda u: UNIT_PLURAL.get(u, u), horizontal=True, key="s5_unit") if units5 else None
if unit5:
    cands = [c for c in an.leaders(fc, fam5, last, 12) if c in set(uv["country"])]
    s1_, s2_, s3_ = st.columns(3)
    frm = s1_.selectbox("Today's supplier", cands, index=0, key="s5_from")
    alts = [c for c in cands if c != frm]
    to = s2_.selectbox("Switch to", alts, index=0, key="s5_to")
    yr5 = s3_.selectbox("Based on year", years, index=len(years) - 1, key="s5_year")
    t1, t2, t3 = st.columns(3)
    x_from = t1.slider(f"Extra tariff on {frm} (points)", 0, 60, 0, key="s5_t_from")
    x_to = t2.slider(f"Extra tariff on {to} (points)", 0, 60, 0, key="s5_t_to")
    fmult = t3.slider("Freight cost multiplier", 0.5, 3.0, 1.0, 0.1, key="s5_f")
    A = an.cost_stack(uv, dfm, fam5, unit5, frm, yr5, x_from, fmult)
    B = an.cost_stack(uv, dfm, fam5, unit5, to, yr5, x_to, fmult)
    A0 = an.cost_stack(uv, dfm, fam5, unit5, frm, yr5)
    if A is None or B is None or A0 is None:
        st.warning("Not enough data for that combination in the chosen year.")
    else:
        word = UNIT_ONE.get(unit5, unit5)
        delta = B["landed"] / A0["landed"] - 1
        st.markdown(f'<div class="sentence">One {word} of {fam5.lower()} from <b>{frm}</b> landed at ${A0["landed"]:,.2f} in {yr5}. '
                    f'From <b>{to}</b> it would land at <b>${B["landed"]:,.2f}</b>, which is <b>{delta:+.0%}</b> versus today.</div>', unsafe_allow_html=True)
        fig5 = go.Figure()
        order = [f"{to}", f"{frm} (with tariff set above)"] if (x_from or fmult != 1.0) else [f"{to}", f"{frm}"]
        rows = [(order[1], A), (order[0], B)]
        widest = max(r[1]["landed"] for r in rows)
        for key_, name, col in [("price", "Price", INDIGO), ("duty", "Duty", MADDER), ("freight", "Freight and insurance", OCHRE)]:
            fig5.add_trace(go.Bar(y=[r[0] for r in rows], x=[r[1][key_] for r in rows], name=name, orientation="h", marker=dict(color=col),
                                  text=[f"${r[1][key_]:,.2f}" if r[1][key_] >= 0.09 * widest else "" for r in rows],
                                  textposition="inside", insidetextanchor="middle", textfont=dict(color="#FFFFFF", size=13),
                                  hovertemplate="%{y}: $%{x:,.2f}<extra>" + name + "</extra>"))
        for name, stack in rows:
            fig5.add_annotation(x=stack["landed"], y=name, text=f"<b>${stack['landed']:,.2f}</b>", showarrow=False, xanchor="left",
                                xshift=8, font=dict(color=INK, size=14))
        fig5.update_layout(barmode="stack")
        fig5.update_xaxes(range=[0, widest * 1.14])
        fig5.update_xaxes(tickprefix="$", title_text="Landed cost per unit", title_font=dict(color=MUTED, size=12))
        fig5.update_yaxes(gridcolor=PAPER, tickfont=dict(color=INK, size=13))
        fig5.update_layout(legend=dict(traceorder="normal"))
        st.plotly_chart(style(fig5, 250, right=20, legend=True), config={"displayModeBar": False}, **STRETCH)
        st.markdown(f'<div class="small">Freight and insurance add ${A["freight"]:,.2f} per {UNIT_ONE.get(unit5, unit5)} from {frm} and ${B["freight"]:,.2f} from {to}. '
                    'Landed cost = price × (1 + reported duty share + extra tariff + freight share), using what was actually reported for that '
                    'family and supplier. It ignores quality, lead times, minimum orders and the cost of switching.</div>', unsafe_allow_html=True)

# ---------------------------------------------------------------- notes
st.write("")
with st.expander("How this was built, and what it cannot tell you"):
    st.markdown("""
- **Source:** US Census Bureau International Trade API, imports by 10-digit product and country, annual (December year-to-date). Detail countries add up to Census's own total in every year; monthly totals match the annual ones for every full year.
- **Garment families** group the 10-digit codes by garment type (mapping in `dim_garment_family.csv`). "All apparel" leaves out **Protective & medical** (nonwoven, mostly disposable clinical garments), whose 2020 pandemic surge would distort the trends; "All apparel incl. protective & medical" puts it back.
- **Prices** are customs values divided by quantity, shown within one unit. They mix products inside a family. A few large rows with implausible prices (mostly pieces reported as dozens) are left out of prices only.
- **Duty** is Customs' calculated duty divided by import value. It is a reported average, not the tariff on any one product.
- **Partial year:** the latest year stops at the most recent release and is left out of trends unless you tick the box.
- Trade data shows where goods were shipped from, not where each input was made, and it cannot show brands or factories. Timing is not causation: the data shows when shares and duties moved, not why.
""")
with st.expander("Data location"):
    st.code(gold_path)
