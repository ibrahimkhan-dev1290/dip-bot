"""
Dip Bot Backtest — replays history to see how the dip rules would have done.

SETUP
  pip install yfinance pandas
  python backtest.py              # test current settings
  python backtest.py --optimize   # try many settings, show the best
  python backtest.py --walkforward  # tune on 2021-23, test on 2024-now
  python backtest.py --walkforward --watch=NVDA,META   # test a different list without editing config

Uses daily bars. A dip buy fills at the trigger price if the day's low touched it.
Exits check the day's high/low; if a day hits both target and stop, it assumes
the STOP hit first (conservative).
"""

import sys
import itertools
import pandas as pd
import yfinance as yf

from config import (WATCHLIST, SMA_DAYS, DIP_PCT, TAKE_PROFIT_PCT, STOP_LOSS_PCT,
                    DOLLARS_PER_TRADE, MAX_POSITIONS, STARTING_CASH,
                    SLIPPAGE, BENCHMARK, BACKTEST_START as START)
END = None


def load_data(symbols, start, end):
    raw = yf.download(symbols, start=start, end=end, auto_adjust=True,
                      progress=False, group_by="ticker")
    data = {}
    for s in symbols:
        try:
            df = raw[s].dropna() if len(symbols) > 1 else raw.dropna()
        except KeyError:
            print(f"  skipped {s}: no data")
            continue
        if df.empty:
            print(f"  skipped {s}: no data")
            continue
        df = df[["Open", "High", "Low", "Close"]].copy()
        df["SMA"] = df["Close"].rolling(SMA_DAYS).mean().shift(1)  # yesterday's avg, no peeking
        data[s] = df
    return data


def run(data, dip, tp, sl, verbose=False):
    cash = STARTING_CASH
    positions = {}        # symbol -> dict(qty, entry, date)
    trades = []
    equity_curve = []
    dates = sorted(set().union(*[df.index for df in data.values()]))

    for day in dates:
        # --- exits first ---
        for s in list(positions):
            df = data[s]
            if day not in df.index or day == positions[s]["date"]:
                continue
            bar = df.loc[day]
            p = positions[s]
            stop_px = p["entry"] * (1 - sl)
            target_px = p["entry"] * (1 + tp)
            exit_px = None
            if bar["Open"] <= stop_px:            # gapped below stop
                exit_px, why = bar["Open"], "STOP(gap)"
            elif bar["Open"] >= target_px:        # gapped above target
                exit_px, why = bar["Open"], "TARGET(gap)"
            elif bar["Low"] <= stop_px:
                exit_px, why = stop_px, "STOP"
            elif bar["High"] >= target_px:
                exit_px, why = target_px, "TARGET"
            if exit_px is not None:
                exit_px *= (1 - SLIPPAGE)
                cash += p["qty"] * exit_px
                pnl = (exit_px - p["entry"]) * p["qty"]
                trades.append(dict(symbol=s, entry_date=p["date"], exit_date=day,
                                   entry=p["entry"], exit=exit_px, pnl=pnl, why=why))
                if verbose:
                    print(f"{day.date()} SELL {s} {why} pnl ${pnl:+.2f}")
                del positions[s]

        # --- entries ---
        for s, df in data.items():
            if len(positions) >= MAX_POSITIONS:
                break
            if s in positions or day not in df.index:
                continue
            bar = df.loc[day]
            if pd.isna(bar["SMA"]):
                continue
            trigger = bar["SMA"] * (1 - dip)
            if bar["Low"] <= trigger:
                fill = min(bar["Open"], trigger) * (1 + SLIPPAGE)
                qty = int(min(DOLLARS_PER_TRADE, cash) // fill)
                if qty >= 1:
                    cash -= qty * fill
                    positions[s] = dict(qty=qty, entry=fill, date=day)
                    if verbose:
                        print(f"{day.date()} BUY  {s} {qty} @ ${fill:.2f}")

        # --- mark to market ---
        value = cash
        for s, p in positions.items():
            df = data[s]
            px = df.loc[:day, "Close"].iloc[-1]
            value += p["qty"] * px
        equity_curve.append((day, value))

    eq = pd.Series(dict(equity_curve))
    return eq, pd.DataFrame(trades)


def stats(eq, trades):
    total = eq.iloc[-1] / eq.iloc[0] - 1
    drawdown = (eq / eq.cummax() - 1).min()
    n = len(trades)
    win = (trades["pnl"] > 0).mean() if n else 0
    return dict(final=eq.iloc[-1], ret=total, max_dd=drawdown, trades=n, win_rate=win)


def benchmark_return(start, end):
    df = yf.download(BENCHMARK, start=start, end=end, auto_adjust=True, progress=False)
    close = df["Close"].squeeze().dropna()
    r = close.iloc[-1] / close.iloc[0] - 1
    dd = (close / close.cummax() - 1).min()
    return r, dd


GRID = list(itertools.product(
    [0.03, 0.05, 0.07, 0.10],                    # dip
    [0.03, 0.04, 0.06, 0.08, 0.10],              # target
    [0.05, 0.08, 0.10, 0.12, 0.15, 0.99],        # stop (0.99 = no stop)
))


def slice_data(data, start=None, end=None):
    return {s: df.loc[start:end] for s, df in data.items()}


def hold_basket(data):
    """Equal-weight buy & hold of the same watchlist (the honest benchmark)."""
    per = STARTING_CASH / len(data)
    curves = []
    for df in data.values():
        c = df["Close"].dropna()
        if len(c):
            curves.append(per * c / c.iloc[0])
    eq = pd.concat(curves, axis=1).ffill().sum(axis=1)
    return eq.iloc[-1] / eq.iloc[0] - 1, (eq / eq.cummax() - 1).min()


def spy_period(data, start=None, end=None):
    c = data[BENCHMARK]["Close"].loc[start:end].dropna()
    return c.iloc[-1] / c.iloc[0] - 1, (c / c.cummax() - 1).min()


def optimize(data):
    rows = []
    for dip, tp, sl in GRID:
        eq, tr = run(data, dip, tp, sl)
        rows.append(dict(dip=dip, target=tp, stop=sl, **stats(eq, tr)))
    return pd.DataFrame(rows).sort_values("ret", ascending=False)


def walk_forward(data, all_data, split="2024-01-01"):
    train = slice_data(data, None, pd.Timestamp(split) - pd.Timedelta(days=1))
    test = slice_data(data, split, None)
    best = optimize(train).iloc[0]
    print(f"\nTRAIN (before {split}) best: dip {best.dip:.0%}, target {best.target:.0%}, "
          f"stop {'none' if best.stop > 0.9 else f'{best.stop:.0%}'} -> {best.ret:+.1%}")
    eq, tr = run(test, best.dip, best.target, best.stop)
    st = stats(eq, tr)
    s_ret, s_dd = spy_period(all_data, split, None)
    h_ret, h_dd = hold_basket(test)
    print(f"\nTEST ({split} to now) — settings never saw this data:")
    print(f"  Dip Bot:            {st['ret']:+.1%}  (worst drop {st['max_dd']:.1%}, {st['trades']} trades)")
    print(f"  Hold same stocks:   {h_ret:+.1%}  (worst drop {h_dd:.1%})")
    print(f"  SPY buy & hold:     {s_ret:+.1%}  (worst drop {s_dd:.1%})")
    eq2, tr2 = run(test, DIP_PCT, TAKE_PROFIT_PCT, STOP_LOSS_PCT)
    st2 = stats(eq2, tr2)
    print(f"  Your config ({DIP_PCT:.0%}/{TAKE_PROFIT_PCT:.0%}/{STOP_LOSS_PCT:.0%}): {st2['ret']:+.1%}  (worst drop {st2['max_dd']:.1%})")
    passed = st["ret"] > s_ret
    print(f"\nWalk-forward verdict: {'PASSED — beat SPY on unseen data' if passed else 'FAILED — did not beat SPY on unseen data'}.")


def report(name, st):
    print(f"\n=== {name} ===")
    print(f"Final value:   ${st['final']:,.2f}  (started ${STARTING_CASH:,})")
    print(f"Total return:  {st['ret']:+.1%}")
    print(f"Worst drop:    {st['max_dd']:.1%}")
    print(f"Trades:        {st['trades']}")
    print(f"Win rate:      {st['win_rate']:.0%}")


def main():
    global START
    for a in sys.argv:
        if a.startswith("--start="):
            START = a.split("=", 1)[1]
    watch = WATCHLIST
    for a in sys.argv:
        if a.startswith("--watch="):
            watch = [s.strip().upper() for s in a.split("=", 1)[1].split(",") if s.strip()]
    syms = sorted(set(watch))
    print(f"Loading {syms} from {START}...")
    all_data = load_data(sorted(set(syms) | {BENCHMARK}), START, END)
    data = {s: all_data[s] for s in syms if s in all_data and len(all_data[s])}
    b_ret, b_dd = benchmark_return(START, END)

    h_ret, h_dd = hold_basket(data)

    if "--walkforward" in sys.argv:
        walk_forward(data, all_data)
        return

    if "--optimize" in sys.argv:
        df = optimize(data)
        pd.set_option("display.float_format", lambda x: f"{x:.3f}")
        print("\nTop 10 settings by return:")
        print(df.head(10).to_string(index=False))
        print(f"\nSPY buy & hold:        {b_ret:+.1%} (worst drop {b_dd:.1%})")
        print(f"Hold same 10 stocks:   {h_ret:+.1%} (worst drop {h_dd:.1%})")
        print("Warning: the best past settings often won't be best going forward.")
        return

    eq, trades = run(data, DIP_PCT, TAKE_PROFIT_PCT, STOP_LOSS_PCT, verbose=True)
    st = stats(eq, trades)
    report(f"Dip Bot (dip {DIP_PCT:.0%}, target {TAKE_PROFIT_PCT:.0%}, stop {STOP_LOSS_PCT:.0%})", st)
    print(f"\n=== {BENCHMARK} buy & hold ===")
    print(f"Total return:  {b_ret:+.1%}")
    print(f"Worst drop:    {b_dd:.1%}")
    print(f"\n=== Hold same stocks (equal weight) ===")
    print(f"Total return:  {h_ret:+.1%}")
    print(f"Worst drop:    {h_dd:.1%}")
    verdict = "BEAT" if st["ret"] > b_ret else "DID NOT BEAT"
    print(f"\nVerdict: Dip Bot {verdict} {BENCHMARK}.")
    if len(trades):
        trades.to_csv("backtest_trades.csv", index=False)
        print("Trade list saved to backtest_trades.csv")


if __name__ == "__main__":
    main()
