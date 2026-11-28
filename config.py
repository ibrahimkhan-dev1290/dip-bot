"""Shared settings for dip_bot.py and backtest.py. Edit here only."""

PAPER = True                 # True = fake money. Set False only after paper testing.

WATCHLIST = ["AAPL", "NVDA", "MSFT", "GOOGL", "AMZN", "AVGO", "META", "TSM", "SPY", "QQQ"]

SMA_DAYS = 20                # "normal" price = 20-day average
DIP_PCT = 0.03               # buy when 3% below normal
TAKE_PROFIT_PCT = 0.10       # sell at +10%
STOP_LOSS_PCT = 0.10         # sell at -10%
DOLLARS_PER_TRADE = 1250     # max $ per position (4 x 1250 = full $5k)
MAX_POSITIONS = 4            # max stocks held at once
DAILY_LOSS_LIMIT = 250       # no new buys for the day if down this much
CHECK_EVERY_SEC = 300        # live bot checks every 5 minutes

# Backtest only
STARTING_CASH = 5000
BACKTEST_START = "2021-01-01"   # includes the 2022 bear market
SLIPPAGE = 0.001             # 0.1% cost per fill
BENCHMARK = "SPY"
