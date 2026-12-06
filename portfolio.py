"""PSX Portfolio V6: last analyzed intraday prices with clearly labeled daily fallback."""
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd
import requests
import streamlit as st

PKT = timezone(timedelta(hours=5))
API = 'https://psxdata-api.fastapicloud.dev'
FIELDS = ['Symbol','Purchase Date','Purchase Price','Quantity','Initial Stop','Highest Since Entry']

def num(value):
    try:
        n = float(value)
        return n if np.isfinite(n) else np.nan
    except (ValueError, TypeError):
        return np.nan

@st.cache_data(ttl=1800, show_spinner=False)
def daily_fallback(symbol):
    end = datetime.now(PKT).date()
    start = end - timedelta(days=45)
    response = requests.get(f'{API}/stocks/{symbol}/historical',
                            params={'start':start.isoformat(),'end':end.isoformat()},timeout=20)
    response.raise_for_status()
    payload = response.json()
    raw = payload.get('data', []) if isinstance(payload,dict) else []
    if not isinstance(raw,list) or not raw:
        raise ValueError('No daily prices returned')
    df = pd.DataFrame(raw)
    if not {'date','close'}.issubset(df.columns):
        raise ValueError('Daily response missing date/close')
    df['date'] = pd.to_datetime(df['date'],errors='coerce')
    df['close'] = pd.to_numeric(df['close'],errors='coerce')
    df = df.dropna(subset=['date','close'])
    df = df[df.close>0].sort_values('date')
    if df.empty:
        raise ValueError('No valid daily closing prices')
    last = df.iloc[-1]
    return float(last['close']), str(last['date'].date()), bool(payload.get('meta',{}).get('cached',False))

def atr_5m(bars):
    if bars is None or len(bars)<16:return np.nan
    d = bars.sort_values('DateTime').reset_index(drop=True)
    prev = d.Close.shift(1)
    tr = pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1).iloc[1:]
    a = float(tr.iloc[:14].mean())
    for value in tr.iloc[14:]:a=(13*a+float(value))/14
    return a

def render_portfolio():
    st.divider()
    st.header('💼 My Portfolio V6 | All Holdings')
    st.caption('Existing positions are assessed independently of BUY/SELL/WAIT. No automatic orders.')
    if 'portfolio_holdings' not in st.session_state:
        st.session_state['portfolio_holdings'] = pd.DataFrame(columns=FIELDS)
    uploaded = st.file_uploader('Restore holdings CSV',type='csv',key='v6_holdings_upload')
    if st.button('Load holdings CSV',key='v6_load'):
        if uploaded is None:st.warning('Select a CSV first.')
        else:
            try:
                df = pd.read_csv(uploaded)
                missing = set(FIELDS)-set(df.columns)
                if missing:raise ValueError('Missing columns: '+', '.join(sorted(missing)))
                st.session_state['portfolio_holdings'] = df[FIELDS].copy()
                st.success('Holdings loaded. Review the entries.')
            except Exception as error:st.error(str(error))
    edited = st.data_editor(st.session_state['portfolio_holdings'],num_rows='dynamic',hide_index=True,use_container_width=True,
                            key='v6_portfolio_editor')
    st.session_state['portfolio_holdings'] = edited.copy()
    st.download_button('Download holdings CSV',edited.to_csv(index=False).encode(),
                       'PSX_holdings.csv','text/csv',key='v6_save')
    a,b,c = st.columns(3)
    atr_mult = a.number_input('ATR stop multiplier',0.5,10.0,1.5,0.25,key='v6_atr')
    trail_pct = b.number_input('Trailing stop below verified high (%)',0.5,50.0,5.0,0.5,key='v6_trail')
    exit_cost = c.number_input('Estimated exit costs (%)',0.0,5.0,0.2,0.05,key='v6_cost')
    enable_fallback = st.checkbox('Use automatic DAILY close when 5-minute price is missing',value=True)
    st.caption('Daily fallback is explicitly labeled and may be delayed. Intraday ATR/support stop is never calculated from a daily close alone.')
    if edited.empty:
        st.info('Add holdings or upload a CSV.');return
    intraday = st.session_state.get('rows',pd.DataFrame())
    if not isinstance(intraday,pd.DataFrame):intraday=pd.DataFrame()
    bars = st.session_state.get('bars',{})
    results=[];issues=[]
    for idx,row in edited.iterrows():
        symbol=str(row.get('Symbol','')).strip().upper()
        purchase=num(row.get('Purchase Price'));qty=num(row.get('Quantity'))
        if not symbol and not np.isfinite(purchase) and not np.isfinite(qty):continue
        if not symbol or not np.isfinite(purchase) or purchase<=0 or not np.isfinite(qty) or qty<=0 or not qty.is_integer():
            issues.append(f'Row {idx+1}: valid symbol, positive purchase price and integer shares required.');continue
        price=np.nan;source='Unavailable';asof='Unavailable';support=np.nan;atr=np.nan
        if 'Symbol' in intraday.columns:
            matches=intraday[intraday.Symbol.astype(str).str.upper()==symbol]
            if not matches.empty:
                record=matches.iloc[0];price=num(record.get('Close'));source=str(record.get('Source','AUTO 5M'))
                asof=str(record.get('Last 5m','Unavailable'))
                support=num(record.get('Support'));atr=atr_5m(bars.get(symbol))
        if not np.isfinite(price) and enable_fallback:
            try:
                price,asof,cached=daily_fallback(symbol)
                source='DAILY CLOSE'+(' (cached)' if cached else '')
            except Exception as error:issues.append(f'{symbol}: daily fallback unavailable ({error})')
        initial=num(row.get('Initial Stop'));highest=num(row.get('Highest Since Entry'))
        technical=max(0,support-atr_mult*atr) if np.isfinite(support) and np.isfinite(atr) else np.nan
        trailing=highest*(1-trail_pct/100) if np.isfinite(highest) and highest>=purchase else np.nan
        cost=purchase*qty;value=price*qty if np.isfinite(price) else np.nan
        gross=value-cost if np.isfinite(value) else np.nan
        net=gross-value*exit_cost/100 if np.isfinite(gross) else np.nan
        breached=[]
        if np.isfinite(price) and np.isfinite(initial) and price<=initial:breached.append('Initial stop')
        if np.isfinite(price) and np.isfinite(technical) and price<=technical:breached.append('Technical ref.')
        if np.isfinite(price) and np.isfinite(trailing) and price<=trailing:breached.append('Trailing ref.')
        results.append({'Symbol':symbol,'Qty':int(qty),'Buy price':round(purchase,2),'Observed price':round(price,2) if np.isfinite(price) else None,
                        'Price source':source,'As of':asof,'Cost basis':round(cost,2),
                        'Market value':round(value,2) if np.isfinite(value) else None,
                        'Gross P/L':round(gross,2) if np.isfinite(gross) else None,
                        'Est. P/L after exit costs':round(net,2) if np.isfinite(net) else None,
                        'Initial stop':round(initial,2) if np.isfinite(initial) else None,
                        '5m technical stop ref.':round(technical,2) if np.isfinite(technical) else None,
                        'Trailing stop ref.':round(trailing,2) if np.isfinite(trailing) else None,
                        'Review':', '.join(breached) if breached else 'No reference breached' if np.isfinite(price) else 'No price'})
    if issues:
        with st.expander(f'{len(issues)} data warnings',expanded=False):
            for issue in issues:st.warning(issue)
    if not results:
        st.info('No valid holdings.');return
    result=pd.DataFrame(results)
    st.dataframe(result,use_container_width=True,hide_index=True)
    valid=result.dropna(subset=['Market value'])
    a,b,c=st.columns(3)
    a.metric('Total purchase cost',f"PKR {result['Cost basis'].sum():,.2f}")
    b.metric('Value of priced holdings',f"PKR {valid['Market value'].sum():,.2f}")
    c.metric('Gross P/L of priced holdings',f"PKR {valid['Gross P/L'].sum():,.2f}" if len(valid) else 'Unavailable')
    if len(valid)<len(result):st.warning(f'{len(result)-len(valid)} holdings still have no price; portfolio totals are incomplete.')
    st.download_button('Download portfolio risk report',result.to_csv(index=False).encode(),
                       'PSX_portfolio_risk.csv','text/csv',key='v6_report')
    st.warning('Daily close is not a live executable quote. Stops are reference levels, not guaranteed fills. Trading costs, liquidity and exchange price limits can affect actual exits. Save holdings CSV for future sessions.')
