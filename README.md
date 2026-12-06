# PSX Pro V4 -> Portfolio V5 Add-on

This is a **non-destructive add-on** for your existing working V4 Streamlit app. Do not replace `app.py` with a new unrelated version.

## Installation
1. In your GitHub repository's main folder, upload **portfolio.py**.
2. Open the existing **app.py**, scroll to the very bottom and add these two lines on new lines (no indentation):

```python
from portfolio import render_portfolio
render_portfolio()
```

3. Commit both changes. Streamlit Community Cloud will redeploy. No new dependencies are needed.
4. Scroll to the bottom of the dashboard, below the existing tabs, to find **My Portfolio | Existing Holdings**.
5. Add your real holdings: Symbol, Purchase Date, Purchase Price, Quantity, optional Initial Stop and Highest Since Entry. Download holdings CSV to save them, because data is not persisted to a server.
6. In Scanner, select and analyze each held symbol. Then My Portfolio will use the most recent **analyzed** price, support and ATR from that same session. It will show a warning for missing prices.

## How stop references work
- Technical stop reference = max(0, 20-candle support - ATR multiplier * ATR).
- Trailing stop reference = user-provided verified high since entry * (1 - trailing percent).
- Initial stop is the user's own stop and is never silently replaced.
- The app shows all three separately so the user can review rather than blindly apply the most aggressive level.
- Stops are calculated even when the stock's new-entry signal is WAIT.

## Important limitations
- No automatic broker integration, live portfolio sync, or server-side storage.
- Prices come from the last completed candle previously analyzed in Scanner, not from a new live quote.
- Risk references are not guaranteed fills or financial advice.
- Exit-cost calculation is an estimate and excludes tax specifics.
- Never upload credentials or personal account details into GitHub.
