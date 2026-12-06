"""PSX Pro V4 add-on: portfolio risk management, no broker execution."""
import io
import numpy as np
import pandas as pd
import streamlit as st

FIELDS=['Symbol','Purchase Date','Purchase Price','Quantity','Initial Stop','Highest Since Entry']

def _blank():
    return pd.DataFrame(columns=FIELDS)

def _number(v):
    try:
        n=float(v)
        return n if np.isfinite(n) else np.nan
    except (ValueError,TypeError):return np.nan

def _atr(df):
    if df is None or len(df)<16:return np.nan
    d=df.sort_values('DateTime').reset_index(drop=True)
    p=d.Close.shift(1)
    tr=pd.concat([d.High-d.Low,(d.High-p).abs(),(d.Low-p).abs()],axis=1).max(axis=1).iloc[1:]
    a=float(tr.iloc[:14].mean())
    for v in tr.iloc[14:]:a=(13*a+float(v))/14
    return a

def render_portfolio():
    st.divider()
    st.header('💼 My Portfolio | Existing Holdings')
    st.caption('Independent of BUY/SELL/WAIT. Your holdings remain editable even when a stock has WAIT signal. No orders are placed.')
    if 'portfolio_holdings' not in st.session_state:st.session_state.portfolio_holdings=_blank()
    left,right=st.columns([2,1])
    with left:
        uploaded=st.file_uploader('Restore holdings from CSV',type='csv',key='portfolio_restore')
    with right:
        st.write('')
        if st.button('Load holdings CSV',key='portfolio_load'):
            if uploaded is None:st.warning('Select a CSV first.')
            else:
                try:
                    data=pd.read_csv(uploaded)
                    missing=set(FIELDS)-set(data.columns)
                    if missing:raise ValueError('Missing: '+', '.join(sorted(missing)))
                    st.session_state.portfolio_holdings=data[FIELDS].copy()
                    st.success('Holdings loaded. Review them before calculations.')
                except Exception as e:st.error(str(e))
    st.info('Add your own actual purchase prices and quantities. Never enter fictional holdings as real investments. Download holdings CSV to save them; this prototype does not store your portfolio permanently on a server.')
    edited=st.data_editor(st.session_state.portfolio_holdings,num_rows='dynamic',use_container_width=True,hide_index=True,key='portfolio_editor',column_config={
        'Symbol':st.column_config.TextColumn('PSX Symbol',help='e.g. PSO'),
        'Purchase Date':st.column_config.TextColumn('Purchase Date (YYYY-MM-DD)'),
        'Purchase Price':st.column_config.NumberColumn('Purchase Price (PKR)',min_value=0,format='%.2f'),
        'Quantity':st.column_config.NumberColumn('Shares',min_value=0,step=1,format='%d'),
        'Initial Stop':st.column_config.NumberColumn('Your existing stop (optional)',min_value=0,format='%.2f'),
        'Highest Since Entry':st.column_config.NumberColumn('Verified high since purchase (optional)',min_value=0,format='%.2f'),
    })
    st.session_state.portfolio_holdings=edited.copy()
    st.download_button('💾 Download holdings CSV',edited.to_csv(index=False).encode(),'PSX_my_holdings.csv','text/csv',key='portfolio_save')
    st.subheader('Risk settings')
    a,b,c=st.columns(3)
    with a:atr_mult=st.number_input('ATR stop multiplier',0.5,10.0,1.5,0.25,key='port_atr')
    with b:trail_pct=st.number_input('Trailing stop below verified high (%)',0.5,50.0,5.0,0.5,key='port_trail')
    with c:fee_pct=st.number_input('Estimated exit costs (%)',0.0,5.0,0.2,0.05,key='port_fee')
    st.caption('Stop reference = support − ATR multiplier × ATR, where available. Trailing stop = verified highest price since purchase × (1 − trailing %). Both are separate references, not automatic instructions. Do not raise a stop above the current price without reviewing the position.')
    rows=st.session_state.get('rows',pd.DataFrame())
    bars=st.session_state.get('bars',{})
    if not isinstance(rows,pd.DataFrame):rows=pd.DataFrame()
    results=[];issues=[]
    for i,holding in edited.iterrows():
        symbol=str(holding.get('Symbol','')).strip().upper()
        purchase=_number(holding.get('Purchase Price'));qty=_number(holding.get('Quantity'))
        if not symbol and pd.isna(purchase) and pd.isna(qty):continue
        if not symbol or not np.isfinite(purchase) or purchase<=0 or not np.isfinite(qty) or qty<=0 or qty!=int(qty):
            issues.append(f'Row {i+1}: enter symbol, positive purchase price and whole-number quantity.');continue
        match=rows[rows.Symbol==symbol] if 'Symbol' in rows else pd.DataFrame()
        price=float(match.iloc[0]['Close']) if not match.empty else np.nan
        source=str(match.iloc[0].get('Source','')) if not match.empty else 'Unavailable'
        timestamp=str(match.iloc[0].get('Last 5m','')) if not match.empty else 'Unavailable'
        support=_number(match.iloc[0].get('Support')) if not match.empty else np.nan
        atr=_atr(bars.get(symbol))
        initial=_number(holding.get('Initial Stop'))
        high=_number(holding.get('Highest Since Entry'))
        technical_stop=max(0,support-atr_mult*atr) if np.isfinite(support) and np.isfinite(atr) else np.nan
        trailing_stop=high*(1-trail_pct/100) if np.isfinite(high) and high>=purchase else np.nan
        invested=purchase*qty
        market_value=price*qty if np.isfinite(price) else np.nan
        gross=market_value-invested if np.isfinite(market_value) else np.nan
        estimated_net=gross-market_value*fee_pct/100 if np.isfinite(gross) else np.nan
        results.append({'Symbol':symbol,'Qty':int(qty),'Buy price':round(purchase,2),'Last observed':round(price,2) if np.isfinite(price) else None,
                        'Last bar':timestamp,'Source':source,'Cost basis':round(invested,2),'Market value':round(market_value,2) if np.isfinite(market_value) else None,
                        'Gross P/L':round(gross,2) if np.isfinite(gross) else None,'Estimated P/L after exit costs':round(estimated_net,2) if np.isfinite(estimated_net) else None,
                        'Initial stop':round(initial,2) if np.isfinite(initial) else None,'Technical stop ref.':round(technical_stop,2) if np.isfinite(technical_stop) else None,
                        'Trailing stop ref.':round(trailing_stop,2) if np.isfinite(trailing_stop) else None,
                        'Stop review': 'Review: below initial stop' if np.isfinite(price) and np.isfinite(initial) and price<=initial else 'Review: below technical ref.' if np.isfinite(price) and np.isfinite(technical_stop) and price<=technical_stop else 'No breach detected' if np.isfinite(price) else 'No market price'})
    for message in issues:st.warning(message)
    if not results:
        st.info('Add holdings above. Analyze those symbols in Scanner first to populate observed prices, ATR and support.')
        return
    result=pd.DataFrame(results)
    st.dataframe(result,use_container_width=True,hide_index=True)
    total_cost=result['Cost basis'].sum()
    priced=result.dropna(subset=['Market value'])
    a,b,c=st.columns(3)
    a.metric('Total purchase cost',f'PKR {total_cost:,.2f}')
    b.metric('Value of priced holdings only',f"PKR {priced['Market value'].sum():,.2f}")
    c.metric('Gross P/L on priced holdings',f"PKR {priced['Gross P/L'].sum():,.2f}" if len(priced) else 'Unavailable')
    if len(priced)<len(result):st.warning(f'{len(result)-len(priced)} holding(s) have no analyzed market price. Portfolio totals are incomplete; do not interpret the displayed value as full portfolio value.')
    st.download_button('Download portfolio risk report',result.to_csv(index=False).encode(),'PSX_portfolio_risk_report.csv','text/csv',key='portfolio_report')
    st.warning('Observed price is the last analyzed candle, not a live executable quote. Stops are reference levels only. Gaps, price limits, liquidity and transaction costs may prevent execution at the indicated price. Update Highest Since Entry manually from verified data.')
