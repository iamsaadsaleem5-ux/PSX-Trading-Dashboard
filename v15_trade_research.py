"""V15: non-executing PSX research using completed candles. No predictive accuracy claim."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

def frame(raw):
    if raw is None or len(raw)==0:raise ValueError('No candles')
    d=pd.DataFrame(raw).copy();d.columns=[str(c).strip().lower() for c in d.columns]
    if 'datetime' in d:d=d.rename(columns={'datetime':'date'})
    elif 'timestamp' in d:d=d.rename(columns={'timestamp':'date'})
    required=['open','high','low','close','volume']
    if not set(required).issubset(d.columns):raise ValueError('Need Open,High,Low,Close,Volume')
    for c in required:d[c]=pd.to_numeric(d[c],errors='coerce')
    d=d.dropna(subset=required)
    d=d[(d.low>0)&(d.high>=d[['open','close','low']].max(axis=1))&(d.low<=d[['open','close']].min(axis=1))&(d.volume>=0)]
    if 'date' in d:
        d['date']=pd.to_datetime(d.date,utc=True,errors='coerce');d=d.dropna(subset=['date']).sort_values('date').drop_duplicates('date',keep='last')
    else:d=d.reset_index(drop=True);d['date']=np.arange(len(d))
    return d.reset_index(drop=True)

def evaluate(raw,lookback=20,volume_multiple=1.2,cost_pct=.3,capital=100000,risk_pct=1):
    d=frame(raw)
    if len(d)<max(50,lookback+20):raise ValueError('At least 50 valid completed bars needed')
    prev=d.close.shift(1)
    tr=pd.concat([d.high-d.low,(d.high-prev).abs(),(d.low-prev).abs()],axis=1).max(axis=1)
    d['atr']=tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    d['support']=d.low.shift(1).rolling(lookback).min()
    d['resistance']=d.high.shift(1).rolling(lookback).max()
    d['vavg']=d.volume.shift(1).rolling(20).mean()
    d['breakout']=(d.close>d.resistance)&(d.close.shift(1)<=d.resistance.shift(1))&(d.volume>=volume_multiple*d.vavg)&(d.vavg>0)
    # Bullish FVG: last completed candle low above candle two bars earlier high.
    d['bull_fvg']=d.low>d.high.shift(2)
    # Liquidity sweep: undercut prior support, then close back above it.
    d['sweep']= (d.low<d.support)&(d.close>d.support)
    events=[]
    for j in range(max(lookback+1,len(d)-12),len(d)-1):
        if bool(d.breakout.iloc[j]):
            level=float(d.resistance.iloc[j]);a=float(d.atr.iloc[j])
            for k in range(j+1,min(j+9,len(d))):
                r=d.iloc[k]
                if r.low<=level+.25*a and r.low>=level-.5*a and r.close>level and r.close>r.open and r.vavg>0 and r.volume>=volume_multiple*r.vavg:
                    events.append(('BREAKOUT RETEST',k,level));break
    for k in range(max(lookback+1,len(d)-9),len(d)):
        r=d.iloc[k];a=float(r.atr)
        if r.low<=r.support+.25*a and r.low>=r.support-.5*a and r.close>r.support and r.close>r.open and r.vavg>0 and r.volume>=volume_multiple*r.vavg:
            events.append(('SUPPORT BOUNCE',k,float(r.support)))
    recent=[e for e in events if e[1]>=len(d)-2]
    event=max(recent,key=lambda e:e[1]) if recent else None
    status=event[0]+' CANDIDATE' if event else 'WATCH / NO RECENT CONFIRMATION'
    close=float(d.close.iloc[-1]);a=float(d.atr.iloc[-1]);entry=stop=t1=t2=None;shares=0;warnings=[]
    if event:
        _,k,level=event;entry=close;stop=max(0,min(level,float(d.low.iloc[max(0,k-10):k+1].min()))-.5*a)
        risk=entry-stop
        if risk<=0:entry=stop=None;status='WATCH / INVALID STOP'
        else:
            t1=entry+2*risk;t2=entry+3*risk
            per_share=risk+entry*cost_pct/100
            shares=max(0,int(min(capital*risk_pct/100/per_share,capital/(entry*(1+cost_pct/100))))) if per_share>0 else 0
            if float(d.resistance.iloc[-1])-entry<1.5*risk:warnings.append('Less than 1.5R room to prior resistance')
            if risk/entry>.10:warnings.append('Stop wider than 10%')
            if risk<3*entry*cost_pct/100:warnings.append('1R less than 3x costs')
    # Simplified candidate order block: latest bearish candle preceding bullish displacement.
    blocks=[]
    for k in range(max(2,len(d)-35),len(d)-1):
        old=d.iloc[k];nextbar=d.iloc[k+1]
        if old.close<old.open and nextbar.close>nextbar.open and (nextbar.close-nextbar.open)>=1.2*float(d.atr.iloc[k+1]) and nextbar.close>old.high:
            blocks.append((k,float(old.low),float(old.high)))
    ob=blocks[-1] if blocks else None
    mitigation=bool(ob and d.low.iloc[ob[0]+2:].le(ob[2]).any())
    breaker=bool(ob and d.close.iloc[ob[0]+2:].lt(ob[1]).any())
    return d,dict(status=status,entry=entry,stop=stop,target1=t1,target2=t2,shares=shares,warnings=warnings,
        bullish_fvg=bool(d.bull_fvg.iloc[-1]),liquidity_sweep=bool(d.sweep.iloc[-1]),
        order_block=ob,mitigation_test=mitigation,breaker_candidate=breaker)

def render_v15():
    st.divider();st.header('🎯 V15 | Retest, SMC Candidates & Visual Trade Plan')
    st.caption('Combines the video concepts as rule-based research, not verified institutional orders or a proven 1% trading strategy.')
    bars=st.session_state.get('bars',{})
    uploaded=st.file_uploader('Optional OHLCV CSV (DateTime,Open,High,Low,Close,Volume)',type='csv',key='v15_csv')
    if uploaded is not None:
        raw=pd.read_csv(uploaded);sym='CSV'
        if 'Symbol' in raw:
            choices=sorted(raw.Symbol.dropna().astype(str).unique());sym=st.selectbox('CSV stock',choices,key='v15_csv_sym');raw=raw[raw.Symbol.astype(str)==sym]
    elif bars:
        sym=st.selectbox('Scanned stock',sorted(bars),key='v15_sym');raw=bars[sym]
    else:st.info('Run Scanner > Analyze data first, or upload a genuine OHLCV CSV.');return
    a,b,c=st.columns(3)
    lookback=a.slider('Prior bar lookback',10,60,20,key='v15_lb')
    vm=b.slider('Volume confirmation multiplier',1.,3.,1.2,.1,key='v15_vm')
    fee=c.number_input('Estimated round-trip costs %',0.,5.,.3,.05,key='v15_fee')
    x,y=st.columns(2)
    capital=x.number_input('Trading capital PKR',1000.,100000000.,100000.,1000.,key='v15_cap')
    risk_pct=y.number_input('Risk per trade %',.1,5.,1.,.1,key='v15_risk')
    try:d,r=evaluate(raw,lookback,vm,fee,capital,risk_pct)
    except Exception as e:st.warning(f'{sym}: {e}');return
    st.subheader(f'{sym}: {r["status"]}')
    if r['entry'] is None:st.info('No recent confirmed entry. Stops and targets deliberately omitted.')
    else:
        cols=st.columns(5)
        for col,label,key in zip(cols,['Entry','Stop','Target 1 (2R)','Target 2 (3R)','Risk-sized shares'],['entry','stop','target1','target2','shares']):
            col.metric(label,f'{r[key]:,.2f}' if key!='shares' else f'{r[key]:,}')
    st.write('SMC research flags:',{'Bullish FVG latest':r['bullish_fvg'],'Liquidity sweep latest':r['liquidity_sweep'],
       'Order-block candidate':r['order_block'] is not None,'Mitigation touched':r['mitigation_test'],'Breaker candidate':r['breaker_candidate']})
    for w in r['warnings']:st.warning('Risk veto: '+w)
    y=d.tail(120);fig=go.Figure(go.Candlestick(x=y.date,open=y.open,high=y.high,low=y.low,close=y.close,name='OHLC'))
    for name,v,col in [('Support',d.support.iloc[-1],'teal'),('Resistance',d.resistance.iloc[-1],'orange')]:
        if np.isfinite(v):fig.add_hline(y=float(v),line_dash='dot',line_color=col,annotation_text=name)
    if r['order_block']:
        _,lo,hi=r['order_block'];fig.add_hrect(y0=lo,y1=hi,fillcolor='rgba(30,150,200,.12)',line_width=0,annotation_text='OB candidate')
    if r['entry'] is not None:
        for name,key,col in [('Entry','entry','blue'),('Stop','stop','red'),('Target 1','target1','green'),('Target 2','target2','darkgreen')]:fig.add_hline(y=r[key],line_dash='dash',line_color=col,annotation_text=name)
    fig.update_layout(height=510,xaxis_rangeslider_visible=False,margin=dict(l=10,r=15,t=20,b=10))
    st.plotly_chart(fig,use_container_width=True)
    report={k:('; '.join(v) if isinstance(v,list) else str(v) if isinstance(v,tuple) else v) for k,v in r.items()}
    st.download_button('Download V15 research CSV',pd.DataFrame([{'Symbol':sym,'As of':str(d.date.iloc[-1]),**report}]).to_csv(index=False).encode(),'PSX_V15_research.csv','text/csv',key='v15_export')
    st.warning('Not an approved BUY signal. V12 daily swing, KSE-100 regime, liquidity, freshness, corporate events and PSX price limits must be checked separately. Long-period backtest claims in videos are not independently verified.')
