import io
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd
import requests
import streamlit as st

API = 'https://psxdata-api.fastapicloud.dev'
PKT = timezone(timedelta(hours=5))
st.set_page_config(page_title='PSX Hybrid Scanner', page_icon='📈', layout='wide')
st.title('📈 PSX Hybrid Signal Dashboard')
st.caption('Free-first | Automatic daily data + manual 5-minute OHLCV | No trading execution')

@st.cache_data(ttl=1800, show_spinner=False)
def symbols():
    r=requests.get(API+'/stocks',timeout=25);r.raise_for_status()
    data=r.json().get('data',[])
    return sorted({str(x).strip().upper() for x in data if isinstance(x,str) and x.strip()})

@st.cache_data(ttl=1800,show_spinner=False)
def daily(symbol,days):
    end=datetime.now(PKT).date()
    start=end-timedelta(days=days)
    r=requests.get(f'{API}/stocks/{symbol}/historical',params={'start':start.isoformat(),'end':end.isoformat()},timeout=35)
    r.raise_for_status()
    j=r.json();raw=j.get('data',[])
    if not isinstance(raw,list):raise ValueError('Unexpected response format')
    frame=pd.DataFrame(raw)
    if frame.empty:return frame,j.get('meta',{})
    frame['Symbol']=symbol
    frame['DateTime']=pd.to_datetime(frame['date'],errors='coerce')
    for col in ['open','high','low','close','volume']:
        frame[col.capitalize()]=pd.to_numeric(frame.get(col),errors='coerce')
    return frame[['DateTime','Symbol','Open','High','Low','Close','Volume']],j.get('meta',{})

def clean(df):
    df=df.copy();df.columns=[str(c).strip() for c in df.columns]
    aliases={c:c for c in ['DateTime','Symbol','Open','High','Low','Close','Volume']}
    aliases.update({'Date':'DateTime','Datetime':'DateTime','date':'DateTime','datetime':'DateTime','symbol':'Symbol','open':'Open','high':'High','low':'Low','close':'Close','volume':'Volume'})
    df=df.rename(columns=aliases)
    req=['DateTime','Symbol','Open','High','Low','Close','Volume']
    missing=[c for c in req if c not in df]
    if missing:raise ValueError('Missing columns: '+', '.join(missing))
    df=df[req];df['Symbol']=df['Symbol'].astype(str).str.strip().str.upper()
    df['DateTime']=pd.to_datetime(df['DateTime'],errors='coerce',utc=True)
    for col in ['Open','High','Low','Close','Volume']:df[col]=pd.to_numeric(df[col],errors='coerce')
    df=df.dropna(subset=req)
    valid=(df[['Open','High','Low','Close']]>0).all(axis=1)&(df.Volume>=0)&(df.Low<=df[['Open','Close']].min(axis=1))&(df.High>=df[['Open','Close']].max(axis=1))&(df.High>=df.Low)
    df=df.loc[valid].sort_values(['Symbol','DateTime'])
    if df.duplicated(['Symbol','DateTime']).any():raise ValueError('Duplicate Symbol + DateTime detected. Please correct the file.')
    return df

def indicators(g):
    c=g.Close; e9=c.ewm(span=9,adjust=False).mean().iloc[-1];e21=c.ewm(span=21,adjust=False).mean().iloc[-1]
    delta=c.diff();up=delta.clip(lower=0);down=(-delta).clip(lower=0)
    ag=up.iloc[1:15].mean();al=down.iloc[1:15].mean()
    for i in range(15,len(g)):
        ag=(ag*13+up.iloc[i])/14;al=(al*13+down.iloc[i])/14
    rsi=50 if ag==0 and al==0 else (100 if al==0 else 100-100/(1+ag/al))
    prev=c.shift(1);tr=pd.concat([g.High-g.Low,(g.High-prev).abs(),(g.Low-prev).abs()],axis=1).max(axis=1).iloc[1:]
    atr=tr.iloc[:14].mean()
    for val in tr.iloc[14:]:atr=(atr*13+val)/14
    return float(e9),float(e21),float(rsi),float(atr)

def scan(df,mode):
    rows=[]
    for sym,g in df.groupby('Symbol',sort=True):
        g=g.sort_values('DateTime')
        if len(g)<50:continue
        e9,e21,rsi,atr=indicators(g)
        close=float(g.Close.iloc[-1]);risk=atr*1.5
        sig='BUY' if e9>e21 and 50<=rsi<=70 else ('SELL' if e9<e21 and rsi<50 else 'HOLD')
        support=float(g.Low.tail(20).min());resistance=float(g.High.tail(20).max())
        if sig=='BUY':zone=f'{max(0,close-.25*atr):.2f} - {close+.25*atr:.2f}';t1=close+risk;t2=close+2*risk;stop=max(0,close-risk)
        elif sig=='SELL':zone=f'{max(0,close-.25*atr):.2f} - {close+.25*atr:.2f}';t1=max(0,close-risk);t2=max(0,close-2*risk);stop=close+risk
        else:zone='No new entry';t1=support;t2=resistance;stop=np.nan
        last=g.DateTime.iloc[-1]
        rows.append(dict(Symbol=sym,Source=mode,Last_Bar=last,Close=round(close,2),Signal=sig,Entry_Exit_Zone=zone,Level_1=round(t1,2),Level_2=round(t2,2),Stop_Invalidation=round(stop,2) if pd.notna(stop) else None,Support=round(support,2),Resistance=round(resistance,2),RSI14=round(rsi,1),EMA9=round(e9,2),EMA21=round(e21,2),ATR14=round(atr,2)))
    return pd.DataFrame(rows)
import os
import pypsx

def get_pypsx_data(symbol):
    os.environ["PYPSX_API_KEY_ID"] = st.secrets["PYPSX_API_KEY_ID"]
    os.environ["PYPSX_API_SECRET_KEY"] = st.secrets["PYPSX_API_SECRET_KEY"]

    df = pypsx.get_intraday(
        symbol,
        period="5d",
        interval="5m"
    )

    return df
mode = st.radio(
    "Data mode",
    [
        "Automatic daily (free public API)",
        "Automatic 5-minute (pyPSX)",
        "Manual 5-minute CSV",
        "Hybrid (daily auto + manual 5-minute)"
    ],
    horizontal=True
)
st.info('The public psxdata API supplies daily historical OHLCV, NOT verified 5-minute candles. Intraday signals are calculated only from your genuine 5-minute uploads. Do not interpret daily signals as 5-minute signals.')
with st.sidebar:
    st.header('Automatic data')
    st.caption('Free public API may be cached, stale, rate-limited or unavailable. Scan a limited batch to avoid overloading it.')
    try:
        universe=symbols();st.success(f'{len(universe)} symbols in API listing (may include instruments other than common shares)')
    except Exception as e:
        universe=[];st.warning(f'Symbol listing unavailable: {e}')
    default=[x for x in ['MARI','CNERGY','PRL','NRL','PSO','UBL','MEBL','FFC'] if x in universe]
    selected=st.multiselect('Choose symbols to scan',universe,default=default)
    days=st.slider('Calendar days of daily history',75,365,180,15)
    st.caption('Automatic all-market sequential requests are deliberately disabled on free public infrastructure. Batch requests and provider permission are needed for full-market operation.')

uploaded=st.file_uploader('Manual 5-minute OHLCV CSV (one file may contain multiple symbols)',type=['csv']) if mode!='Automatic daily (free public API)' else None
if uploaded is not None:st.caption('Required: DateTime,Symbol,Open,High,Low,Close,Volume. Include timezone offsets such as +05:00. Candle timestamps should denote 5-minute bar starts.')
if st.button('Analyze data',type='primary'):
       if mode == "Automatic 5-minute (pyPSX)":
        if not selected:
            st.warning("Please select a stock.")
        else:
            for sym in selected[:5]:
                try:
                    with st.spinner(f"Loading {sym} 5-minute data..."):
                        df = get_pypsx_data(sym)

                        if df is None or df.empty:
                            st.warning(f"{sym}: No data available.")
                            continue

                        df = clean(df.reset_index())

                        now = pd.Timestamp.now(tz=timezone.utc)
                        df = df[
                            df.DateTime + pd.Timedelta(minutes=5) <= now
                        ]

                        result = scan(df, "AUTO 5M")

                        if not result.empty:
                            outputs.append(result)
                        else:
                            st.warning(
                                f"{sym}: Insufficient 5-minute candles."
                            )

                except Exception as e:
                    st.error(f"{sym}: {e}")
       if mode in [
        "Automatic daily (free public API)",
        "Hybrid (daily auto + manual 5-minute)"
    ]:
        if not selected:st.warning('Select at least one symbol for automatic daily mode.')
        else:
            with st.spinner('Loading daily data...'):
                for sym in selected[:30]:
                    try:
                        frame,meta=daily(sym,days)
                        if not frame.empty:
                            cleaned=clean(frame);res=scan(cleaned,'AUTO DAILY')
                            if not res.empty:outputs.append(res)
                            else:st.warning(f'{sym}: fewer than 50 valid daily bars')
                        else:st.warning(f'{sym}: no data returned')
                        if meta.get('cached'):st.caption(f'{sym}: cached API response; check last bar date')
                    except Exception as e:st.warning(f'{sym}: {e}')
    if mode!='Automatic daily (free public API)' and uploaded is not None:
        try:
            df=clean(pd.read_csv(uploaded))
            # Require all timestamps to fall on 5-minute boundaries in Pakistan time; enforce no incomplete bars
            local=df.DateTime.dt.tz_convert(PKT)
            if not ((local.dt.minute%5==0)&(local.dt.second==0)).all():raise ValueError('Timestamps must align to 5-minute candle boundaries.')
            now=pd.Timestamp.now(tz=timezone.utc)
            df=df[df.DateTime+pd.Timedelta(minutes=5)<=now]
            res=scan(df,'MANUAL 5M')
            if res.empty:st.warning('Upload needs at least 50 completed valid candles per symbol.')
            else:outputs.append(res)
        except Exception as e:st.error(f'Upload error: {e}')
    elif mode=='Manual 5-minute CSV':st.warning('Upload a 5-minute CSV first.')
    if outputs:st.session_state['results']=pd.concat(outputs,ignore_index=True)
    else:st.session_state.pop('results',None)

if 'results' in st.session_state:
    result=st.session_state['results']
    a,b,c,d=st.columns(4)
    a.metric('Analyzed rows',len(result));b.metric('BUY',int((result.Signal=='BUY').sum()));c.metric('SELL',int((result.Signal=='SELL').sum()));d.metric('HOLD',int((result.Signal=='HOLD').sum()))
    st.dataframe(result,use_container_width=True,hide_index=True)
    st.download_button('Download signals CSV',result.to_csv(index=False).encode(),'PSX_hybrid_signals.csv','text/csv')
    st.warning('Signal levels are mathematical references, not forecasts. SELL levels are downside references, not short-sale instructions. HOLD Level 1/2 mean support/resistance. Always check timestamp, data source, volume, spreads and PSX rules.')
st.divider()
st.caption('For an always-on 5-minute all-stock scanner, a licensed/permitted intraday feed and hosted backend are still required. The app intentionally does not scrape third-party charts or invent missing candles.')
