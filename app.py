import os
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

PKT = timezone(timedelta(hours=5))
API = 'https://psxdata-api.fastapicloud.dev'
FIELDS = ['DateTime','Symbol','Open','High','Low','Close','Volume']
st.set_page_config(page_title='PSX Pro V3',page_icon='📈',layout='wide')
st.title('📈 PSX Pro V3 | Price Action & Backtesting')
st.caption('5-minute analysis • Multi-timeframe context • Candlestick education • Backtesting • No automatic trades')

@st.cache_data(ttl=1800)
def symbols():
    r=requests.get(API+'/stocks',timeout=25);r.raise_for_status()
    data=r.json();data=data.get('data',[]) if isinstance(data,dict) else data
    return sorted({(x if isinstance(x,str) else x.get('symbol','')).strip().upper() for x in data if isinstance(x,(str,dict)) and (x if isinstance(x,str) else x.get('symbol',''))})

@st.cache_data(ttl=1800)
def daily(symbol):
    end=datetime.now(PKT).date();start=end-timedelta(days=250)
    r=requests.get(f'{API}/stocks/{symbol}/historical',params={'start':str(start),'end':str(end)},timeout=35);r.raise_for_status()
    return pd.DataFrame(r.json().get('data',[]))

@st.cache_data(ttl=300)
def intraday(symbol):
    import pypsx
    return pypsx.get_intraday(symbol,period='5d',interval='5m')

def normalize(raw,symbol=None):
    d=pd.DataFrame(raw).copy()
    if d.empty:return pd.DataFrame(columns=FIELDS)
    if isinstance(raw,pd.DataFrame) and isinstance(raw.index,pd.DatetimeIndex) and 'datetime' not in [str(x).lower() for x in d.columns]:d['datetime']=raw.index.to_list()
    d.columns=[str(c).strip().lower() for c in d.columns]
    if 'datetime' not in d and 'date' in d:d=d.rename(columns={'date':'datetime'})
    if 'symbol' not in d and symbol:d['symbol']=symbol
    required=[x.lower() for x in FIELDS]
    missing=set(required)-set(d.columns)
    if missing:raise ValueError('Missing: '+', '.join(sorted(missing)))
    d=d[required].copy()
    def parse(v):
        try:
            t=pd.Timestamp(v)
            if pd.isna(t):return pd.NaT
            return (t.tz_localize(PKT) if t.tzinfo is None else t).tz_convert('UTC')
        except (ValueError,TypeError):return pd.NaT
    d['datetime']=pd.to_datetime(d['datetime'].map(parse),utc=True)
    d['symbol']=d['symbol'].astype(str).str.strip().str.upper()
    for c in ['open','high','low','close','volume']:d[c]=pd.to_numeric(d[c],errors='coerce')
    d=d.dropna(subset=required)
    valid=(d[['open','high','low','close']]>0).all(axis=1)&(d.volume>=0)&(d.low<=d[['open','close']].min(axis=1))&(d.high>=d[['open','close']].max(axis=1))
    d=d.loc[valid].rename(columns=dict(zip(required,FIELDS))).sort_values(['Symbol','DateTime']).reset_index(drop=True)
    if d.duplicated(['Symbol','DateTime']).any():raise ValueError('Duplicate symbol/date found')
    return d

def completed(d):
    if d.empty:return d
    local=d.DateTime.dt.tz_convert(PKT)
    if not ((local.dt.minute%5==0)&(local.dt.second==0)).all():raise ValueError('Timestamps must align to 5-minute candles')
    return d[d.DateTime+pd.Timedelta(minutes=5)<=pd.Timestamp.now(tz='UTC')].copy()

def aggregate(d,minutes):
    if d.empty:return d
    data=d.copy();data['local']=data.DateTime.dt.tz_convert(PKT)
    output=[]
    for _,g in data.groupby(data.local.dt.date):
        g=g.set_index('local').sort_index();rule=f'{minutes}min'
        a=g.resample(rule,origin='start_day').agg({'Open':'first','High':'max','Low':'min','Close':'last','Volume':'sum'})
        count=g.Close.resample(rule,origin='start_day').count()
        a=a[count==minutes//5].dropna(subset=['Open','Close'])
        if len(a):
            a['DateTime']=a.index.tz_convert('UTC');output.append(a.reset_index(drop=True)[['DateTime','Open','High','Low','Close','Volume']])
    return pd.concat(output,ignore_index=True) if output else pd.DataFrame(columns=['DateTime','Open','High','Low','Close','Volume'])

def technical(d,minimum=30):
    if d is None or len(d)<minimum:return None
    d=d.sort_values('DateTime').reset_index(drop=True);c=d.Close
    fast=c.ewm(span=9,adjust=False).mean();slow=c.ewm(span=21,adjust=False).mean()
    delta=c.diff();up=delta.clip(lower=0);down=(-delta).clip(lower=0)
    gain=up.iloc[1:15].mean();loss=down.iloc[1:15].mean()
    for i in range(15,len(c)):
        gain=(gain*13+up.iloc[i])/14;loss=(loss*13+down.iloc[i])/14
    rsi=50 if gain==0 and loss==0 else 100 if loss==0 else 100-100/(1+gain/loss)
    prev=c.shift(1)
    tr=pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1).iloc[1:]
    atr=tr.iloc[:14].mean()
    for x in tr.iloc[14:]:atr=(13*atr+x)/14
    plus=d.High.diff();minus=-d.Low.diff()
    pdm=plus.where((plus>minus)&(plus>0),0.0);mdm=minus.where((minus>plus)&(minus>0),0.0)
    trs=pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1)
    atr_s=trs.ewm(alpha=1/14,adjust=False).mean().replace(0,np.nan)
    pdi=100*pdm.ewm(alpha=1/14,adjust=False).mean()/atr_s
    mdi=100*mdm.ewm(alpha=1/14,adjust=False).mean()/atr_s
    dx=(100*(pdi-mdi).abs()/(pdi+mdi).replace(0,np.nan)).fillna(0)
    adx=float(dx.ewm(alpha=1/14,adjust=False).mean().iloc[-1])
    mid=c.rolling(20).mean().iloc[-1];std=c.rolling(20).std().iloc[-1]
    macd=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
    hist=macd-macd.ewm(span=9,adjust=False).mean()
    trend='BULL' if fast.iloc[-1]>slow.iloc[-1] and rsi>=50 else 'BEAR' if fast.iloc[-1]<slow.iloc[-1] and rsi<50 else 'MIXED'
    return dict(trend=trend,rsi=float(rsi),atr=float(atr),adx=adx,ema9=float(fast.iloc[-1]),ema21=float(slow.iloc[-1]),macd=float(hist.iloc[-1]),bb_upper=float(mid+2*std),bb_lower=float(mid-2*std))

def candle_pattern(d):
    if len(d)<2:return 'Insufficient'
    a,b=d.iloc[-2],d.iloc[-1]
    spread=max(float(b.High-b.Low),1e-9);body=abs(float(b.Close-b.Open));lower=min(b.Open,b.Close)-b.Low;upper=b.High-max(b.Open,b.Close)
    if body/spread<=0.10:return 'Doji'
    if lower>=2*body and upper<=body and body/spread<=0.40:return 'Hammer-shaped'
    if upper>=2*body and lower<=body and body/spread<=0.40:return 'Inverted hammer-shaped'
    if b.Close>b.Open and a.Close<a.Open and b.Open<=a.Close and b.Close>=a.Open:return 'Bullish engulfing'
    if b.Close<b.Open and a.Close>a.Open and b.Open>=a.Close and b.Close<=a.Open:return 'Bearish engulfing'
    if body/spread>=0.85:return 'Bullish marubozu-like' if b.Close>b.Open else 'Bearish marubozu-like'
    return 'No defined pattern'

def analyze(symbol,d,dd,source):
    d=d.sort_values('DateTime').reset_index(drop=True)
    if len(d)<50:return None
    m5=technical(d);m15=technical(aggregate(d,15),15);m60=technical(aggregate(d,60),16);day=technical(dd)
    ready=all(x is not None for x in [m5,m15,m60,day])
    bull=ready and all(x['trend']=='BULL' for x in [m5,m15,m60,day]) and m5['rsi']<=70
    bear=ready and all(x['trend']=='BEAR' for x in [m5,m15,m60,day])
    signal='STRONG BUY' if bull else 'SELL / EXIT' if bear else 'WAIT'
    close=float(d.Close.iloc[-1]);atr=m5['atr'];risk=atr*1.5
    support=float(d.Low.tail(20).min());resistance=float(d.High.tail(20).max())
    prev20=d.iloc[-21:-1];breakout=close>prev20.High.max();breakdown=close<prev20.Low.min()
    avgvol=prev20.Volume.mean();volume_ratio=float(d.Volume.iloc[-1]/avgvol) if avgvol>0 else np.nan
    vwap=float(((d.High+d.Low+d.Close)/3*d.Volume).sum()/d.Volume.sum()) if d.Volume.sum()>0 else np.nan
    score=(20 if day and day['trend']=='BULL' else 0)+(15 if m60 and m60['trend']=='BULL' else 0)+(15 if m15 and m15['trend']=='BULL' else 0)+(15 if m5['trend']=='BULL' else 0)+(15 if volume_ratio>=1.5 else 0)+(10 if breakout else 0)+(10 if close>support else 0)
    if signal=='STRONG BUY':entry=f'{max(0,close-.25*atr):.2f}–{close+.25*atr:.2f}';t1=close+risk;t2=close+2*risk;stop=max(0,close-risk)
    elif signal=='SELL / EXIT':entry=f'{max(0,close-.25*atr):.2f}–{close+.25*atr:.2f}';t1=max(0,close-risk);t2=max(0,close-2*risk);stop=close+risk
    else:entry='No new entry';t1=support;t2=resistance;stop=np.nan
    return {'Symbol':symbol,'Source':source,'Last 5m':d.DateTime.iloc[-1],'Close':round(close,2),'Signal':signal,'Score /100':score,
            'Daily':day['trend'] if day else 'N/A','1H':m60['trend'] if m60 else 'N/A','15m':m15['trend'] if m15 else 'N/A','5m':m5['trend'],
            'Pattern':candle_pattern(d),'Breakout':bool(breakout),'Breakdown':bool(breakdown),'Volume ratio':round(volume_ratio,2) if np.isfinite(volume_ratio) else None,
            'Entry / Exit':entry,'Target / Level 1':round(t1,2),'Target / Level 2':round(t2,2),'Stop / Invalidation':round(stop,2) if np.isfinite(stop) else None,
            'Support':round(support,2),'Resistance':round(resistance,2),'RSI14':round(m5['rsi'],1),'ATR14':round(atr,2),'ADX14':round(m5['adx'],1),
            'MACD hist':round(m5['macd'],3),'EMA9':round(m5['ema9'],2),'EMA21':round(m5['ema21'],2),'VWAP sample':round(vwap,2) if np.isfinite(vwap) else None,
            'BB upper':round(m5['bb_upper'],2),'BB lower':round(m5['bb_lower'],2)}

with st.sidebar:
    st.header('Data selection')
    try:
        universe=symbols();st.success(f'{len(universe)} available symbols/instruments')
    except Exception as e:
        universe=[];st.warning(f'Listing failed: {e}')
    selected=st.multiselect('Stocks',universe,default=[s for s in ['MARI','FFC','PSO'] if s in universe])
    st.caption('Automatic 5m limited to 5 symbols per run; full-market live scanning requires permitted data capacity.')

tab1,tab2,tab3,tab4,tab5=st.tabs(['📊 Scanner','📈 Candlestick Chart','🧪 Strategy Backtest','🧮 Options Simulator','📚 Candlestick Learning'])
with tab1:
    mode=st.radio('Data mode',['Automatic 5m (pyPSX)','Manual 5m CSV','Hybrid (auto + manual fallback)','Daily-only'],horizontal=True)
    uploaded=st.file_uploader('5m CSV: DateTime,Symbol,Open,High,Low,Close,Volume',type='csv') if mode in ['Manual 5m CSV','Hybrid (auto + manual fallback)'] else None
    if st.button('Analyze data',type='primary'):
        rows=[];bars={};manual=pd.DataFrame(columns=FIELDS)
        if uploaded:
            try:manual=completed(normalize(pd.read_csv(uploaded)))
            except Exception as e:st.error(f'CSV validation: {e}')
        if mode=='Daily-only':
            dailyrows=[]
            for sym in selected[:30]:
                try:
                    d=normalize(daily(sym),sym);m=technical(d)
                    if m:dailyrows.append({'Symbol':sym,'Last date':d.DateTime.iloc[-1],'Daily trend':m['trend'],'RSI':round(m['rsi'],1),'ADX':round(m['adx'],1)})
                except Exception as e:st.warning(f'{sym}: {e}')
            st.session_state['daily']=pd.DataFrame(dailyrows);st.session_state.pop('scan',None)
        else:
            authenticated=False
            if mode!='Manual 5m CSV':
                try:
                    a=st.secrets.get('PYPSX_API_KEY_ID','');b=st.secrets.get('PYPSX_API_SECRET_KEY','')
                    if not a or not b:raise ValueError('pyPSX credentials missing in Streamlit Secrets')
                    os.environ['PYPSX_API_KEY_ID']=str(a);os.environ['PYPSX_API_SECRET_KEY']=str(b);authenticated=True
                except Exception as e:st.warning(f'pyPSX setup: {e}')
            candidates=sorted(set(selected[:5])|set(manual.Symbol.unique())) if mode=='Hybrid (auto + manual fallback)' else sorted(manual.Symbol.unique()) if mode=='Manual 5m CSV' else selected[:5]
            for sym in candidates:
                five=pd.DataFrame(columns=FIELDS);source='AUTO 5M'
                if authenticated and sym in selected[:5]:
                    try:five=completed(normalize(intraday(sym),sym))
                    except Exception as e:st.warning(f'{sym}: pyPSX unavailable ({e})')
                if len(five)<50 and mode!='Automatic 5m (pyPSX)':
                    fallback=manual[manual.Symbol==sym].copy()
                    if len(fallback)>=50:five=fallback;source='MANUAL 5M'
                if len(five)<50:st.warning(f'{sym}: insufficient completed 5-minute candles');continue
                context=None
                try:context=normalize(daily(sym),sym)
                except Exception as e:st.warning(f'{sym}: daily context unavailable ({e}); MTF signal will be WAIT')
                result=analyze(sym,five,context,source)
                if result:rows.append(result);bars[sym]=five
            st.session_state['scan']=pd.DataFrame(rows);st.session_state['bars']=bars;st.session_state.pop('daily',None)
    if 'scan' in st.session_state:
        data=st.session_state['scan']
        if not data.empty:
            a,b,c=st.columns(3);a.metric('Analyzed',len(data));b.metric('Strong BUY',int((data.Signal=='STRONG BUY').sum()));c.metric('SELL / EXIT',int((data.Signal=='SELL / EXIT').sum()))
            st.dataframe(data,use_container_width=True,hide_index=True)
            st.download_button('Export signals CSV',data.to_csv(index=False).encode(),'PSX_advanced_signals.csv','text/csv')
        else:st.info('No valid 5-minute datasets analyzed.')
    if 'daily' in st.session_state:st.dataframe(st.session_state['daily'],use_container_width=True,hide_index=True)
    st.caption('Score is a transparent bullish setup checklist, not a calibrated confidence or win probability. No live orders.')
with tab2:
    bars=st.session_state.get('bars',{})
    if not bars:st.info('Scanner mein pehle 5-minute data analyze karo.')
    else:
        sym=st.selectbox('Stock',sorted(bars),key='chart')
        d=bars[sym].sort_values('DateTime').tail(250)
        fig=go.Figure(go.Candlestick(x=d.DateTime,open=d.Open,high=d.High,low=d.Low,close=d.Close,name='5m'))
        for n in [9,21]:fig.add_trace(go.Scatter(x=d.DateTime,y=d.Close.ewm(span=n,adjust=False).mean(),name=f'EMA {n}'))
        fig.update_layout(height=530,xaxis_rangeslider_visible=False)
        st.plotly_chart(fig,use_container_width=True)
        st.write('Latest pattern:',candle_pattern(d))
with tab3:
    st.subheader('Backtest with costs and risk metrics')
    bars=st.session_state.get('bars',{})
    if not bars:st.info('Scanner mein pehle data analyze karo.')
    else:
        sym=st.selectbox('Stock',sorted(bars),key='bt')
        cost=st.number_input('Estimated total round-trip costs + slippage (%)',min_value=0.0,max_value=5.0,value=0.25,step=0.05)
        d=bars[sym].sort_values('DateTime').reset_index(drop=True)
        c=d.Close;e9=c.ewm(span=9,adjust=False).mean();e21=c.ewm(span=21,adjust=False).mean()
        enter=(e9>e21)&(e9.shift(1)<=e21.shift(1));exit_=(e9<e21)&(e9.shift(1)>=e21.shift(1))
        active=None;trades=[]
        for i in range(22,len(d)-1):
            if active is None and bool(enter.iloc[i]):active=(i+1,float(d.Open.iloc[i+1]))
            elif active is not None and bool(exit_.iloc[i]):
                j,price=active;end=float(d.Open.iloc[i+1]);ret=(end/price-1)*100-cost
                trades.append({'Entry':d.DateTime.iloc[j],'Exit':d.DateTime.iloc[i+1],'Net Return %':ret});active=None
        if active is not None:
            j,price=active;end=float(d.Close.iloc[-1]);trades.append({'Entry':d.DateTime.iloc[j],'Exit':d.DateTime.iloc[-1],'Net Return %':(end/price-1)*100-cost})
        if trades:
            t=pd.DataFrame(trades);r=t['Net Return %']/100;equity=(1+r).cumprod();peak=pd.concat([pd.Series([1.0]),equity],ignore_index=True).cummax().iloc[1:].reset_index(drop=True)
            drawdown=equity.reset_index(drop=True)/peak-1
            wins=t.loc[t['Net Return %']>0,'Net Return %'].sum();losses=-t.loc[t['Net Return %']<0,'Net Return %'].sum()
            a,b,c,dcol=st.columns(4);a.metric('Trades',len(t));b.metric('Win rate',f"{(r>0).mean()*100:.1f}%");c.metric('Compounded return',f'{(equity.iloc[-1]-1)*100:.2f}%');dcol.metric('Max trade-equity drawdown',f'{drawdown.min()*100:.2f}%')
            st.write('Profit factor:',round(wins/losses,2) if losses>0 else 'Not defined (no losses)')
            st.line_chart(pd.DataFrame({'Equity':pd.concat([pd.Series([1.0]),equity],ignore_index=True)}))
            st.dataframe(t,use_container_width=True,hide_index=True)
        else:st.info('No signals in this sample.')
        st.warning('Illustrative next-open EMA crossover backtest, not the multi-timeframe STRONG BUY rules. Costs are an estimate. No intrabar stop, liquidity, PSX circuit limits, taxes or position sizing. Open trade is marked to last close.')
with tab4:
    st.subheader('Generic options expiration payoff')
    st.caption('Educational simulator only. Not a live PSX option chain or Greeks calculation.')
    kind=st.selectbox('Strategy',['Long Call','Long Put','Bull Call Spread','Bear Put Spread','Iron Condor'])
    spot=st.number_input('Underlying price',min_value=0.01,value=100.0)
    strike=st.number_input('Primary strike',min_value=0.01,value=100.0)
    premium=st.number_input('Primary premium',min_value=0.0,value=5.0)
    width=st.number_input('Strike spacing',min_value=0.01,value=10.0)
    second=st.number_input('Second premium / condor net credit',min_value=0.0,value=2.0)
    x=np.linspace(max(.01,spot*.5),spot*1.5,201)
    if kind=='Long Call':y=np.maximum(x-strike,0)-premium
    elif kind=='Long Put':y=np.maximum(strike-x,0)-premium
    elif kind=='Bull Call Spread':y=np.maximum(x-strike,0)-np.maximum(x-strike-width,0)-(premium-second)
    elif kind=='Bear Put Spread':y=np.maximum(strike-x,0)-np.maximum(strike-width-x,0)-(premium-second)
    else:y=second-np.maximum(strike-x,0)-np.maximum(x-strike-width,0)+np.maximum(strike-width-x,0)+np.maximum(x-strike-2*width,0)
    fig=go.Figure(go.Scatter(x=x,y=y));fig.add_hline(y=0,line_dash='dash');fig.update_layout(xaxis_title='Price at expiry',yaxis_title='P/L per unit')
    st.plotly_chart(fig,use_container_width=True)
with tab5:
    st.subheader('Single-candle pattern guide')
    st.markdown('''**Body:** `abs(Close − Open)`; **Upper wick:** `High − max(Open, Close)`; **Lower wick:** `min(Open, Close) − Low`.\n\n- **Doji:** very small body relative to full range; indecision, not an automatic reversal.\n- **Hammer-shaped:** small body near the top, long lower wick; context matters, particularly after a decline.\n- **Inverted hammer-shaped:** long upper wick, small body near the bottom; context matters.\n- **Marubozu-like:** large body with small shadows; strong directional candle, not guaranteed continuation.\n- **Engulfing:** two-candle pattern, included as a bonus.\n\nPattern recognition uses simple numerical thresholds and should be combined with trend, support/resistance and volume. Names alone do not establish a trading edge.''')
    st.caption('Inspired by the published Episode 1 topic, not a verified transcript or exact reproduction of its rules.')
st.divider()
st.caption('Free-first prototype. pyPSX access and licensing must be verified. Incomplete/absent data are not invented. No automated trading.')
