import os
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

PKT = timezone(timedelta(hours=5))
BASE = 'https://psxdata-api.fastapicloud.dev'
REQUIRED = ['DateTime', 'Symbol', 'Open', 'High', 'Low', 'Close', 'Volume']
st.set_page_config(page_title='PSX Pro Scanner', page_icon='📈', layout='wide')
st.title('📈 PSX Pro | Multi-Timeframe Trading Research')
st.caption('Technical research only • no orders • no invented market data • manual fallback')

@st.cache_data(ttl=1800, show_spinner=False)
def get_symbols():
    r = requests.get(BASE + '/stocks', timeout=25)
    r.raise_for_status()
    data = r.json()
    values = data.get('data', []) if isinstance(data, dict) else data
    if not isinstance(values, list):
        raise ValueError('Unexpected symbol-list response')
    return sorted({(x if isinstance(x, str) else x.get('symbol', '')).strip().upper() for x in values if isinstance(x, (str, dict)) and (x if isinstance(x, str) else x.get('symbol', ''))})

@st.cache_data(ttl=1800, show_spinner=False)
def get_daily(symbol):
    end = datetime.now(PKT).date()
    start = end - timedelta(days=240)
    r = requests.get(f'{BASE}/stocks/{symbol}/historical', params={'start':str(start),'end':str(end)}, timeout=35)
    r.raise_for_status()
    body = r.json()
    return pd.DataFrame(body.get('data', [])), body.get('meta', {})

@st.cache_data(ttl=300, show_spinner=False)
def get_intraday(symbol):
    import pypsx
    return pypsx.get_intraday(symbol, period='5d', interval='5m')

def set_keys():
    a = st.secrets.get('PYPSX_API_KEY_ID', '')
    b = st.secrets.get('PYPSX_API_SECRET_KEY', '')
    if not a or not b:
        raise ValueError('pyPSX credentials not configured in Streamlit Secrets')
    os.environ['PYPSX_API_KEY_ID'] = str(a)
    os.environ['PYPSX_API_SECRET_KEY'] = str(b)

def normalize(raw, symbol=None):
    d = pd.DataFrame(raw).copy()
    if d.empty:
        return pd.DataFrame(columns=REQUIRED)
    if isinstance(raw, pd.DataFrame) and isinstance(raw.index, pd.DatetimeIndex) and 'datetime' not in [str(x).lower() for x in raw.columns]:
        d['datetime'] = raw.index.to_list()
    d.columns = [str(x).strip().lower() for x in d.columns]
    if 'date' in d and 'datetime' not in d:
        d = d.rename(columns={'date':'datetime'})
    if 'symbol' not in d and symbol:
        d['symbol'] = symbol
    need = [x.lower() for x in REQUIRED]
    missing = set(need) - set(d.columns)
    if missing:
        raise ValueError('Missing columns: ' + ', '.join(sorted(missing)))
    d = d[need].copy()
    def timestamp(v):
        try:
            x = pd.Timestamp(v)
            if pd.isna(x): return pd.NaT
            # Explicit assumption for naive timestamps: Pakistan local time.
            return (x.tz_localize(PKT) if x.tzinfo is None else x).tz_convert('UTC')
        except (ValueError, TypeError): return pd.NaT
    d['datetime'] = pd.to_datetime(d['datetime'].map(timestamp), utc=True)
    d['symbol'] = d['symbol'].astype(str).str.strip().str.upper()
    for c in ['open','high','low','close','volume']:
        d[c] = pd.to_numeric(d[c], errors='coerce')
    d = d.dropna(subset=need)
    good = ((d[['open','high','low','close']] > 0).all(axis=1) & (d.volume >= 0) &
            (d.low <= d[['open','close']].min(axis=1)) & (d.high >= d[['open','close']].max(axis=1)))
    d = d.loc[good].rename(columns=dict(zip(need, REQUIRED))).sort_values(['Symbol','DateTime'])
    if d.duplicated(['Symbol','DateTime']).any():
        raise ValueError('Duplicate symbol/timestamp detected')
    return d.reset_index(drop=True)

def completed_5m(d):
    if d.empty: return d
    pkt = d.DateTime.dt.tz_convert(PKT)
    if not ((pkt.dt.minute % 5 == 0) & (pkt.dt.second == 0)).all():
        raise ValueError('5-minute timestamps must be aligned to 5-minute boundaries')
    return d[d.DateTime + pd.Timedelta(minutes=5) <= pd.Timestamp.now(tz='UTC')].copy()

def aggregate(d, mins):
    if d.empty: return d
    d = d.copy()
    d['Local'] = d.DateTime.dt.tz_convert(PKT)
    frames = []
    for _, g in d.groupby(d.Local.dt.date):
        g = g.set_index('Local').sort_index()
        rule = f'{mins}min'
        a = g.resample(rule, origin='start_day', closed='left', label='left').agg(
            {'Open':'first','High':'max','Low':'min','Close':'last','Volume':'sum'})
        counts = g.Close.resample(rule, origin='start_day', closed='left', label='left').count()
        a = a[counts == mins // 5].dropna(subset=['Open','Close'])
        if len(a):
            a['DateTime'] = a.index.tz_convert('UTC')
            frames.append(a.reset_index(drop=True)[['DateTime','Open','High','Low','Close','Volume']])
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=['DateTime','Open','High','Low','Close','Volume'])

def metrics(d, min_bars=30):
    if len(d) < min_bars: return None
    d = d.sort_values('DateTime').reset_index(drop=True)
    c = d.Close
    e9 = c.ewm(span=9, adjust=False).mean()
    e21 = c.ewm(span=21, adjust=False).mean()
    delta = c.diff()
    gain = delta.clip(lower=0).iloc[1:15].mean()
    loss = (-delta).clip(lower=0).iloc[1:15].mean()
    for v in delta.iloc[15:]:
        gain = (13*gain + max(v,0))/14
        loss = (13*loss + max(-v,0))/14
    rsi = 50 if gain == 0 and loss == 0 else 100 if loss == 0 else 100 - 100/(1+gain/loss)
    prev = c.shift(1)
    tr = pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1).iloc[1:]
    atr = tr.iloc[:14].mean()
    for v in tr.iloc[14:]: atr = (13*atr+v)/14
    typical = (d.High+d.Low+d.Close)/3
    vwap = (typical*d.Volume).sum()/d.Volume.sum() if d.Volume.sum()>0 else np.nan
    macd = c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
    hist = macd-macd.ewm(span=9,adjust=False).mean()
    trend = 'BULL' if e9.iloc[-1]>e21.iloc[-1] and rsi>=50 else 'BEAR' if e9.iloc[-1]<e21.iloc[-1] and rsi<50 else 'MIXED'
    return {'trend':trend,'rsi':float(rsi),'atr':float(atr),'ema9':float(e9.iloc[-1]),'ema21':float(e21.iloc[-1]),'vwap':float(vwap),'macd_hist':float(hist.iloc[-1])}

def evaluate(symbol, d5, daily=None, source='MANUAL 5M'):
    d5 = d5.sort_values('DateTime').reset_index(drop=True)
    if len(d5)<50: return None
    a=metrics(d5); b=metrics(aggregate(d5,15),min_bars=15); c=metrics(aggregate(d5,60),min_bars=16)
    day=metrics(daily) if daily is not None else None
    complete=all(x is not None for x in [a,b,c,day])
    bullish=complete and all(x['trend']=='BULL' for x in [a,b,c,day]) and 50<=a['rsi']<=70
    bearish=complete and all(x['trend']=='BEAR' for x in [a,b,c,day])
    signal='STRONG BUY' if bullish else 'SELL / EXIT' if bearish else 'WAIT'
    last=d5.iloc[-1]; close=float(last.Close);atr=a['atr'];risk=atr*1.5
    support=float(d5.Low.tail(20).min());resistance=float(d5.High.tail(20).max())
    vol_avg=d5.Volume.iloc[-21:-1].mean()
    vol_ratio=float(last.Volume/vol_avg) if vol_avg>0 else np.nan
    breakout=close>float(d5.High.iloc[-21:-1].max()) if len(d5)>=21 else False
    breakdown=close<float(d5.Low.iloc[-21:-1].min()) if len(d5)>=21 else False
    candle='Bullish engulfing' if len(d5)>1 and last.Close>last.Open and d5.Close.iloc[-2]<d5.Open.iloc[-2] and last.Close>=d5.Open.iloc[-2] and last.Open<=d5.Close.iloc[-2] else 'Bearish engulfing' if len(d5)>1 and last.Close<last.Open and d5.Close.iloc[-2]>d5.Open.iloc[-2] and last.Open>=d5.Close.iloc[-2] and last.Close<=d5.Open.iloc[-2] else 'None'
    # A transparent heuristic score, not a calibrated win probability.
    score=sum([20 if day and day['trend']=='BULL' else 0,15 if c and c['trend']=='BULL' else 0,15 if b and b['trend']=='BULL' else 0,15 if a['trend']=='BULL' else 0,15 if np.isfinite(vol_ratio) and vol_ratio>=1.5 else 0,10 if breakout else 0,10 if close>support else 0])
    if signal=='STRONG BUY': entry=f'{max(0,close-.25*atr):.2f}–{close+.25*atr:.2f}';t1=close+risk;t2=close+2*risk;stop=max(0,close-risk)
    elif signal=='SELL / EXIT': entry=f'{max(0,close-.25*atr):.2f}–{close+.25*atr:.2f}';t1=max(0,close-risk);t2=max(0,close-2*risk);stop=close+risk
    else: entry='No new entry';t1=support;t2=resistance;stop=np.nan
    return {'Symbol':symbol,'Source':source,'Last bar':last.DateTime,'Close':round(close,2),'Signal':signal,
            'Score /100':score,'Daily':day['trend'] if day else 'N/A','1H':c['trend'] if c else 'N/A',
            '15m':b['trend'] if b else 'N/A','5m':a['trend'],'Entry / Exit':entry,'Level 1':round(t1,2),
            'Level 2':round(t2,2),'Stop / Invalidation':round(stop,2) if np.isfinite(stop) else None,
            'Support':round(support,2),'Resistance':round(resistance,2),'RSI14':round(a['rsi'],1),
            'ATR14':round(atr,2),'EMA9':round(a['ema9'],2),'EMA21':round(a['ema21'],2),
            'VWAP (sample)':round(a['vwap'],2) if np.isfinite(a['vwap']) else None,
            'MACD histogram':round(a['macd_hist'],3),'Volume ratio':round(vol_ratio,2) if np.isfinite(vol_ratio) else None,
            'Breakout':bool(breakout),'Breakdown':bool(breakdown),'Candle':candle}

with st.sidebar:
    st.header('Market data')
    try:
        universe=get_symbols()
        st.success(f'{len(universe)} listed symbols/instruments')
    except Exception as e:
        universe=[];st.warning(f'Symbol list unavailable: {e}')
    picks=st.multiselect('Stocks',universe,default=[x for x in ['MARI','FFC','PSO'] if x in universe])
    st.caption('Automatic pyPSX capped at 5 symbols/run. All-market 5m feed is not verified.')

t1,t2,t3,t4=st.tabs(['📊 Stock Scanner','📈 Chart & Indicators','🧪 Backtest','🧮 Options Simulator'])
with t1:
    mode=st.radio('Data mode',['Automatic 5m (pyPSX)','Manual 5m CSV','Hybrid (auto then manual)','Daily-only fallback'],horizontal=True)
    upload=st.file_uploader('5-minute CSV: DateTime,Symbol,Open,High,Low,Close,Volume',type='csv') if mode in ['Manual 5m CSV','Hybrid (auto then manual)'] else None
    if st.button('Analyze',type='primary'):
        output=[];bars={};manual=pd.DataFrame(columns=REQUIRED)
        if upload is not None:
            try: manual=completed_5m(normalize(pd.read_csv(upload)))
            except Exception as e: st.error(f'Upload: {e}')
        if mode=='Daily-only fallback':
            daily_rows=[]
            for sym in picks[:30]:
                try:
                    raw,meta=get_daily(sym);d=normalize(raw,sym);m=metrics(d)
                    if m: daily_rows.append({'Symbol':sym,'Date':d.DateTime.iloc[-1],'Daily trend':m['trend'],'RSI':round(m['rsi'],1),'Cached':meta.get('cached','unknown')})
                except Exception as e: st.warning(f'{sym}: {e}')
            st.session_state['daily']=pd.DataFrame(daily_rows)
            st.session_state.pop('scan',None)
        else:
            if mode!='Manual 5m CSV':
                try: set_keys()
                except Exception as e: st.warning(f'pyPSX setup: {e}')
            candidates=sorted(set(picks[:5]) | (set(manual.Symbol.unique()) if mode!='Automatic 5m (pyPSX)' else set())) if mode!='Manual 5m CSV' else sorted(manual.Symbol.unique())
            for sym in candidates:
                five=pd.DataFrame(columns=REQUIRED);source='AUTO 5M'
                if mode!='Manual 5m CSV' and sym in picks[:5] and os.environ.get('PYPSX_API_KEY_ID'):
                    try: five=completed_5m(normalize(get_intraday(sym),sym))
                    except Exception as e: st.warning(f'{sym}: pyPSX unavailable: {e}')
                if len(five)<50 and mode!='Automatic 5m (pyPSX)':
                    candidate=manual[manual.Symbol==sym].copy()
                    if len(candidate)>=50: five=candidate;source='MANUAL 5M'
                if len(five)<50:
                    st.warning(f'{sym}: fewer than 50 completed 5m bars; no signal')
                    continue
                daily_bars=None
                try:
                    raw,meta=get_daily(sym);daily_bars=normalize(raw,sym)
                except Exception as e: st.warning(f'{sym}: daily context unavailable: {e}')
                record=evaluate(sym,five,daily_bars,source)
                if record: output.append(record);bars[sym]=five
            st.session_state['scan']=pd.DataFrame(output)
            st.session_state['bars']=bars
            st.session_state.pop('daily',None)
    if 'scan' in st.session_state:
        result=st.session_state['scan']
        if not result.empty:
            a,b,c=st.columns(3);a.metric('Analyzed',len(result));b.metric('Strong Buy',int((result.Signal=='STRONG BUY').sum()));c.metric('Sell / Exit',int((result.Signal=='SELL / EXIT').sum()))
            st.dataframe(result,use_container_width=True,hide_index=True)
            st.download_button('Export signals CSV',result.to_csv(index=False).encode(),'PSX_signals.csv','text/csv')
        else: st.info('No qualifying data. Check source, credentials, candle count and market status.')
    if 'daily' in st.session_state:
        st.dataframe(st.session_state['daily'],use_container_width=True,hide_index=True)
    st.caption('Strong signals require all four timeframes. Missing higher-timeframe history means WAIT. Score is a heuristic, not a probability. Levels are mathematical references.')
with t2:
    bars=st.session_state.get('bars',{})
    if not bars: st.info('Analyze 5-minute data in Stock Scanner first.')
    else:
        symbol=st.selectbox('Chart symbol',sorted(bars))
        frame=bars[symbol].sort_values('DateTime').tail(250)
        fig=go.Figure(data=[go.Candlestick(x=frame.DateTime,open=frame.Open,high=frame.High,low=frame.Low,close=frame.Close,name='5m')])
        fig.add_trace(go.Scatter(x=frame.DateTime,y=frame.Close.ewm(span=9,adjust=False).mean(),name='EMA9'))
        fig.add_trace(go.Scatter(x=frame.DateTime,y=frame.Close.ewm(span=21,adjust=False).mean(),name='EMA21'))
        fig.update_layout(height=530,xaxis_rangeslider_visible=False,title=f'{symbol}: 5-minute candles')
        st.plotly_chart(fig,use_container_width=True)
        st.caption('Only uploaded/fetched candles are shown. Missing sessions are not synthesized.')
with t3:
    st.subheader('Simple next-bar signal backtest')
    st.caption('Long-only EMA9/21 crossover, next candle open entry and opposite crossover exit; illustrative, not optimized. No short-selling. Brokerage, spread and circuit limits are not modeled.')
    bars=st.session_state.get('bars',{})
    if not bars: st.info('Analyze 5-minute candles first.')
    else:
        symbol=st.selectbox('Backtest stock',sorted(bars),key='back_symbol')
        d=bars[symbol].sort_values('DateTime').reset_index(drop=True)
        e9=d.Close.ewm(span=9,adjust=False).mean();e21=d.Close.ewm(span=21,adjust=False).mean()
        long=(e9>e21)&(e9.shift(1)<=e21.shift(1));exit_=(e9<e21)&(e9.shift(1)>=e21.shift(1))
        trade=None;records=[]
        for i in range(22,len(d)-1):
            if trade is None and long.iloc[i]: trade=(i+1,float(d.Open.iloc[i+1]))
            elif trade is not None and exit_.iloc[i]:
                j,price=trade;end=float(d.Open.iloc[i+1]);records.append({'Entry':d.DateTime.iloc[j],'Exit':d.DateTime.iloc[i+1],'Return %':(end/price-1)*100});trade=None
        if trade is not None:
            j,price=trade;records.append({'Entry':d.DateTime.iloc[j],'Exit':d.DateTime.iloc[-1],'Return %':(float(d.Close.iloc[-1])/price-1)*100})
        if records:
            trades=pd.DataFrame(records);st.dataframe(trades,use_container_width=True,hide_index=True)
            st.metric('Trades',len(trades));st.metric('Win rate',f"{(trades['Return %']>0).mean()*100:.1f}%")
            st.metric('Compounded return before costs',f"{((1+trades['Return %']/100).prod()-1)*100:.2f}%")
        else:st.info('No completed trades in available sample.')
with t4:
    st.subheader('Educational option payoff simulator')
    st.caption('Generic European-style expiration payoff model, NOT live PSX option prices or tradeable contracts. Excludes fees, margin, early exercise, dividends and liquidity.')
    strategy=st.selectbox('Strategy',['Long Call','Long Put','Bull Call Spread','Bear Put Spread','Iron Condor'])
    col1,col2,col3=st.columns(3)
    spot=col1.number_input('Underlying reference price',min_value=0.01,value=100.0,step=1.0)
    strike=col2.number_input('Primary strike',min_value=0.01,value=100.0,step=1.0)
    premium=col3.number_input('Primary premium',min_value=0.0,value=5.0,step=0.5)
    width=st.number_input('Strike spacing (for spreads/condor)',min_value=0.01,value=10.0)
    second=st.number_input('Second premium / net credit input',min_value=0.0,value=2.0,step=0.5)
    x=np.linspace(max(0.01,spot*.5),spot*1.5,201)
    if strategy=='Long Call': payoff=np.maximum(x-strike,0)-premium
    elif strategy=='Long Put':payoff=np.maximum(strike-x,0)-premium
    elif strategy=='Bull Call Spread':payoff=np.maximum(x-strike,0)-np.maximum(x-(strike+width),0)-(premium-second)
    elif strategy=='Bear Put Spread':payoff=np.maximum(strike-x,0)-np.maximum((strike-width)-x,0)-(premium-second)
    else:
        # strike is short put; short call at strike + width; wings one width away
        payoff=second-np.maximum(strike-x,0)-np.maximum(x-(strike+width),0)+np.maximum((strike-width)-x,0)+np.maximum(x-(strike+2*width),0)
    fig=go.Figure(go.Scatter(x=x,y=payoff,mode='lines',name='Expiration P/L per unit'))
    fig.add_hline(y=0,line_dash='dash');fig.update_layout(xaxis_title='Underlying at expiration',yaxis_title='P/L per unit',height=420)
    st.plotly_chart(fig,use_container_width=True)
    st.caption('For multi-leg examples, input premiums must be consistent with actual quotes. This simulator is not an options chain or Greeks engine.')
