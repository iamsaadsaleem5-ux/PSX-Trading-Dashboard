# PSX Hybrid Dashboard - Corrected

Replace `app.py` and `requirements.txt` in the existing GitHub repository with these files. Your existing Streamlit secrets should remain in **App settings > Secrets**:

- `PYPSX_API_KEY_ID`
- `PYPSX_API_SECRET_KEY`

Do not put actual key values in the repository or screenshots.

After committing, wait for Streamlit to redeploy, select **Automatic 5-minute (pyPSX)**, select **MARI** only, and click **Analyze data**. This mode fetches the last five days of 5-minute candles and requires at least 50 valid completed bars. pyPSX API access and quota are not verified in this environment.

**Other modes:** Automatic daily, manual 5-minute CSV, hybrid daily + manual. The manual CSV columns are `DateTime,Symbol,Open,High,Low,Close,Volume` and should contain 5-minute candle timestamps with `+05:00` offsets.

The pyPSX integration assumes timestamps without timezone are Pakistan local time. Check timestamps against the source before using signals. Daily source data can be cached. Scanning is capped at 5 symbols per 5-minute run and 30 per daily run.
