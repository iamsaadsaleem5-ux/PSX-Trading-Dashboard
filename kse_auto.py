"""Fail-closed automatic KSE-100 regime verification via pypsx.

Diagnostic edition: reports the last five returned index dates when freshness fails.
No trading permission is granted on missing, stale, or future-dated data.
"""
from datetime import datetime, timedelta, timezone
import os
import pandas as pd
import streamlit as st


def normalize(raw):
    d = pd.DataFrame(raw).copy()
    if d.empty:
        raise ValueError('Index history empty')
    d.columns = [str(c).strip().lower() for c in d.columns]
    date = next((c for c in ('datetime', 'date', 'timestamp') if c in d), None)
    close = next((c for c in ('close', 'value', 'level') if c in d), None)
    if not date or not close:
        raise ValueError(f'Unexpected index columns: {list(d.columns)}')
    d['date'] = pd.to_datetime(d[date], utc=True, errors='coerce')
    d['close'] = pd.to_numeric(d[close], errors='coerce')
    d = d.dropna(subset=['date', 'close'])
    d = d[d.close > 0].sort_values('date').drop_duplicates('date')
    if len(d) < 60:
        raise ValueError(f'Fewer than 60 index bars ({len(d)} returned)')
    return d


@st.cache_data(ttl=1800, show_spinner=False)
def _get_index():
    import pypsx
    start = (datetime.now(timezone.utc).date() - timedelta(days=180)).isoformat()
    return normalize(pypsx.get_index_history('KSE100', start=start))


def automatic_regime():
    key = st.secrets.get('PYPSX_API_KEY_ID', '')
    secret = st.secrets.get('PYPSX_API_SECRET_KEY', '')
    if not key or not secret:
        raise ValueError('pyPSX credentials missing in Streamlit Secrets')
    os.environ['PYPSX_API_KEY_ID'] = str(key)
    os.environ['PYPSX_API_SECRET_KEY'] = str(secret)
    d = _get_index()
    latest = d.iloc[-1]
    age = (pd.Timestamp.now(tz='UTC') - latest['date']).total_seconds() / 86400
    if age > 5 or age < -0.5:
        dates = ', '.join(d['date'].dt.strftime('%Y-%m-%d %H:%M UTC').tail(5).tolist())
        raise ValueError(
            f'Index data stale or future dated: {age:.1f} days. '
            f'Latest five returned index timestamps: {dates}. '
            f'Bars returned: {len(d)}. BUY remains blocked.'
        )
    ema20 = float(d.close.ewm(span=20, adjust=False).mean().iloc[-1])
    ema50 = float(d.close.ewm(span=50, adjust=False).mean().iloc[-1])
    bullish = float(latest['close']) > ema20 > ema50
    return bullish, {
        'Date': str(latest['date'].date()),
        'KSE100 Close': round(float(latest['close']), 2),
        'EMA20': round(ema20, 2),
        'EMA50': round(ema50, 2),
        'Regime': 'BULLISH' if bullish else 'BEARISH / MIXED',
    }
