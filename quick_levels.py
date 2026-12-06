"""PSX V9 conditional trade setups, preserving existing scanner and portfolio."""
import numpy as np
import pandas as pd
import streamlit as st


def atr14(d):
    d=d.sort_values('DateTime').reset_index(drop=True)
    p=d.Close.shift(1)
    tr=pd.concat([d.High-d.Low,(d.High-p).abs(),(d.Low-p).abs()],axis=1).max(axis=1).iloc[1:]
    if len(tr)<14:return np.nan
    value=float(tr.iloc[:14].mean())
    for t in tr.iloc[14:]:value=(13*value+float(t))/14
    return value


def render_quick_levels():
    st.divider()
    st.header('🎯 V9 | Smart Buying Zones & Short-Term Targets')
    st.caption('Observed close is NOT the buying zone. Setups use prior completed candles, support/resistance and ATR. No orders.')
    bars=st.session_state.get('bars',{})
    scanner=st.session_state.get('rows',pd.DataFrame())
    if not bars:
        st.info('Scanner mein pehle genuine 5-minute data Analyze karo.')
        return
    a,b,c=st.columns(3)
    lookback=a.slider('Previous candle lookback',10,60,20,5,key='v9_lookback')
    stop_multiple=b.slider('Stop buffer (ATR)',0.25,3.0,0.75,0.25,key='v9_buffer')
    breakout_buffer=c.slider('Breakout buffer (ATR)',0.0,1.0,0.25,0.05,key='v9_breakout')
    mode=st.radio('Scenario',['Support-zone entry (conditional)','Breakout entry (conditional)','My actual purchase price'],horizontal=True,key='v9_scenario')
    manual_symbol=None;manual_buy=None
    if mode=='My actual purchase price':
        manual_symbol=st.selectbox('Holding stock',sorted(bars),key='v9_symbol')
        manual_buy=st.number_input('Actual purchase price (PKR)',min_value=.01,value=float(bars[manual_symbol].Close.iloc[-1]),step=.1,key='v9_buy')
    output=[]
    for symbol,d in sorted(bars.items()):
        if mode=='My actual purchase price' and symbol!=manual_symbol:continue
        d=d.sort_values('DateTime').reset_index(drop=True)
        if len(d)<max(50,lookback+15):continue
        close=float(d.Close.iloc[-1]);v=atr14(d)
        if not np.isfinite(v) or v<=0:continue
        prior=d.iloc[-lookback-1:-1]
        support=float(prior.Low.min());resistance=float(prior.High.max())
        # Support zone is explicitly separate from the last market close.
        zone_low=max(0,support-.25*v);zone_high=support+.25*v
        if mode=='Support-zone entry (conditional)':
            entry=support;zone=f'{zone_low:.2f} - {zone_high:.2f}'
            stop=max(0,support-stop_multiple*v)
            condition='Only after bullish reversal confirmation near support'
        elif mode=='Breakout entry (conditional)':
            entry=resistance+breakout_buffer*v;zone=f'Above {entry:.2f}'
            stop=max(0,resistance-stop_multiple*v)
            condition='Only after completed 5m close above resistance + volume confirmation'
        else:
            entry=float(manual_buy);zone=f'Purchased at {entry:.2f}'
            stop=max(0,support-stop_multiple*v)
            condition='Existing holding; review stop independently of new-entry signal'
        risk=entry-stop
        target1=entry+risk if risk>0 else np.nan
        target2=entry+2*risk if risk>0 else np.nan
        match=scanner[scanner.Symbol==symbol] if isinstance(scanner,pd.DataFrame) and 'Symbol' in scanner.columns else pd.DataFrame()
        signal=str(match.iloc[0].get('Signal','Unknown')) if not match.empty else 'Unknown'
        status='REVIEW: stop >= entry' if risk<=0 else 'WAIT for condition' if mode!='My actual purchase price' else 'Holding risk reference'
        output.append({'Symbol':symbol,'Observed Close':round(close,2),'Setup':mode,
                       'Suggested Buying Zone':zone,'Reference Entry':round(entry,2),
                       'Stop-Loss Reference':round(stop,2),
                       'Short-Term Target 1 (1R)':round(target1,2) if np.isfinite(target1) else None,
                       'Short-Term Target 2 (2R)':round(target2,2) if np.isfinite(target2) else None,
                       'Risk/Share':round(risk,2) if risk>0 else None,
                       'Support':round(support,2),'Resistance':round(resistance,2),
                       'Scanner Signal':signal,'Confirmation':condition,'Status':status,
                       'Last 5m Bar':str(d.DateTime.iloc[-1])})
    if not output:
        st.warning('No eligible stocks with sufficient valid candles.')
        return
    report=pd.DataFrame(output)
    st.dataframe(report,use_container_width=True,hide_index=True)
    st.download_button('Download V9 trade setups CSV',report.to_csv(index=False).encode(),'PSX_V9_trade_setups.csv','text/csv',key='v9_download')
    st.warning('These are hypothetical support/breakout scenarios, not executable BUY recommendations. Targets are 1R/2R mathematical references, not forecast resistance levels. A WAIT scanner signal remains WAIT. Verify price freshness, liquidity, gaps and trading costs.')
