"""
Trend Bot: hold QQQ while it's above its 200-day average, go to cash when it drops below.

How it decides
  Every trading day, a few minutes after the open, it looks at YESTERDAY's close:
    close above 200-day average -> hold (buy if not holding)
    close below 200-day average -> cash (sell if holding)
  Same rule as the backtest in compare.py ("Trend (each)").

SETUP
  pip3 install alpaca-py yfinance pandas
  Keys in ALPACA_KEY / ALPACA_SECRET (same as before)

RUN
  caffeinate -i python3 trend_bot.py     # keeps running, checks once per trading day
  python3 trend_bot.py --once            # check right now and exit
  python3 trend_bot.py --status          # show the signal only, no trades

Starts in PAPER mode (config.PAPER). Settings in config.py.
"""

import os
import sys
import time
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce

import config

PAPER = config.PAPER
SYMBOLS = getattr(config, "TREND_SYMBOLS", ["QQQ"])
DOLLARS = getattr(config, "TREND_DOLLARS", 5000)       # total money the bot may use
SMA_LEN = getattr(config, "TREND_SMA_DAYS", 200)
MINUTES_AFTER_OPEN = 5
NY = ZoneInfo("America/New_York")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(message)s",
    handlers=[logging.FileHandler("trend_bot.log"), logging.StreamHandler()],
)
log = logging.getLogger()

trading = TradingClient(os.environ["ALPACA_KEY"], os.environ["ALPACA_SECRET"], paper=PAPER)


def signal(symbol):
    """Return (last_close, sma, above) using only fully completed days."""
    df = yf.download(symbol, period="2y", interval="1d", auto_adjust=True, progress=False)
    closes = df["Close"].squeeze().dropna()
    today_ny = datetime.now(NY).date()
    closes = closes[closes.index.date < today_ny]        # drop today's unfinished bar
    if len(closes) < SMA_LEN:
        raise RuntimeError(f"Not enough history for {symbol}")
    sma = closes.tail(SMA_LEN).mean()
    last = closes.iloc[-1]
    return float(last), float(sma), bool(last > sma)


def holding(symbol):
    try:
        p = trading.get_open_position(symbol)
        return float(p.qty) > 0
    except Exception:
        return False


def act(dry_run=False):
    acct = trading.get_account()
    per_symbol = DOLLARS / len(SYMBOLS)
    for s in SYMBOLS:
        try:
            last, sma, above = signal(s)
        except Exception as e:
            log.warning(f"{s}: data error, skipping today ({e})")
            continue
        held = holding(s)
        gap = last / sma - 1
        state = "ABOVE" if above else "BELOW"
        log.info(f"{s}: close ${last:.2f} vs 200-day ${sma:.2f} ({gap:+.1%}) -> {state}; holding={held}")
        if dry_run:
            continue
        if above and not held:
            cash = float(acct.cash)
            amount = round(min(per_symbol, cash), 2)
            if amount < 1:
                log.info(f"{s}: not enough cash to buy")
                continue
            trading.submit_order(MarketOrderRequest(
                symbol=s, notional=amount, side=OrderSide.BUY, time_in_force=TimeInForce.DAY))
            log.info(f"BUY ${amount:,.2f} of {s}")
        elif not above and held:
            trading.close_position(s)
            log.info(f"SELL all {s} (trend broke)")
        else:
            log.info(f"{s}: no change")


def main():
    if "--status" in sys.argv:
        act(dry_run=True)
        return
    if "--once" in sys.argv:
        act()
        return

    log.info(f"Trend Bot started - {'PAPER' if PAPER else 'LIVE'} mode - {SYMBOLS}, ${DOLLARS:,}")
    done_for = None
    while True:
        try:
            clock = trading.get_clock()
            now = clock.timestamp.astimezone(NY)
            if clock.is_open:
                opened = now.replace(hour=9, minute=30, second=0, microsecond=0)
                if done_for != now.date() and now >= opened + timedelta(minutes=MINUTES_AFTER_OPEN):
                    act()
                    done_for = now.date()
                    log.info("Done for today.")
                time.sleep(60)
            else:
                wait = (clock.next_open - clock.timestamp).total_seconds()
                log.info(f"Market closed. Next open {clock.next_open.astimezone(NY):%a %b %d %I:%M %p} ET")
                time.sleep(max(60, min(wait, 3600)))
        except Exception as e:
            log.error(f"Error: {e}")
            time.sleep(120)


if __name__ == "__main__":
    main()
