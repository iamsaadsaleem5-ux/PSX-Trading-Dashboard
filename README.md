# PSX Hybrid Signal Dashboard

A working Streamlit starter dashboard with two honest data pathways:
- **Automatic daily:** psxdata public REST API for selected symbols, daily OHLCV. This is NOT 5-minute data.
- **Manual 5-minute:** Upload genuine intraday OHLCV candles with timezone-aware timestamps.
- **Hybrid:** Show both modes side-by-side, clearly labeled by source and timeframe.

## Run locally

```bash
python -m pip install -r requirements.txt
streamlit run app.py
```

## Deploy online

1. Create a private or public GitHub repository with `app.py` and `requirements.txt`.
2. In Streamlit Community Cloud, create an app pointing to `app.py`, subject to the service's current free-tier eligibility.
3. No API key is needed for the public daily endpoint, but it can rate-limit, fail or return cached data.
4. Upload a genuine 5-minute CSV in the browser for intraday signals.

## Manual CSV format

```csv
DateTime,Symbol,Open,High,Low,Close,Volume
2026-12-03T09:30:00+05:00,MARI,718.00,719.00,717.50,718.50,12000
2026-12-03T09:35:00+05:00,MARI,718.50,720.00,718.00,719.40,18000
```

At least 50 **actual completed** 5-minute bars per symbol are required. The two rows above only illustrate the format, not actual prices. Do not upload daily data as 5-minute candles.

## Limits and safety

- The automatic API offers daily history, not intraday bars.
- Full-market auto-scanning is not enabled because of API limits and usage permissions. The app caps each selected batch at 30 symbols.
- A public live/delayed 5-minute all-stock dashboard needs a suitable authorized data feed and backend. Free website viewing does not grant redistribution rights.
- Signals are educational EMA/RSI rules; targets use ATR 1R/2R. Not an AI-trained forecast or investment advice.
