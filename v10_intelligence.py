"""PSX V10 non-executing research add-on for an existing Streamlit dashboard."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st


def _frame(df):
    needed={'DateTime','Open','High','Low','Close','Volume'}
    if df is None or not needed.issubset(df.columns):return pd.DataFrame()
    d=df.sort_values('DateTime').copy().reset_index(drop=True)
    for c in ['Open','High','Low','Close','Volume']:d[c]=pd.to_numeric(d[c],errors='coerce')
    return d.dropna(subset=list(needed)).reset_index(drop=True)


def _features(d):
    c=d.Close
    e9=c.ewm(span=9,adjust=False).mean();e21=c.ewm(span=21,adjust=False).mean()
    delta=c.diff();g=delta.clip(lower=0).ewm(alpha=1/14,adjust=False).mean()
    l=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean()
    rsi=(100-100/(1+g/l.replace(0,np.nan))).fillna(50)
    prev=c.shift(1)
    tr=pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1)
    atr=tr.ewm(alpha=1/14,adjust=False).mean()
    volume_avg=d.Volume.shift(1).rolling(20).mean()
    return e9,e21,rsi,atr,volume_avg


def _trades(d,strategy,fee):
    e9,e21,rsi,atr,volume_avg=_features(d)
    cross_up=(e9>e21)&(e9.shift(1)<=e21.shift(1))
    cross_down=(e9<e21)&(e9.shift(1)>=e21.shift(1))
    if strategy=='EMA crossover':
        entry=cross_up;exit_=cross_down
    elif strategy=='EMA + RSI + volume':
        entry=cross_up & (rsi>=50)&(rsi<=70)&(d.Volume>=1.2*volume_avg)
        exit_=cross_down | (rsi<45)
    else:
        prior_high=d.High.shift(1).rolling(20).max()
        prior_low=d.Low.shift(1).rolling(20).min()
        entry=(d.Close>prior_high)&(d.Close.shift(1)<=prior_high.shift(1))&(d.Volume>=1.2*volume_avg)
        exit_=(d.Close<prior_low)|(e9<e21)
    position=None;trades=[]
    for i in range(30,len(d)-1):
        if position is None and bool(entry.iloc[i]):
            position=(i+1,float(d.Open.iloc[i+1]))
        elif position is not None and bool(exit_.iloc[i]):
            j,buy=position;sell=float(d.Open.iloc[i+1]);ret=sell/buy-1-fee/100
            trades.append((j,i+1,ret));position=None
    # Open positions are not counted as completed trades.
    return trades


def _backtest_table(bars,fee):
    rows=[]
    for sym,raw in sorted(bars.items()):
        d=_frame(raw)
        if len(d)<60:continue
        split=int(len(d)*.7)
        for strategy in ['EMA crossover','EMA + RSI + volume','20-bar breakout + volume']:
            for segment,start,end in [('Training',0,split),('Holdout',split,len(d))]:
                # Indicators computed on the full historical prefix; trades only measured inside segment.
                trades=[t for t in _trades(d.iloc[:end].copy(),strategy,fee) if t[0]>=start and t[1]<end]
                returns=np.array([t[2] for t in trades],dtype=float)
                equity=np.cumprod(1+returns) if len(returns) else np.array([])
                peak=np.maximum.accumulate(np.r_[1,equity])[1:] if len(equity) else np.array([])
                dd=float(np.min(equity/peak-1))*100 if len(equity) else None
                profit=returns[returns>0].sum();loss=-returns[returns<0].sum()
                rows.append({'Symbol':sym,'Strategy':strategy,'Period':segment,'Trades':len(trades),
                             'Win rate %':round(float((returns>0).mean()*100),1) if len(returns) else None,
                             'Compounded %':round(float((equity[-1]-1)*100),2) if len(equity) else None,
                             'Max drawdown %':round(dd,2) if dd is not None else None,
                             'Profit factor':round(float(profit/loss),2) if loss>0 else None})
    return pd.DataFrame(rows)


def _smart_structure(d):
    # All levels are prior-bar references; no lookahead on the latest candle.
    if len(d)<35:return None
    close=float(d.Close.iloc[-1]);high=float(d.High.iloc[-1]);low=float(d.Low.iloc[-1])
    prior=d.iloc[-21:-1]
    h=float(prior.High.max());l=float(prior.Low.min())
    bos_up=close>h;bos_down=close<l
    sweep_high=high>h and close<h
    sweep_low=low<l and close>l
    fvg_bull=bool(d.Low.iloc[-1]>d.High.iloc[-3])
    fvg_bear=bool(d.High.iloc[-1]<d.Low.iloc[-3])
    # Simple displacement candle proxy, not a verified institutional order block.
    body=abs(float(d.Close.iloc[-1]-d.Open.iloc[-1]));span=max(float(d.High.iloc[-1]-d.Low.iloc[-1]),1e-9)
    displacement=body/span>=.7
    return {'Prior 20-bar high':round(h,2),'Prior 20-bar low':round(l,2),
            'BOS up':bos_up,'BOS down':bos_down,'High liquidity sweep':sweep_high,
            'Low liquidity sweep':sweep_low,'Bullish 3-candle FVG':fvg_bull,
            'Bearish 3-candle FVG':fvg_bear,'Displacement candle':displacement}


def _portfolio_risk():
    holdings=st.session_state.get('portfolio_holdings',pd.DataFrame())
    if not isinstance(holdings,pd.DataFrame) or holdings.empty:
        st.info('My Portfolio mein holdings load karo; phir risk analysis yahan aayega.')
        return
    bars=st.session_state.get('bars',{})
    rows=[]
    for _,h in holdings.iterrows():
        sym=str(h.get('Symbol','')).strip().upper()
        try:buy=float(h.get('Purchase Price'));qty=float(h.get('Quantity'))
        except (TypeError,ValueError):continue
        if not sym or not np.isfinite(buy) or buy<=0 or not np.isfinite(qty) or qty<=0:continue
        d=_frame(bars.get(sym))
        initial=pd.to_numeric(pd.Series([h.get('Initial Stop')]),errors='coerce').iloc[0]
        stop=float(initial) if np.isfinite(initial) and initial>0 else np.nan
        if len(d)>=20:
            _,_,_,atr,_=_features(d)
            technical=max(0,float(d.Low.tail(20).min())-1.5*float(atr.iloc[-1]))
            if not np.isfinite(stop):stop=technical
        exposure=buy*qty
        risk=max(0,(buy-stop)*qty) if np.isfinite(stop) else np.nan
        rows.append({'Symbol':sym,'Cost basis':round(exposure,2),'Stop reference':round(stop,2) if np.isfinite(stop) else None,
                     'Risk to stop (PKR)':round(risk,2) if np.isfinite(risk) else None,
                     'Stop source':'User initial stop' if np.isfinite(initial) and initial>0 else '5m support/ATR' if len(d)>=20 else 'Unavailable'})
    if not rows:st.info('No valid holdings.');return
    report=pd.DataFrame(rows)
    st.dataframe(report,use_container_width=True,hide_index=True)
    known=report.dropna(subset=['Risk to stop (PKR)'])
    st.metric('Known risk-to-stop total',f"PKR {known['Risk to stop (PKR)'].sum():,.2f}")
    if len(known)<len(report):st.warning(f'{len(report)-len(known)} holdings have no usable stop reference; total risk is incomplete.')
    st.download_button('Download portfolio risk CSV',report.to_csv(index=False).encode(),'PSX_V10_portfolio_risk.csv','text/csv',key='v10_risk_export')
    st.caption('Risk to stop assumes fills at the stop and excludes gaps, slippage, brokerage, taxes and correlation. Not maximum possible loss.')


def render_v10():
    st.divider();st.header('🧠 V10 | Strategy & Risk Intelligence')
    tabs=st.tabs(['Strategy comparison','Portfolio risk','Smart price action'])
    bars=st.session_state.get('bars',{})
    with tabs[0]:
        st.subheader('Three rule-based strategies, training vs holdout')
        fee=st.number_input('Round-trip costs and slippage (%)',0.0,5.0,0.25,0.05,key='v10_fee')
        if not bars:st.info('Scanner mein pehle genuine 5m candles analyze karo.')
        else:
            result=_backtest_table(bars,fee)
            if result.empty:st.warning('At least 60 valid 5m candles per symbol required.')
            else:
                st.dataframe(result,use_container_width=True,hide_index=True)
                st.download_button('Download strategy comparison',result.to_csv(index=False).encode(),'PSX_V10_backtests.csv','text/csv',key='v10_bt_export')
        st.warning('Educational simplified long-only next-open backtest. Holdout trades start after the 70% split, but indicators use earlier price history. No intrabar stops, capital allocation, circuit limits or taxes. Small samples and parameter selection can mislead.')
    with tabs[1]:
        st.subheader('Portfolio risk to stop')
        _portfolio_risk()
    with tabs[2]:
        st.subheader('BOS, liquidity sweep and fair-value gap candidates')
        if not bars:st.info('Scanner mein pehle data Analyze karo.')
        else:
            out=[]
            for sym,raw in sorted(bars.items()):
                d=_frame(raw);res=_smart_structure(d)
                if res:out.append({'Symbol':sym,**res})
            if out:
                report=pd.DataFrame(out)
                st.dataframe(report,use_container_width=True,hide_index=True)
                st.download_button('Download smart price-action signals',report.to_csv(index=False).encode(),'PSX_V10_smart_structure.csv','text/csv',key='v10_pa_export')
            else:st.warning('Insufficient candles for structure checks.')
        st.caption('These are mechanical proxies, not institutionally verified order blocks or reliable reversal predictions. CHoCH and order-block validation are not claimed in this module.')
