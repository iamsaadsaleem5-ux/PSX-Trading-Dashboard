"""Standalone short-term trading level view for existing PSX Streamlit scanner."""
import numpy as np
import pandas as pd
import streamlit as st


def _atr(d, n=14):
    d=d.sort_values('DateTime').reset_index(drop=True)
    prev=d.Close.shift(1)
    tr=pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1).iloc[1:]
    a=float(tr.iloc[:n].mean())
    for value in tr.iloc[n:]:a=(a*(n-1)+float(value))/n
    return a


def render_quick_levels():
    st.divider()
    st.header('🎯 Quick Trade Levels | Short-Term')
    st.caption('Simple buying reference, stop-loss and short-term selling targets for analyzed PSX stocks. No order execution.')
    bars=st.session_state.get('bars',{})
    scanner=st.session_state.get('rows',pd.DataFrame())
    if not bars:
        st.info('Pehle Scanner mein stocks Analyze karo. Phir yahan levels show honge.')
        return
    left,right=st.columns(2)
    atr_factor=left.number_input('Stop distance (ATR multiplier)',min_value=0.5,max_value=5.0,value=1.5,step=0.25,key='ql_stop_mult')
    rr=right.number_input('Second target (risk multiple)',min_value=1.0,max_value=5.0,value=2.0,step=0.5,key='ql_rr')
    mode=st.radio('Buying reference', ['Last completed 5m close','Manual purchase price (existing holding)'],horizontal=True,key='ql_mode')
    manual_symbol=None;manual_price=None
    if mode.startswith('Manual'):
        manual_symbol=st.selectbox('Holding',sorted(bars),key='ql_symbol')
        manual_price=st.number_input('Your purchase price (PKR)',min_value=0.01,value=float(bars[manual_symbol].Close.iloc[-1]),step=0.1,key='ql_buy_price')
    rows=[]
    for symbol,d in sorted(bars.items()):
        if len(d)<30:continue
        d=d.sort_values('DateTime').reset_index(drop=True)
        close=float(d.Close.iloc[-1]);vol=_atr(d)
        if not np.isfinite(vol) or vol<=0:continue
        support=float(d.Low.tail(20).min());resistance=float(d.High.tail(20).max())
        if mode.startswith('Manual') and symbol!=manual_symbol:continue
        buy=float(manual_price) if mode.startswith('Manual') else close
        # Illustrative support/ATR stop: do not blindly tighten an existing stop.
        stop=max(0,support-atr_factor*vol)
        risk=buy-stop
        target1=buy+risk if risk>0 else np.nan
        target2=buy+rr*risk if risk>0 else np.nan
        status='REVIEW: stop at/above buying price' if risk<=0 else 'Illustrative levels only'
        match=scanner[scanner.Symbol==symbol] if isinstance(scanner,pd.DataFrame) and 'Symbol' in scanner.columns else pd.DataFrame()
        signal=str(match.iloc[0].get('Signal','Unknown')) if not match.empty else 'Unknown'
        rows.append({'Symbol':symbol,'Observed Close':round(close,2),'Buying Reference':round(buy,2),
                     'Stop-Loss Reference':round(stop,2),'Short-Term Target 1':round(target1,2) if np.isfinite(target1) else None,
                     'Short-Term Target 2':round(target2,2) if np.isfinite(target2) else None,
                     'Risk / Share':round(risk,2) if risk>0 else None,'Reward/Risk T2':round(rr,2) if risk>0 else None,
                     'Support':round(support,2),'Resistance':round(resistance,2),'Scanner Signal':signal,
                     'Last 5m Bar':str(d.DateTime.iloc[-1]),'Review':status})
    if not rows:
        st.warning('No eligible analyzed candles or stop is invalid.')
        return
    result=pd.DataFrame(rows)
    st.dataframe(result,use_container_width=True,hide_index=True)
    st.download_button('Download quick levels CSV',result.to_csv(index=False).encode(),'PSX_quick_trade_levels.csv','text/csv',key='ql_download')
    st.warning('These are mechanical ATR/support-based reference levels, NOT guaranteed short-term price predictions. A WAIT signal remains WAIT. The last candle may be stale. Check price, market hours, liquidity and risk before making any decision.')
