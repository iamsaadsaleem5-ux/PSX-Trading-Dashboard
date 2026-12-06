import os
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd
import requests
import streamlit as st

PKT = timezone(timedelta(hours=5))
API = 'https://psxdata-api.fastapicloud.dev'
COLS = ['DateTime', 'Symbol', 'Open', 'High', 'Low', 'Close', 'Volume']
st.set_page_config(page_title='PSX Multi-Timeframe Scanner', page_icon='📈', layout='wide')
st.title('📈 PSX Multi-Timeframe Signal Dashboard')
st.caption('5m execution • 15m confirmation • 1h trend • Daily context • no automatic trading')

@st.cache_data(ttl=1800)
def symbols():
    r = requests.get(API + '/stocks', timeout=25)
    r.raise_for_status()
    body = r.json()
    items = body.get('data', []) if isinstance(body, dict) else body
    return sorted({str(x if isinstance(x, str) else x.get('symbol', '')).strip().upper() for x in items if isinstance(x, (str, dict)) and str(x).strip()})

@st.cache_data(ttl=1800)
def daily(symbol, days=240):
    end = datetime.now(PKT).date()
    start = end - timedelta(days=days)
    r = requests.get(f'{API}/stocks/{symbol}/historical', params={'start': str(start), 'end': str(end)}, timeout=35)
    r.raise_for_status()
    payload = r.json()
    return pd.DataFrame(payload.get('data', [])), payload.get('meta', {})

@st.cache_data(ttl=300)
def intraday(symbol):
    import pypsx
    return pypsx.get_intraday(symbol, period='5d', interval='5m')

def authenticate():
    key = st.secrets.get('PYPSX_API_KEY_ID', '')
    secret = st.secrets.get('PYPSX_API_SECRET_KEY', '')
    if not key or not secret:
        raise ValueError('pyPSX credentials missing in Streamlit Secrets')
    os.environ['PYPSX_API_KEY_ID'] = str(key)
    os.environ['PYPSX_API_SECRET_KEY'] = str(secret)

def clean(raw, symbol=None, naive_timezone=PKT):
    df = pd.DataFrame(raw).copy()
    if df.empty:
        return pd.DataFrame(columns=COLS)
    if isinstance(raw, pd.DataFrame) and isinstance(raw.index, pd.DatetimeIndex) and 'datetime' not in [str(c).lower() for c in raw.columns]:
        df['datetime'] = raw.index.to_list()
    df.columns = [str(c).strip().lower() for c in df.columns]
    if 'datetime' not in df and 'date' in df:
        df = df.rename(columns={'date': 'datetime'})
    if 'symbol' not in df and symbol:
        df['symbol'] = symbol
    needed = [c.lower() for c in COLS]
    missing = [c for c in needed if c not in df]
    if missing:
        raise ValueError('Missing columns: ' + ', '.join(missing))
    df = df[needed].copy()
    def parse_timestamp(value):
        try:
            ts = pd.Timestamp(value)
            if pd.isna(ts):
                return pd.NaT
            if ts.tzinfo is None:
                ts = ts.tz_localize(naive_timezone)
            return ts.tz_convert('UTC')
        except (ValueError, TypeError):
            return pd.NaT
    df['datetime'] = pd.to_datetime(df['datetime'].map(parse_timestamp), utc=True, errors='coerce')
    df['symbol'] = df['symbol'].astype(str).str.upper().str.strip()
    for col in ['open', 'high', 'low', 'close', 'volume']:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    df = df.dropna(subset=needed)
    good = ((df[['open','high','low','close']] > 0).all(axis=1) & (df.volume >= 0) &
            (df.low <= df[['open','close']].min(axis=1)) & (df.high >= df[['open','close']].max(axis=1)))
    df = df[good].rename(columns=dict(zip(needed, COLS))).sort_values(['Symbol','DateTime'])
    if df.duplicated(['Symbol','DateTime']).any():
        raise ValueError('Duplicate symbol/timestamp in data')
    return df

def completed_five_min(df):
    if df.empty:
        return df
    local = df.DateTime.dt.tz_convert(PKT)
    aligned = (local.dt.minute % 5 == 0) & (local.dt.second == 0)
    if not aligned.all():
        raise ValueError('5-minute candle timestamps must be aligned to five-minute boundaries (PKT).')
    now = pd.Timestamp.now(tz='UTC')
    return df[df.DateTime + pd.Timedelta(minutes=5) <= now].copy()

def resample_bars(df, minutes):
    # Group within each PKT trading date, avoiding bars spanning overnight gaps.
    data = df.copy()
    data['local'] = data.DateTime.dt.tz_convert(PKT)
    data['session'] = data.local.dt.date
    frames = []
    for _, day in data.groupby('session'):
        day = day.set_index('local').sort_index()
        # Anchor bins to PKT clock, never mix trading sessions.
        bars = day.resample(f'{minutes}min', origin='start_day', label='left', closed='left').agg(
            {'Open':'first','High':'max','Low':'min','Close':'last','Volume':'sum'})
        counts = day.Close.resample(f'{minutes}min', origin='start_day', label='left', closed='left').count()
        # Only full bars built from the expected number of five-minute candles.
        bars = bars[counts == minutes // 5].dropna(subset=['Open','Close'])
        if not bars.empty:
            bars['DateTime'] = bars.index.tz_convert('UTC')
            frames.append(bars.reset_index(drop=True)[['DateTime','Open','High','Low','Close','Volume']])
    return pd.concat(frames, ignore_index=True).sort_values('DateTime') if frames else pd.DataFrame(columns=['DateTime','Open','High','Low','Close','Volume'])

def stats(df, min_bars=30):
    if len(df) < min_bars:
        return None
    closes = df.Close.reset_index(drop=True)
    e9 = float(closes.ewm(span=9, adjust=False).mean().iloc[-1])
    e21 = float(closes.ewm(span=21, adjust=False).mean().iloc[-1])
    change = closes.diff()
    up, down = change.clip(lower=0), (-change).clip(lower=0)
    gain, loss = up.iloc[1:15].mean(), down.iloc[1:15].mean()
    for i in range(15, len(df)):
        gain = (gain*13 + up.iloc[i])/14
        loss = (loss*13 + down.iloc[i])/14
    rsi = 50.0 if gain == 0 and loss == 0 else 100.0 if loss == 0 else 100-100/(1+gain/loss)
    prev = df.Close.shift(1)
    tr = pd.concat([df.High-df.Low, (df.High-prev).abs(), (df.Low-prev).abs()], axis=1).max(axis=1).iloc[1:]
    atr = tr.iloc[:14].mean()
    for val in tr.iloc[14:]:
        atr = (atr*13 + val)/14
    trend = 'BULLISH' if e9 > e21 and rsi >= 50 else 'BEARISH' if e9 < e21 and rsi < 50 else 'NEUTRAL'
    return {'trend':trend,'rsi':round(rsi,1),'ema9':round(e9,2),'ema21':round(e21,2),'atr':float(atr)}

def analyze_symbol(symbol, five, daily_bars=None, source='MANUAL 5M'):
    five = five.sort_values('DateTime').reset_index(drop=True)
    if len(five) < 50:
        return None, 'Fewer than 50 completed 5-minute candles'
    m15, h1 = resample_bars(five, 15), resample_bars(five, 60)
    s5, s15, s60 = stats(five), stats(m15), stats(h1, min_bars=15)
    sd = stats(daily_bars) if daily_bars is not None and len(daily_bars) >= 30 else None
    # Require all four independent timeframes for strong signals; never assume missing context is bullish.
    higher = [sd, s60, s15]
    ready = all(x is not None for x in higher)
    bull = ready and all(x['trend']=='BULLISH' for x in higher) and s5['trend']=='BULLISH' and 50<=s5['rsi']<=70
    bear = ready and all(x['trend']=='BEARISH' for x in higher) and s5['trend']=='BEARISH'
    signal = 'STRONG BUY' if bull else 'SELL / EXIT' if bear else 'WAIT'
    close = float(five.Close.iloc[-1]);risk = 1.5*s5['atr']
    support = float(five.Low.tail(20).min());resistance = float(five.High.tail(20).max())
    if signal=='STRONG BUY':
        entry=f'{max(0,close-.25*s5["atr"]):.2f} - {close+.25*s5["atr"]:.2f}'
        t1,t2,stop = close+risk,close+2*risk,max(0,close-risk)
    elif signal=='SELL / EXIT':
        entry=f'{max(0,close-.25*s5["atr"]):.2f} - {close+.25*s5["atr"]:.2f}'
        t1,t2,stop = max(0,close-risk),max(0,close-2*risk),close+risk
    else:
        entry='No new entry';t1,t2,stop = support,resistance,np.nan
    def trend(x): return x['trend'] if x else 'INSUFFICIENT'
    return {'Symbol':symbol,'Source':source,'Last 5m candle':five.DateTime.iloc[-1],
            'Close':round(close,2),'Daily':trend(sd),'1 Hour':trend(s60),
            '15 Minutes':trend(s15),'5 Minutes':trend(s5),'MTF Signal':signal,
            'Entry / Exit Zone':entry,'Level 1':round(t1,2),'Level 2':round(t2,2),
            'Stop / Invalidation':round(stop,2) if np.isfinite(stop) else None,
            'RSI 5m':s5['rsi'],'ATR 5m':round(s5['atr'],2),
            'Support 5m':round(support,2),'Resistance 5m':round(resistance,2)},None

mode = st.radio('Data mode', ['Automatic 5-minute (pyPSX)','Manual 5-minute CSV','Hybrid (auto 5m + manual fallback)','Automatic daily only'], horizontal=True)
st.info('Strong signals require Daily + 1h + 15m + 5m confirmation. If higher timeframe history is insufficient, the signal stays WAIT. Daily bars are fetched separately; intraday candles are never misrepresented as daily history.')
with st.sidebar:
    st.header('Symbols')
    try:
        universe = symbols()
        st.success(f'{len(universe)} symbols in public listing')
    except Exception as e:
        universe=[]
        st.warning(f'Listing unavailable: {e}')
    defaults=[x for x in ['MARI','FFC','PSO'] if x in universe]
    selected=st.multiselect('Select stocks', universe, default=defaults)
    st.caption('5-minute API test limited to five symbols per run; full PSX scanning requires provider capacity and permission.')

uploaded=st.file_uploader('Fallback 5-minute OHLCV CSV (DateTime,Symbol,Open,High,Low,Close,Volume)',type='csv') if mode in ['Manual 5-minute CSV','Hybrid (auto 5m + manual fallback)'] else None
if st.button('Analyze data', type='primary'):
    rows=[]
    manual=pd.DataFrame(columns=COLS)
    if uploaded is not None:
        try:
            manual=completed_five_min(clean(pd.read_csv(uploaded)))
        except Exception as e:
            st.error(f'CSV validation: {e}')
    if mode=='Automatic daily only':
        daily_rows=[]
        for sym in selected[:30]:
            try:
                raw,meta=daily(sym)
                bars=clean(raw,sym)
                s=stats(bars)
                if s:
                    daily_rows.append({'Symbol':sym,'Source':'DAILY ONLY','Last date':bars.DateTime.iloc[-1],
                                       'Daily trend':s['trend'],'RSI14':s['rsi'],'EMA9':s['ema9'],'EMA21':s['ema21']})
            except Exception as e:
                st.warning(f'{sym}: {e}')
        if daily_rows:
            st.session_state['daily_results']=pd.DataFrame(daily_rows)
        else:
            st.session_state.pop('daily_results',None)
        st.session_state.pop('mtf_results',None)
    else:
        if mode!='Manual 5-minute CSV':
            try:
                authenticate()
            except Exception as e:
                st.warning(f'pyPSX authentication setup: {e}')
        symbols_to_check = list(selected[:5]) if mode!='Manual 5-minute CSV' else sorted(manual.Symbol.unique().tolist())
        if mode=='Hybrid (auto 5m + manual fallback)':
            symbols_to_check=sorted(set(symbols_to_check)|set(manual.Symbol.unique()))
        for sym in symbols_to_check:
            five=pd.DataFrame(columns=COLS)
            source='AUTO 5M'
            if mode!='Manual 5-minute CSV' and os.environ.get('PYPSX_API_KEY_ID'):
                try:
                    five=completed_five_min(clean(intraday(sym),sym))
                except Exception as e:
                    st.warning(f'{sym}: automatic 5m unavailable ({e})')
            if len(five)<50 and mode in ['Manual 5-minute CSV','Hybrid (auto 5m + manual fallback)']:
                fallback=manual[manual.Symbol==sym].copy()
                if len(fallback)>len(five):
                    five=fallback;source='MANUAL 5M'
            if len(five)<50:
                st.warning(f'{sym}: insufficient completed 5-minute candles; no signal generated')
                continue
            daily_bars=None
            try:
                raw,meta=daily(sym)
                daily_bars=clean(raw,sym)
            except Exception as e:
                st.warning(f'{sym}: daily context unavailable ({e}); signal will remain WAIT')
            result,issue=analyze_symbol(sym,five,daily_bars,source)
            if result:
                rows.append(result)
            elif issue:
                st.warning(f'{sym}: {issue}')
        if rows:
            st.session_state['mtf_results']=pd.DataFrame(rows)
        else:
            st.session_state.pop('mtf_results',None)
        st.session_state.pop('daily_results',None)

if 'mtf_results' in st.session_state:
    df=st.session_state['mtf_results']
    a,b,c=st.columns(3)
    a.metric('Analyzed',len(df));b.metric('Strong Buy',int((df['MTF Signal']=='STRONG BUY').sum()));c.metric('Sell / Exit',int((df['MTF Signal']=='SELL / EXIT').sum()))
    st.dataframe(df,use_container_width=True,hide_index=True)
    st.download_button('Download MTF signals CSV',df.to_csv(index=False).encode(),'PSX_MTF_signals.csv','text/csv')
if 'daily_results' in st.session_state:
    df=st.session_state['daily_results']
    st.dataframe(df,use_container_width=True,hide_index=True)
    st.download_button('Download daily trends CSV',df.to_csv(index=False).encode(),'PSX_daily_trends.csv','text/csv')
st.caption('Educational rules, not video-exact signals or investment advice. ATR targets are illustrative. Intraday provider access, timestamps, data rights and limits must be verified. No orders are placed.')
