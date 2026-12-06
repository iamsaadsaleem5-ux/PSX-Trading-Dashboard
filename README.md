# PSX Pro V4 Chart Upgrade

Replace `app.py` and `requirements.txt` in the existing GitHub PSX-Trading-Dashboard repository. Commit changes, then refresh the Streamlit deployment. Keep pyPSX keys in Streamlit Secrets only.

## New chart capabilities
- Timeframe selector: 5m, 15m, 1H, Daily (only where enough genuine bars exist).
- Gap-free display toggle using ordinal candle positions, without inventing or changing prices.
- Support and resistance lines, plus targets and stop/invalidation on 5m chart when a directional signal exists.
- Volume bars and RSI subplot.
- EMA9 and EMA21 overlays.
- Existing scanner, manual CSV fallback, simple EMA backtest, options payoff simulator and learning tab retained.

## Manual data
Use CSV columns `DateTime,Symbol,Open,High,Low,Close,Volume` with real 5-minute candles, timestamped in PKT or with timezone offset. At least 50 completed candles per symbol. Naive timestamps are assumed PKT.

## Caveats
- pyPSX authentication/quotas have not been tested in this environment. Earlier screenshots showed data, but current deployment is not directly accessible here.
- Full PSX continuous 5-minute scanning is not available; automatic scan is capped at 5 symbols per run.
- The chart intentionally does not draw historical BUY/SELL markers because the existing scanner only computes the latest signal. Generating trustworthy historical markers requires a no-lookahead backtest.
- Chart levels are mathematical reference prices, not price predictions or trading advice.
