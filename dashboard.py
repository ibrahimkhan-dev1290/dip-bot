"""
Dip Bot Dashboard — a good-looking web page for your bot.

RUN
  pip3 install streamlit
  streamlit run dashboard.py
Opens in your browser at http://localhost:8501
"""

import os
from datetime import date

import pandas as pd
import streamlit as st

import config
import backtest as bt

st.set_page_config(page_title="Dip Bot", page_icon="📈", layout="wide")

# ---------- styling ----------
st.markdown("""
<style>
  .block-container {padding-top: 2rem; max-width: 1200px;}
  h1 {font-weight: 800; letter-spacing: -0.5px;}
  [data-testid="stMetric"] {
      background: rgba(127,127,127,0.07);
      border: 1px solid rgba(127,127,127,0.18);
      border-radius: 14px; padding: 16px 18px;
  }
  [data-testid="stMetricLabel"] {opacity: 0.75;}
  .tag {display:inline-block; padding:4px 12px; border-radius:999px;
        font-weight:600; font-size:0.85rem;}
  .win  {background:#16a34a22; color:#16a34a;}
  .lose {background:#dc262622; color:#dc2626;}
  .paper{background:#2563eb22; color:#2563eb;}
  .live {background:#dc262622; color:#dc2626;}
</style>
""", unsafe_allow_html=True)

mode = "PAPER" if config.PAPER else "LIVE"
st.markdown(f"# 📈 Dip Bot &nbsp;<span class='tag {mode.lower()}'>{mode} MODE</span>",
            unsafe_allow_html=True)
st.caption("Buys quality stocks when they dip, sells at a target or stop-loss.")

tab_bt, tab_live, tab_how = st.tabs(["🧪 Backtest Lab", "💼 Live Account", "❓ How it works"])


# ---------- data ----------
@st.cache_data(ttl=6 * 3600, show_spinner="Downloading price history...")
def get_data(symbols, start):
    return bt.load_data(list(symbols), start, None)


def curve_of(close, cash):
    c = close.dropna()
    return cash * c / c.iloc[0]


# ================= BACKTEST LAB =================
with tab_bt:
    left, right = st.columns([1, 3], gap="large")

    with left:
        st.subheader("Settings")
        dip = st.slider("Buy when below normal by", 1, 15, int(config.DIP_PCT * 100), format="%d%%")
        tp = st.slider("Take profit at", 2, 25, int(config.TAKE_PROFIT_PCT * 100), format="+%d%%")
        no_stop = st.toggle("No stop-loss", value=False)
        sl = 99 if no_stop else st.slider("Stop-loss at", 2, 25, int(config.STOP_LOSS_PCT * 100), format="-%d%%")
        start = st.date_input("Start date", value=date.fromisoformat(config.BACKTEST_START),
                              min_value=date(2015, 1, 1), max_value=date.today())
        symbols = st.multiselect("Stocks", options=sorted(set(config.WATCHLIST + ["COST", "TSLA", "NFLX", "JPM"])),
                                 default=config.WATCHLIST)
        st.caption(f"Starting cash ${config.STARTING_CASH:,} · max {config.MAX_POSITIONS} stocks "
                   f"at ${config.DOLLARS_PER_TRADE:,} each")

    with right:
        if not symbols:
            st.info("Pick at least one stock.")
            st.stop()
        syms = tuple(sorted(set(symbols) | {config.BENCHMARK}))
        data = get_data(syms, start.isoformat())
        trade_data = {s: df for s, df in data.items() if s in symbols}

        eq, trades = bt.run(trade_data, dip / 100, tp / 100, sl / 100)
        s = bt.stats(eq, trades)
        spy = curve_of(data[config.BENCHMARK]["Close"], config.STARTING_CASH)
        basket = pd.concat([curve_of(df["Close"], config.STARTING_CASH / len(trade_data))
                            for df in trade_data.values()], axis=1).ffill().sum(axis=1)

        spy_ret = spy.iloc[-1] / spy.iloc[0] - 1
        hold_ret = basket.iloc[-1] / basket.iloc[0] - 1
        beat = s["ret"] > spy_ret

        st.markdown(
            f"<span class='tag {'win' if beat else 'lose'}'>"
            f"{'✅ Beat' if beat else '❌ Did not beat'} the S&P 500 "
            f"({s['ret']:+.1%} vs {spy_ret:+.1%})</span>", unsafe_allow_html=True)
        st.write("")

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Final value", f"${s['final']:,.0f}", f"{s['ret']:+.1%}")
        m2.metric("Worst drop", f"{s['max_dd']:.1%}")
        m3.metric("Trades", f"{s['trades']}")
        m4.metric("Win rate", f"{s['win_rate']:.0%}")

        chart = pd.DataFrame({"Dip Bot": eq, "S&P 500 (SPY)": spy,
                              "Hold same stocks": basket}).ffill().dropna()
        st.subheader("Growth of $5,000")
        st.line_chart(chart, height=380, color=["#2563eb", "#9ca3af", "#f59e0b"])

        c1, c2 = st.columns(2)
        c1.metric("S&P 500 buy & hold", f"${spy.iloc[-1]:,.0f}", f"{spy_ret:+.1%}")
        c2.metric("Hold same stocks", f"${basket.iloc[-1]:,.0f}", f"{hold_ret:+.1%}")

        if len(trades):
            st.subheader("Trades")
            t = trades.copy()
            t["entry_date"] = pd.to_datetime(t["entry_date"]).dt.date
            t["exit_date"] = pd.to_datetime(t["exit_date"]).dt.date
            t["return"] = (t["exit"] / t["entry"] - 1) * 100
            t = t.sort_values("exit_date", ascending=False)
            st.dataframe(
                t[["symbol", "entry_date", "exit_date", "entry", "exit", "return", "pnl", "why"]],
                hide_index=True, width="stretch", height=320,
                column_config={
                    "symbol": "Stock", "entry_date": "Bought", "exit_date": "Sold",
                    "entry": st.column_config.NumberColumn("Buy $", format="$%.2f"),
                    "exit": st.column_config.NumberColumn("Sell $", format="$%.2f"),
                    "return": st.column_config.NumberColumn("Return", format="%.1f%%"),
                    "pnl": st.column_config.NumberColumn("Profit", format="$%.2f"),
                    "why": "Reason",
                })
            by_stock = t.groupby("symbol")["pnl"].sum().sort_values()
            st.subheader("Profit by stock")
            st.bar_chart(by_stock, height=260, color="#2563eb")

        st.caption("Past results don't guarantee future returns. Backtests use daily prices and "
                   "include a small cost per trade.")


# ================= LIVE ACCOUNT =================
with tab_live:
    key, secret = os.environ.get("ALPACA_KEY"), os.environ.get("ALPACA_SECRET")
    if not (key and secret):
        st.info("Connect your Alpaca account to see live results.\n\n"
                "In Terminal, before running the dashboard:\n\n"
                "`export ALPACA_KEY=\"...\"`  \n`export ALPACA_SECRET=\"...\"`")
    else:
        try:
            from alpaca.trading.client import TradingClient
            from alpaca.trading.requests import GetOrdersRequest
            from alpaca.trading.enums import QueryOrderStatus

            client = TradingClient(key, secret, paper=config.PAPER)
            acct = client.get_account()
            equity, last = float(acct.equity), float(acct.last_equity)

            a1, a2, a3, a4 = st.columns(4)
            a1.metric("Account value", f"${equity:,.2f}", f"{equity - last:+,.2f} today")
            a2.metric("Cash", f"${float(acct.cash):,.2f}")
            a3.metric("Buying power", f"${float(acct.buying_power):,.2f}")
            clock = client.get_clock()
            a4.metric("Market", "Open 🟢" if clock.is_open else "Closed 🔴")

            st.subheader("Holding now")
            pos = client.get_all_positions()
            if pos:
                st.dataframe(pd.DataFrame([{
                    "Stock": p.symbol, "Shares": float(p.qty),
                    "Bought at": float(p.avg_entry_price), "Now": float(p.current_price),
                    "Value": float(p.market_value), "Profit": float(p.unrealized_pl),
                    "Return": float(p.unrealized_plpc) * 100,
                } for p in pos]), hide_index=True, width="stretch",
                    column_config={
                        "Bought at": st.column_config.NumberColumn(format="$%.2f"),
                        "Now": st.column_config.NumberColumn(format="$%.2f"),
                        "Value": st.column_config.NumberColumn(format="$%.2f"),
                        "Profit": st.column_config.NumberColumn(format="$%.2f"),
                        "Return": st.column_config.NumberColumn(format="%.1f%%"),
                    })
            else:
                st.caption("No open positions.")

            st.subheader("Recent orders")
            orders = client.get_orders(GetOrdersRequest(status=QueryOrderStatus.ALL, limit=25))
            if orders:
                st.dataframe(pd.DataFrame([{
                    "Time": o.submitted_at.strftime("%b %d %H:%M") if o.submitted_at else "",
                    "Stock": o.symbol, "Side": o.side.value.upper(), "Qty": o.qty,
                    "Fill $": float(o.filled_avg_price) if o.filled_avg_price else None,
                    "Status": o.status.value,
                } for o in orders]), hide_index=True, width="stretch")
            else:
                st.caption("No orders yet.")
        except Exception as e:
            st.error(f"Couldn't reach Alpaca: {e}")

    for logfile, title in [("trend_bot.log", "Trend Bot activity"), ("dip_bot.log", "Dip Bot activity")]:
        if os.path.exists(logfile):
            st.subheader(title)
            with open(logfile) as f:
                lines = f.readlines()[-40:]
            st.code("".join(reversed(lines)) or "No activity yet.", language=None)

    if st.button("🔄 Refresh"):
        st.rerun()


# ================= HOW IT WORKS =================
with tab_how:
    trend_syms = getattr(config, "TREND_SYMBOLS", None)
    if trend_syms:
        st.subheader("Live strategy: Trend Bot")
        t1, t2 = st.columns(2)
        t1.markdown(f"### 📈 Uptrend → invested\nHold **{', '.join(trend_syms)}** while yesterday's close "
                    f"is above its {getattr(config, 'TREND_SMA_DAYS', 200)}-day average.")
        t2.markdown("### 📉 Downtrend → cash\nSell and wait in cash when it closes below the average. "
                    "Checks once a day, a few minutes after the open.")
        st.caption("Goal: stay invested in good markets, step aside in big crashes. Trades only a few times a year.")
        st.divider()
        st.subheader("Backtest Lab strategy: Dip Bot")
    else:
        st.subheader("The rules")
    h1, h2, h3 = st.columns(3)
    h1.markdown(f"### 📉 Dip\nBuy when a stock falls **{config.DIP_PCT:.0%}** below its "
                f"{config.SMA_DAYS}-day average price.")
    h2.markdown(f"### 🎯 Target\nSell when it rises **{config.TAKE_PROFIT_PCT:.0%}** above the buy price.")
    h3.markdown(f"### 🛑 Stop\nSell if it falls **{config.STOP_LOSS_PCT:.0%}** below the buy price.")
    st.subheader("Safety limits")
    st.markdown(f"""
- Max **{config.MAX_POSITIONS}** stocks at once, **${config.DOLLARS_PER_TRADE:,}** each
- Stops buying for the day after a **${config.DAILY_LOSS_LIMIT}** loss
- Checks the market every **{config.CHECK_EVERY_SEC // 60} minutes** during trading hours
- Watching: {", ".join(config.WATCHLIST)}
""")
