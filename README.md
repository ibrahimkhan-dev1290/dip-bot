# Dip Bot

Buys stocks when they dip below their 20-day average, then sells at a profit target or stop-loss.

## Files
- `config.py` — all settings (watchlist, dip %, target, stop, position size, paper/live)
- `backtest.py` — replays history and compares the strategy to SPY
- `dip_bot.py` — the live bot (paper mode by default)

## 1. Install (once)
```
pip install -r requirements.txt
```

## 2. Backtest
```
python backtest.py              # current settings vs SPY
python backtest.py --optimize   # try 80 setting combos
```
Results print on screen; trades save to `backtest_trades.csv`.

## Trend Bot (current live strategy)
```
caffeinate -i python3 trend_bot.py   # runs daily
python3 trend_bot.py --status        # show signal, no trades
```
Holds QQQ while above its 200-day average, cash when below. Settings: TREND_* in config.py.

## Compare strategies (before and after tax)
```
python3 compare.py
python3 compare.py --watch=QQQ
```

## Dashboard (good-looking web page)
```
streamlit run dashboard.py
```
Opens in your browser. Backtest Lab has sliders to try settings live; Live Account shows your Alpaca account once keys are set.

## 3. Paper trade
1. Sign up at alpaca.markets → Paper Trading → generate API key + secret.
2. Set keys:
   - Mac/Linux: `export ALPACA_KEY="..."` and `export ALPACA_SECRET="..."`
   - Windows: `set ALPACA_KEY=...` and `set ALPACA_SECRET=...`
3. Run `python dip_bot.py` before 6:30am Arizona time. Log goes to `dip_bot.log`.

## 4. Go live (after 2–3 weeks of good paper results)
1. Open and fund an Alpaca live account; generate live keys.
2. In `config.py`, set `PAPER = False`.
3. Consider `DOLLARS_PER_TRADE = 500` for the first week.

Never put API keys in the code or share them.
