"""PSX V12 daily swing decision support. No order execution."""
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd
import requests
import streamlit as st

API='https://psxdata-api.fastapicloud.dev'

@st.cache_data(ttl=1800,show_spinner=False)
def fetch_daily(symbol):
    end=datetime.now(timezone.utc).date();start=end-timedelta(days=450)
    r=requests.get(f'{API}/stocks/{symbol}/historical',params={'start':str(start),'end':str(end)},timeout=25)
    r.raise_for_status();body=r.json();raw=body.get('data',[])
    d=pd.DataFrame(raw)
    if d.empty:return d
    d.columns=[str(c).lower() for c in d.columns]
    needed={'date','open','high','low','close','volume'}
    if not needed.issubset(d.columns):raise ValueError('Daily OHLCV columns missing')
    d['DateTime']=pd.to_datetime(d['date'],errors='coerce')
    for c in ['open','high','low','close','volume']:d[c]=pd.to_numeric(d[c],errors='coerce')
    d=d.dropna(subset=['DateTime','open','high','low','close','volume']).sort_values('DateTime')
    d=d.rename(columns={'open':'Open','high':'High','low':'Low','close':'Close','volume':'Volume'})
    return d[(d.Close>0)&(d.Low<=d[['Open','Close']].min(axis=1))&(d.High>=d[['Open','Close']].max(axis=1))&(d.Volume>=0)].reset_index(drop=True)

def rsi_wilder(close,n=14):
    c=pd.Series(close,dtype=float).reset_index(drop=True)
    if len(c)<=n:return np.nan
    diff=c.diff();g=diff.clip(lower=0).iloc[1:n+1].mean();l=(-diff.clip(upper=0)).iloc[1:n+1].mean()
    for x in diff.iloc[n+1:]:g=(g*(n-1)+max(float(x),0))/n;l=(l*(n-1)+max(-float(x),0))/n
    return 50.0 if g==0 and l==0 else 100.0 if l==0 else 100-100/(1+g/l)

def atr_wilder(d,n=14):
    if len(d)<n+1:return np.nan
    prev=d.Close.shift(1)
    tr=pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1).iloc[1:]
    value=float(tr.iloc[:n].mean())
    for x in tr.iloc[n:]:value=(value*(n-1)+float(x))/n
    return value

def evaluate(d,market=None,capital=100000,risk_pct=1,cost_pct=.3,liquidity_min=1000000):
    d=d.sort_values('DateTime').reset_index(drop=True)
    if len(d)<70:raise ValueError('At least 70 daily bars required')
    close=float(d.Close.iloc[-1]);ema20=float(d.Close.ewm(span=20,adjust=False).mean().iloc[-1]);ema50=float(d.Close.ewm(span=50,adjust=False).mean().iloc[-1])
    rsi=rsi_wilder(d.Close);atr=atr_wilder(d)
    prev=d.iloc[-61:-1];swing_low=float(d.Low.iloc[-21:-1].min());resistance=float(d.High.iloc[-61:-1].max())
    support=float(d.Low.iloc[-61:-1].min());avg_value=float((prev.Close*prev.Volume).mean());avg_volume=float(prev.Volume.mean())
    vol_ratio=float(d.Volume.iloc[-1]/avg_volume) if avg_volume>0 else 0
    trend=close>ema20>ema50
    momentum=50<=rsi<=70
    location=close>support and close<=resistance
    liquid=avg_value>=liquidity_min
    market_known=market is not None
    market_bull=bool(market) if market_known else False
    score=(20 if trend else 0)+(15 if location else 0)+(15 if momentum else 0)+(15 if vol_ratio>=1.2 else 0)+(10 if liquid else 0)+(10 if market_bull else 0)
    # Relative strength is not scored unless benchmark history is verified.
    score_max=85 if market_known else 75
    stop=max(0,min(swing_low-.5*atr,close-2*atr))
    risk=close-stop;stop_pct=risk/close*100 if close else np.inf
    room=max(0,resistance-close)
    veto=[]
    if not liquid:veto.append('Insufficient traded value')
    if risk<=0 or stop_pct>10:veto.append('Stop wider than 10% or invalid')
    if risk>0 and risk<3*(close*cost_pct/100):veto.append('1R below 3x estimated costs')
    if risk>0 and room<1.5*risk:veto.append('Less than 1.5R room to resistance')
    if not market_known:veto.append('Market regime unverified: no BUY approval')
    elif not market_bull:veto.append('KSE-100 bearish regime')
    if (datetime.now(timezone.utc).date()-d.DateTime.iloc[-1].date()).days>5:veto.append('Daily data stale (>5 calendar days)')
    # Circuit and corporate-event data are unverified; do not pretend a passed gate.
    status='AVOID' if veto else 'WATCH' if score<65 else 'BUY CANDIDATE' if score>=75 else 'WATCH'
    per_share=risk+close*cost_pct/100
    shares=max(0,int(min(capital*risk_pct/100/per_share,capital/(close*(1+cost_pct/100))))) if per_share>0 else 0
    return {'Close':round(close,2),'Score':score,'Score max available':score_max,'Status':status,
            'EMA20':round(ema20,2),'EMA50':round(ema50,2),'RSI14':round(rsi,1),'Daily ATR':round(atr,2),
            'Entry reference':round(close,2),'Stop reference':round(stop,2),'Stop distance %':round(stop_pct,2),
            'Target 1 (1R)':round(close+risk,2),'Target 2 (2R)':round(close+2*risk,2),
            'Resistance':round(resistance,2),'Room to resistance (R)':round(room/risk,2) if risk>0 else None,
            'Avg daily traded PKR':round(avg_value),'Volume ratio':round(vol_ratio,2),'Risk-sized shares':shares,
            'Veto reasons':'; '.join(veto) if veto else 'None', 'As of':str(d.DateTime.iloc[-1].date())}

def render_v12():
    st.divider();st.header('🧭 V12 | Daily Swing Decision Engine')
    st.caption('Daily trend determines setup; 5-minute candles remain for timing only. Scores are technical checklists, not probabilities.')
    a,b,c=st.columns(3)
    capital=a.number_input('Capital PKR',min_value=1000.,value=100000.,key='v12_cap')
    risk=b.number_input('Risk per trade %',min_value=.1,max_value=10.,value=1.,key='v12_risk')
    costs=c.number_input('Estimated round-trip costs %',min_value=0.,max_value=5.,value=.3,key='v12_cost')
    threshold=st.number_input('Minimum average daily traded value PKR',min_value=0.,value=1000000.,step=100000.,key='v12_liq')
    st.caption('KSE-100 automatically verified through pyPSX index history; unavailable or stale data vetoes BUY.')
    regime=None
    market_info=None
    sym=st.text_input('PSX stock',value='MARI',key='v12_symbol').strip().upper()
    if st.button('Analyze daily swing setup',key='v12_run'):
        try:
            from kse_auto import automatic_regime
            try:
                regime,market_info=automatic_regime()
                st.session_state['v12_market_info']=market_info
            except Exception as market_error:
                regime=None
                st.session_state['v12_market_info']={'Regime':'UNKNOWN','Reason':str(market_error)}
            d=fetch_daily(sym)
            result=evaluate(d,regime,capital,risk,costs,threshold)
            st.session_state['v12_result']=pd.DataFrame([{'Symbol':sym,**result}])
        except Exception as e:st.error(f'{sym}: {e}')
    info=st.session_state.get('v12_market_info')
    if info:
        st.write('**Automatic KSE-100 verification:**',info)
    result=st.session_state.get('v12_result')
    if isinstance(result,pd.DataFrame) and not result.empty:
        st.dataframe(result,use_container_width=True,hide_index=True)
        st.download_button('Download daily swing report',result.to_csv(index=False).encode(),'PSX_V12_swing.csv','text/csv',key='v12_export')
    st.warning('No BUY approval unless all available vetoes pass. Event/circuit gates remain unverified and must be checked separately. Targets are R-based reference levels, not forecasts. This module does not replace the existing scanner or backtest.')
