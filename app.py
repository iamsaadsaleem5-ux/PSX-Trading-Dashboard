import os
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import requests
import streamlit as st

API = "https://psxdata-api.fastapicloud.dev"
PKT = timezone(timedelta(hours=5))

st.set_page_config(page_title="PSX Hybrid Scanner", page_icon="📈", layout="wide")
st.title("📈 PSX Hybrid Signal Dashboard")
st.caption("Automatic daily / pyPSX 5-minute / manual 5-minute / hybrid | Signals only, no orders")


@st.cache_data(ttl=1800, show_spinner=False)
def symbols():
    response = requests.get(f"{API}/stocks", timeout=25)
    response.raise_for_status()
    payload = response.json()
    raw = payload.get("data", []) if isinstance(payload, dict) else payload
    if not isinstance(raw, list):
        raise ValueError("Unexpected symbols response")
    result = set()
    for item in raw:
        value = item if isinstance(item, str) else item.get("symbol", "") if isinstance(item, dict) else ""
        if value:
            result.add(str(value).strip().upper())
    return sorted(result)


@st.cache_data(ttl=1800, show_spinner=False)
def daily(symbol, days):
    end = datetime.now(PKT).date()
    start = end - timedelta(days=days)
    response = requests.get(
        f"{API}/stocks/{symbol}/historical",
        params={"start": start.isoformat(), "end": end.isoformat()},
        timeout=35,
    )
    response.raise_for_status()
    payload = response.json()
    raw = payload.get("data", [])
    if not isinstance(raw, list):
        raise ValueError("Unexpected daily data format")
    return pd.DataFrame(raw), payload.get("meta", {})


def clean(data, symbol=None, assume_pkt_for_naive=False):
    frame = pd.DataFrame(data).copy()
    if frame.empty:
        return pd.DataFrame(columns=["DateTime", "Symbol", "Open", "High", "Low", "Close", "Volume"])
    frame.columns = [str(col).strip().lower() for col in frame.columns]
    if "datetime" not in frame.columns:
        if "date" in frame.columns:
            frame = frame.rename(columns={"date": "datetime"})
        elif isinstance(data, pd.DataFrame) and isinstance(data.index, pd.DatetimeIndex):
            frame["datetime"] = data.index
        else:
            raise ValueError("DateTime/date column missing")
    if "symbol" not in frame.columns:
        if not symbol:
            raise ValueError("Symbol column missing")
        frame["symbol"] = symbol
    needed = ["datetime", "symbol", "open", "high", "low", "close", "volume"]
    missing = [col for col in needed if col not in frame.columns]
    if missing:
        raise ValueError("Missing columns: " + ", ".join(missing))
    frame = frame[needed].rename(columns={
        "datetime": "DateTime", "symbol": "Symbol", "open": "Open",
        "high": "High", "low": "Low", "close": "Close", "volume": "Volume",
    })
    frame["Symbol"] = frame["Symbol"].astype(str).str.strip().str.upper()
    raw_time = frame["DateTime"]
    # pyPSX may return naive PKT times; document this assumption rather than silently treating them as UTC.
    if assume_pkt_for_naive:
        def localize(value):
            parsed = pd.Timestamp(value)
            if pd.isna(parsed):
                return pd.NaT
            return parsed.tz_localize(PKT) if parsed.tzinfo is None else parsed.tz_convert(timezone.utc)
        frame["DateTime"] = pd.to_datetime(raw_time.map(localize), utc=True, errors="coerce")
    else:
        frame["DateTime"] = pd.to_datetime(raw_time, utc=True, errors="coerce")
    for col in ["Open", "High", "Low", "Close", "Volume"]:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame.dropna(subset=needed if "datetime" in frame.columns else ["DateTime", "Symbol", "Open", "High", "Low", "Close", "Volume"])
    valid = (
        (frame[["Open", "High", "Low", "Close"]] > 0).all(axis=1)
        & (frame["Volume"] >= 0)
        & (frame["Low"] <= frame[["Open", "Close"]].min(axis=1))
        & (frame["High"] >= frame[["Open", "Close"]].max(axis=1))
        & (frame["High"] >= frame["Low"])
    )
    frame = frame.loc[valid].sort_values(["Symbol", "DateTime"])
    if frame.duplicated(["Symbol", "DateTime"]).any():
        raise ValueError("Duplicate Symbol/DateTime detected")
    return frame


def indicators(frame):
    closes = frame["Close"].reset_index(drop=True)
    ema9 = closes.ewm(span=9, adjust=False).mean().iloc[-1]
    ema21 = closes.ewm(span=21, adjust=False).mean().iloc[-1]
    changes = closes.diff()
    gains = changes.clip(lower=0)
    losses = (-changes).clip(lower=0)
    avg_gain = gains.iloc[1:15].mean()
    avg_loss = losses.iloc[1:15].mean()
    for i in range(15, len(closes)):
        avg_gain = (avg_gain * 13 + gains.iloc[i]) / 14
        avg_loss = (avg_loss * 13 + losses.iloc[i]) / 14
    rsi = 50 if avg_gain == 0 and avg_loss == 0 else 100 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)
    prev = frame["Close"].shift(1)
    true_range = pd.concat([
        frame["High"] - frame["Low"],
        (frame["High"] - prev).abs(),
        (frame["Low"] - prev).abs(),
    ], axis=1).max(axis=1).iloc[1:]
    atr = true_range.iloc[:14].mean()
    for value in true_range.iloc[14:]:
        atr = (atr * 13 + value) / 14
    return float(ema9), float(ema21), float(rsi), float(atr)


def scan(data, source):
    rows = []
    for sym, group in data.groupby("Symbol", sort=True):
        group = group.sort_values("DateTime").reset_index(drop=True)
        if len(group) < 50:
            continue
        ema9, ema21, rsi, atr = indicators(group)
        close = float(group["Close"].iloc[-1])
        risk = atr * 1.5
        signal = "BUY" if ema9 > ema21 and 50 <= rsi <= 70 else "SELL" if ema9 < ema21 and rsi < 50 else "HOLD"
        support = float(group["Low"].tail(20).min())
        resistance = float(group["High"].tail(20).max())
        if signal == "BUY":
            zone = f"{max(0, close - .25 * atr):.2f} - {close + .25 * atr:.2f}"
            level1, level2, stop = close + risk, close + 2 * risk, max(0, close - risk)
        elif signal == "SELL":
            zone = f"{max(0, close - .25 * atr):.2f} - {close + .25 * atr:.2f}"
            level1, level2, stop = max(0, close - risk), max(0, close - 2 * risk), close + risk
        else:
            zone, level1, level2, stop = "No new entry", support, resistance, np.nan
        rows.append({
            "Symbol": sym, "Source": source, "Last_Bar": group["DateTime"].iloc[-1],
            "Close": round(close, 2), "Signal": signal, "Entry_Exit_Zone": zone,
            "Level_1": round(level1, 2), "Level_2": round(level2, 2),
            "Stop_Invalidation": round(stop, 2) if pd.notna(stop) else None,
            "Support": round(support, 2), "Resistance": round(resistance, 2),
            "RSI14": round(rsi, 1), "EMA9": round(ema9, 2),
            "EMA21": round(ema21, 2), "ATR14": round(atr, 2),
        })
    return pd.DataFrame(rows)


@st.cache_data(ttl=300, show_spinner=False)
def pypsx_intraday(symbol):
    import pypsx
    return pypsx.get_intraday(symbol, period="5d", interval="5m")


def setup_pypsx():
    key_id = st.secrets.get("PYPSX_API_KEY_ID", "")
    secret = st.secrets.get("PYPSX_API_SECRET_KEY", "")
    if not key_id or not secret:
        raise ValueError("pyPSX credentials missing in Streamlit Secrets")
    os.environ["PYPSX_API_KEY_ID"] = str(key_id)
    os.environ["PYPSX_API_SECRET_KEY"] = str(secret)


mode = st.radio("Data mode", [
    "Automatic daily (free public API)",
    "Automatic 5-minute (pyPSX)",
    "Manual 5-minute CSV",
    "Hybrid (daily auto + manual 5-minute)",
], horizontal=True)
st.info("Daily API is not intraday. pyPSX 5-minute mode needs your saved Secrets and provider access. Manual CSV remains available.")
with st.sidebar:
    st.header("Stocks")
    try:
        universe = symbols()
        st.success(f"{len(universe)} available symbols")
    except Exception as error:
        universe = []
        st.warning(f"Symbol listing unavailable: {error}")
    defaults = [s for s in ["MARI", "CNERGY", "PRL", "NRL", "PSO", "UBL", "MEBL", "FFC"] if s in universe]
    selected = st.multiselect("Choose symbols", universe, default=defaults)
    days = st.slider("Daily lookback (calendar days)", 75, 365, 180, 15)
    st.caption("Automatic scanning is batch-limited. Full PSX coverage depends on provider quota and permission.")

manual_mode = mode in ["Manual 5-minute CSV", "Hybrid (daily auto + manual 5-minute)"]
uploaded = st.file_uploader("Upload 5-minute CSV: DateTime,Symbol,Open,High,Low,Close,Volume", type="csv") if manual_mode else None
if st.button("Analyze data", type="primary"):
    outputs = []
    if mode == "Automatic 5-minute (pyPSX)":
        try:
            setup_pypsx()
            if not selected:
                st.warning("Select a stock in the sidebar first")
            for sym in selected[:5]:
                try:
                    with st.spinner(f"Loading {sym} 5-minute data..."):
                        raw = pypsx_intraday(sym)
                        if raw is None or len(raw) == 0:
                            st.warning(f"{sym}: no 5-minute data returned")
                            continue
                        data = clean(raw, symbol=sym, assume_pkt_for_naive=True)
                        if data.empty:
                            st.warning(f"{sym}: no valid candles")
                            continue
                        now = pd.Timestamp.now(tz=timezone.utc)
                        data = data[data["DateTime"] + pd.Timedelta(minutes=5) <= now]
                        result = scan(data, "AUTO 5M")
                        if result.empty:
                            st.warning(f"{sym}: fewer than 50 completed 5-minute candles")
                        else:
                            outputs.append(result)
                except Exception as error:
                    st.error(f"{sym}: {error}")
        except Exception as error:
            st.error(f"pyPSX setup: {error}")

    if mode in ["Automatic daily (free public API)", "Hybrid (daily auto + manual 5-minute)"]:
        if not selected:
            st.warning("Select a stock for daily analysis")
        else:
            with st.spinner("Loading daily data..."):
                for sym in selected[:30]:
                    try:
                        raw, meta = daily(sym, days)
                        data = clean(raw, symbol=sym)
                        result = scan(data, "AUTO DAILY")
                        if result.empty:
                            st.warning(f"{sym}: fewer than 50 valid daily bars")
                        else:
                            outputs.append(result)
                        if meta.get("cached"):
                            st.caption(f"{sym}: cached API response, check date")
                    except Exception as error:
                        st.warning(f"{sym}: {error}")

    if manual_mode:
        if uploaded is None:
            if mode == "Manual 5-minute CSV":
                st.warning("Upload a 5-minute CSV first")
        else:
            try:
                data = clean(pd.read_csv(uploaded), assume_pkt_for_naive=True)
                local = data["DateTime"].dt.tz_convert(PKT)
                if not ((local.dt.minute % 5 == 0) & (local.dt.second == 0)).all():
                    raise ValueError("5-minute candle timestamps must align to 5-minute boundaries")
                now = pd.Timestamp.now(tz=timezone.utc)
                data = data[data["DateTime"] + pd.Timedelta(minutes=5) <= now]
                result = scan(data, "MANUAL 5M")
                if result.empty:
                    st.warning("At least 50 valid completed candles are required per stock")
                else:
                    outputs.append(result)
            except Exception as error:
                st.error(f"Upload error: {error}")

    if outputs:
        st.session_state["results"] = pd.concat(outputs, ignore_index=True)
    else:
        st.session_state.pop("results", None)

if "results" in st.session_state:
    result = st.session_state["results"]
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Analyzed rows", len(result))
    col2.metric("BUY", int((result.Signal == "BUY").sum()))
    col3.metric("SELL", int((result.Signal == "SELL").sum()))
    col4.metric("HOLD", int((result.Signal == "HOLD").sum()))
    st.dataframe(result, use_container_width=True, hide_index=True)
    st.download_button("Download signals CSV", result.to_csv(index=False).encode(), "PSX_hybrid_signals.csv", "text/csv")
    st.warning("Signals and ATR targets are rule-based references, not forecasts. SELL levels are downside references, not short-selling instructions. Check freshness and source before trading.")

st.divider()
st.caption("No orders are placed. 5-minute API access and rate limits depend on pyPSX. No missing prices are invented.")
