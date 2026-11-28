"""
Dip Bot v1 — buys dips, sells at target or stop-loss.
Runs during market hours, checks every few minutes.

SETUP
  pip install alpaca-py pandas
  export ALPACA_KEY="your_key"
  export ALPACA_SECRET="your_secret"
  python dip_bot.py

Settings live in config.py. Starts in PAPER mode.
"""

import os
import time
import logging
from datetime import datetime, timedelta

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, StockLatestTradeRequest
from alpaca.data.timeframe import TimeFrame

from config import (PAPER, WATCHLIST, SMA_DAYS, DIP_PCT, TAKE_PROFIT_PCT,
                    STOP_LOSS_PCT, DOLLARS_PER_TRADE, MAX_POSITIONS,
                    DAILY_LOSS_LIMIT, CHECK_EVERY_SEC)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(message)s",
    handlers=[logging.FileHandler("dip_bot.log"), logging.StreamHandler()],
)
log = logging.getLogger()

KEY = os.environ["ALPACA_KEY"]
SECRET = os.environ["ALPACA_SECRET"]
trading = TradingClient(KEY, SECRET, paper=PAPER)
data = StockHistoricalDataClient(KEY, SECRET)


def normal_price(symbol):
    """20-day simple moving average of daily closes."""
    req = StockBarsRequest(
        symbol_or_symbols=symbol,
        timeframe=TimeFrame.Day,
        start=datetime.now() - timedelta(days=SMA_DAYS * 2 + 10),
    )
    bars = data.get_stock_bars(req).df
    closes = bars["close"].tail(SMA_DAYS)
    return closes.mean() if len(closes) == SMA_DAYS else None


def latest_price(symbol):
    req = StockLatestTradeRequest(symbol_or_symbols=symbol)
    return float(data.get_stock_latest_trade(req)[symbol].price)


def place(symbol, side, qty):
    order = MarketOrderRequest(
        symbol=symbol, qty=qty, side=side, time_in_force=TimeInForce.DAY
    )
    trading.submit_order(order)
    log.info(f"{side.value.upper()} {qty} {symbol}")


def manage_positions():
    """Sell anything that hit take-profit or stop-loss."""
    for p in trading.get_all_positions():
        change = float(p.unrealized_plpc)  # e.g. 0.04 = +4%
        if change >= TAKE_PROFIT_PCT:
            log.info(f"TAKE PROFIT {p.symbol} {change:+.2%}")
            place(p.symbol, OrderSide.SELL, abs(float(p.qty)))
        elif change <= -STOP_LOSS_PCT:
            log.info(f"STOP LOSS {p.symbol} {change:+.2%}")
            place(p.symbol, OrderSide.SELL, abs(float(p.qty)))


def look_for_dips():
    account = trading.get_account()
    day_pl = float(account.equity) - float(account.last_equity)
    if day_pl <= -DAILY_LOSS_LIMIT:
        log.info(f"Daily loss limit hit ({day_pl:.2f}). No new buys today.")
        return

    held = {p.symbol for p in trading.get_all_positions()}
    open_orders = {o.symbol for o in trading.get_orders()}
    if len(held) >= MAX_POSITIONS:
        return

    for symbol in WATCHLIST:
        if symbol in held or symbol in open_orders:
            continue
        try:
            avg = normal_price(symbol)
            price = latest_price(symbol)
        except Exception as e:
            log.warning(f"Data error {symbol}: {e}")
            continue
        if not avg:
            continue

        gap = (price - avg) / avg
        if gap <= -DIP_PCT:
            qty = int(DOLLARS_PER_TRADE // price)
            if qty >= 1 and float(account.buying_power) >= qty * price:
                log.info(f"DIP {symbol}: ${price:.2f} is {gap:.1%} vs avg ${avg:.2f}")
                place(symbol, OrderSide.BUY, qty)
                held.add(symbol)
                if len(held) >= MAX_POSITIONS:
                    return


def main():
    log.info(f"Dip Bot started — {'PAPER' if PAPER else 'LIVE'} mode")
    while True:
        try:
            clock = trading.get_clock()
            if clock.is_open:
                manage_positions()
                look_for_dips()
                time.sleep(CHECK_EVERY_SEC)
            else:
                wait = (clock.next_open - clock.timestamp).total_seconds()
                log.info(f"Market closed. Sleeping until {clock.next_open}")
                time.sleep(max(60, min(wait, 3600)))
        except Exception as e:
            log.error(f"Error: {e}")
            time.sleep(60)


if __name__ == "__main__":
    main()
