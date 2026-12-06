# PSX Pro Dashboard Upgrade

## Install in your existing Streamlit app
1. Download and extract the ZIP.
2. In your GitHub `PSX-Trading-Dashboard` repository replace **app.py** and **requirements.txt** with the files from this ZIP. `README.md` is optional.
3. Commit. Streamlit Community Cloud redeploys automatically.
4. Keep `PYPSX_API_KEY_ID` and `PYPSX_API_SECRET_KEY` in Streamlit Secrets only. Never put actual values in GitHub.
5. Select MARI first, choose Automatic 5m, and click Analyze. If pyPSX authentication fails, use Manual 5m CSV or Daily-only fallback.

## Included
- Four modes: automatic pyPSX 5-minute, manual CSV, hybrid, daily-only.
- Multi-timeframe daily/1h/15m/5m trend, EMA9/21, RSI14, MACD histogram, ATR14, sample VWAP, volume ratio, candlestick engulfing, breakouts, support/resistance, transparent 100-point heuristic score.
- Strong Buy / Sell-Exit / Wait, ATR levels and export.
- Plotly 5-minute candlestick chart and EMA overlays.
- Basic EMA crossover historical backtest (before costs), plus generic option expiration payoff simulator.

## Data format
`DateTime,Symbol,Open,High,Low,Close,Volume`
Use real five-minute OHLCV data with timestamp and timezone, e.g. `2026-12-03T09:30:00+05:00`. At least 50 completed bars per symbol. For higher-timeframe confirmation, substantially more bars may be required. Naive timestamps are assumed to be Pakistan time.

## Limitations
- pyPSX 5m API access has not been authenticated in this environment. Earlier user testing returned `Invalid paper API secret`; regenerate exposed credentials privately and verify environment/key mapping with the provider.
- Full PSX continuous 5-minute scan is **not** enabled; automatic mode is capped at 5 stocks per run, daily fallback at 30.
- Daily and 5-minute sources may be stale; the displayed last-bar timestamp must be checked.
- No trained AI, order execution, guaranteed targets, verified option-chain prices, or real-time all-market feed.
- Multi-timeframe signals are custom rules inspired by chart-reading concepts, not an exact implementation of any course.
- Backtest is simplified and excludes transaction costs, slippage, execution constraints, and corporate actions. Do not use results as evidence of live profitability.
