# PSX Pro V3 Upgrade

Replace `app.py` and `requirements.txt` in your existing GitHub PSX-Trading-Dashboard repository. Commit changes, then let Streamlit redeploy. Existing Streamlit Secrets remain unchanged.

## New
- Candlestick pattern recognition: Doji, Hammer-shaped, Inverted Hammer-shaped, Marubozu-like, plus two-candle engulfing.
- Price action: support/resistance, breakout/breakdown, volume ratio, VWAP.
- Technicals: EMA, RSI, MACD histogram, ATR, Bollinger Bands, ADX.
- Multi-timeframe daily/1h/15m/5m confirmation and transparent bullish checklist score (NOT a probability).
- Candlestick chart, simple cost-adjusted EMA crossover backtest with trade-equity curve and drawdown, generic option payoff simulator, pattern learning guide.
- Automatic pyPSX 5-minute, manual CSV fallback, hybrid and daily-only modes.

## CSV columns
`DateTime,Symbol,Open,High,Low,Close,Volume`
Use real five-minute candles and timestamps with timezone, e.g. `2026-12-03T09:30:00+05:00`. Minimum 50 completed 5-minute candles per symbol; higher timeframe confirmations need additional history. Naive timestamps are assumed PKT.

## Limitations
- pyPSX authentication is not tested; earlier user's `Invalid paper API secret` issue may persist. Keys belong only in Streamlit Secrets, never GitHub. Regenerate any exposed credentials.
- Automatic 5-minute requests are capped at 5 symbols/run. Whole-market continuous scanning is not yet supported or licensed.
- Backtest is simplified, not a full event-driven portfolio simulator. It tests a simple EMA crossover, not the combined MTF signal; the cost assumption is configurable.
- Candlestick rules are educational interpretations of single-candle concepts, not exact transcriptions of the video.
- No orders are placed. No guaranteed signals or profits.
