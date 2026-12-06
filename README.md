# PSX Multi-Timeframe Dashboard

Replace `app.py` and `requirements.txt` in your existing GitHub repository with these files, then commit. Streamlit Community Cloud will redeploy.

## Modes
- Automatic 5-minute (pyPSX): fetch 5-minute candles, then construct completed 15-minute and 1-hour bars.
- Manual 5-minute CSV: upload real 5-minute OHLCV bars for one or more stocks.
- Hybrid: try pyPSX first, fall back to manual 5-minute candles for unavailable symbols.
- Automatic daily only: existing public daily API for daily trend checks.

All MTF modes request separate daily historical data from the public daily API. **Strong BUY** requires all four timeframes bullish; **SELL / EXIT** requires all four bearish; otherwise **WAIT**. Missing 1-hour or daily history always results in WAIT. No fake candles or recommendations.

## CSV format
`DateTime,Symbol,Open,High,Low,Close,Volume`

Use timestamp with timezone, e.g. `2026-12-03T09:30:00+05:00`, and one row per genuine completed five-minute candle. At least 50 5-minute candles per symbol are needed, but 1-hour confirmation needs at least 15 full hourly candles (typically several trading days). Incomplete 15-minute and hourly bins are excluded.

## Credentials
Keep `PYPSX_API_KEY_ID` and `PYPSX_API_SECRET_KEY` only in Streamlit App Settings > Secrets. Do not commit keys. If earlier screenshots exposed keys, revoke and regenerate them.

## Limitations
- pyPSX free-plan availability, API authentication and rate limits are not validated here.
- The app is a signal dashboard, not an automated trading system.
- Market sessions, partial sessions, corporate actions and holidays require additional validation for production use.
- Multi-timeframe rules are an implementation inspired by the chart-reading concepts, not a verbatim strategy from the video.
