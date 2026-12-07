"""Additional research tools for the existing PSX dashboard. No broker execution."""
import io
from datetime import datetime,timezone
import numpy as np
import pandas as pd
import requests
import streamlit as st
from indicators import atr,position_size,equity_metrics

API='https://psxdata-api.fastapicloud.dev'

def _daily(symbol,days=420):
    from datetime import timedelta
    end=datetime.now(timezone.utc).date();start=end-timedelta(days=days)
    r=requests.get(f'{API}/stocks/{symbol}/historical',params={'start':str(start),'end':str(end)},timeout=25)
    r.raise_for_status();j=r.json();raw=j.get('data',[])
    if not isinstance(raw,list):raise ValueError('Invalid API data')
    d=pd.DataFrame(raw)
    if d.empty:return d
    d.columns=[str(c).lower() for c in d.columns]
    if not {'date','open','high','low','close','volume'}.issubset(d.columns):raise ValueError('Missing daily OHLCV columns')
    d['DateTime']=pd.to_datetime(d.date,errors='coerce')
    for col in ['open','high','low','close','volume']:d[col]=pd.to_numeric(d[col],errors='coerce')
    d=d.rename(columns={'open':'Open','high':'High','low':'Low','close':'Close','volume':'Volume'})
    d=d.dropna(subset=['DateTime','Open','High','Low','Close','Volume']).sort_values('DateTime')
    return d[(d.Close>0)&(d.High>=d[['Open','Close']].max(axis=1))&(d.Low<=d[['Open','Close']].min(axis=1))].reset_index(drop=True)

@st.cache_data(ttl=1800,show_spinner=False)
def daily(symbol):return _daily(symbol)

def _daily_backtest(d,cost):
    # Long-only EMA crossover; signals on close, fills at next bar open.
    d=d.sort_values('DateTime').reset_index(drop=True)
    if len(d)<250:return None
    fast=d.Close.ewm(span=9,adjust=False).mean();slow=d.Close.ewm(span=21,adjust=False).mean()
    entry=(fast>slow)&(fast.shift(1)<=slow.shift(1));exit_=(fast<slow)&(fast.shift(1)>=slow.shift(1))
    split=int(len(d)*.7);trades=[];position=None
    for i in range(22,len(d)-1):
        if position is None and entry.iloc[i]:position=(i+1,float(d.Open.iloc[i+1]))
        elif position is not None and exit_.iloc[i]:
            j,buy=position;sell=float(d.Open.iloc[i+1]);trades.append((j,i+1,sell/buy-1-cost/100));position=None
    out=[]
    for label,start,end in [('Training',0,split),('Holdout',split,len(d))]:
        returns=[ret for j,k,ret in trades if j>=start and k<end]
        metrics=equity_metrics(returns)
        hold=d.Close.iloc[end-1]/d.Close.iloc[start]-1
        out.append({'Period':label,'Bars':end-start,'Completed trades':len(returns),
                    'Status':'INSUFFICIENT SAMPLE' if len(returns)<30 else 'Sample gate passed',
                    'Strategy return %':round(metrics['return_pct'],2) if metrics else None,
                    'Max drawdown %':round(metrics['max_drawdown_pct'],2) if metrics else None,
                    'Buy-and-hold %':round(hold*100,2)})
    return pd.DataFrame(out)

def _journal():
    st.subheader('Signal journal / forward testing')
    st.caption('Journal records are manually confirmed and exportable. No claim of automated forward tracking or permanent cloud storage.')
    columns=['Recorded At','Symbol','Signal','Reference Entry','Stop','Target','Evaluation Date','Observed Exit','Outcome']
    if 'v11_journal' not in st.session_state:st.session_state.v11_journal=pd.DataFrame(columns=columns)
    upload=st.file_uploader('Restore journal CSV',type='csv',key='v11_journal_file')
    if st.button('Load journal CSV',key='v11_load_journal') and upload:
        try:
            d=pd.read_csv(upload)
            if not set(columns).issubset(d.columns):raise ValueError('Journal columns missing')
            st.session_state.v11_journal=d[columns].copy()
        except Exception as e:st.error(str(e))
    updated=st.data_editor(st.session_state.v11_journal,num_rows='dynamic',use_container_width=True,hide_index=True,key='v11_journal_editor')
    st.session_state.v11_journal=updated.copy()
    st.download_button('Download journal CSV',updated.to_csv(index=False).encode(),'PSX_signal_journal.csv','text/csv',key='v11_journal_export')
    st.caption('For honest forward-testing, record signals when generated, preserve their original timestamp and evaluate later without editing past entries.')

def _holdings_risk():
    st.subheader('Position sizing and portfolio risk')
    a,b,c=st.columns(3)
    capital=a.number_input('Trading capital (PKR)',min_value=1.0,value=100000.0,step=1000.0,key='v11_capital')
    risk_pct=b.number_input('Risk per trade (%)',min_value=.1,max_value=20.0,value=1.0,step=.1,key='v11_risk')
    fees=c.number_input('Estimated round-trip costs (%)',min_value=0.0,max_value=5.0,value=.3,step=.05,key='v11_cost')
    x,y=st.columns(2)
    entry=x.number_input('Planned entry price',min_value=.01,value=100.0,key='v11_entry')
    stop=y.number_input('Stop reference',min_value=0.0,value=95.0,key='v11_stop')
    shares=position_size(capital,risk_pct,entry,stop,fees)
    st.metric('Maximum shares under cash and risk budgets',f'{shares:,}')
    st.caption('Assumes whole shares, no leverage and fills at stop. Gap risk can exceed the risk budget.')
    holdings=st.session_state.get('portfolio_holdings',pd.DataFrame())
    if isinstance(holdings,pd.DataFrame) and len(holdings):
        rows=[]
        for _,r in holdings.iterrows():
            try:
                buy=float(r['Purchase Price']);qty=float(r['Quantity']);sl=float(r['Initial Stop'])
                if not all(np.isfinite([buy,qty,sl])) or buy<=0 or qty<=0 or sl<0:continue
                rows.append({'Symbol':str(r['Symbol']),'Risk to initial stop':max(0,buy-sl)*qty})
            except (TypeError,ValueError,KeyError):continue
        if rows:
            d=pd.DataFrame(rows);st.dataframe(d,use_container_width=True,hide_index=True)
            st.metric('Known risk as % of capital',f"{d['Risk to initial stop'].sum()/capital*100:.2f}%")
        else:st.warning('No valid initial stops entered; portfolio risk % cannot be calculated yet.')

def _health():
    st.subheader('Data health & liquidity')
    bars=st.session_state.get('bars',{})
    rows=[]
    for sym,d in sorted(bars.items()):
        if d.empty:continue
        d=d.sort_values('DateTime');last=pd.Timestamp(d.DateTime.iloc[-1]);last=last.tz_localize('UTC') if last.tzinfo is None else last.tz_convert('UTC')
        age=(pd.Timestamp.now(tz='UTC')-last).total_seconds()/60
        traded=(d.Close*d.Volume).tail(20).mean()
        rows.append({'Symbol':sym,'Last candle UTC':str(last),'Age minutes':round(age,1),'Average 20-bar volume':round(d.Volume.tail(20).mean(),0),
                     'Average 20-bar traded value PKR':round(traded,0),'Low-liquidity flag (illustrative)':bool(traded<500000)})
    if rows:st.dataframe(pd.DataFrame(rows),use_container_width=True,hide_index=True)
    else:st.info('Scanner mein pehle stocks Analyze karo.')
    st.caption('Weekend/closed-market ages are naturally high. Low-liquidity threshold is adjustable in future; this is not a verified exchange liquidity classification.')

def _market_filter():
    st.subheader('KSE-100 market context')
    st.caption('No unverified KSE-100 signal is fabricated. Upload genuine index daily close data to evaluate the trend.')
    file=st.file_uploader('KSE-100 CSV with Date,Close',type='csv',key='v11_kse')
    if file:
        try:
            d=pd.read_csv(file)
            if not {'Date','Close'}.issubset(d.columns):raise ValueError('CSV requires Date,Close')
            d['Date']=pd.to_datetime(d.Date,errors='coerce');d['Close']=pd.to_numeric(d.Close,errors='coerce')
            d=d.dropna().sort_values('Date')
            if len(d)<50:st.warning('At least 50 index dates required.')
            else:
                e20=d.Close.ewm(span=20,adjust=False).mean().iloc[-1];e50=d.Close.ewm(span=50,adjust=False).mean().iloc[-1]
                bearish=e20<e50
                st.warning('KSE-100 bearish: review/downgrade fresh BUY setups') if bearish else st.success('KSE-100 bullish by EMA20/50 filter')
                st.caption(f'Index date: {d.Date.iloc[-1].date()}; EMA20 {e20:,.2f}, EMA50 {e50:,.2f}. Informational only; does not automatically override scanner signals.')
        except Exception as e:st.error(str(e))

def render_v11():
    st.divider();st.header('🛡️ V11 | Risk, Daily Backtest & Data Quality')
    tabs=st.tabs(['Risk sizing','Daily backtest','Signal journal','Data health','KSE-100 filter'])
    with tabs[0]:_holdings_risk()
    with tabs[1]:
        st.subheader('Daily history, 70/30 split, minimum 30 trades')
        symbol=st.text_input('PSX symbol for daily backtest',value='MARI',key='v11_daily_symbol').strip().upper()
        cost=st.number_input('Estimated total trade costs (%)',0.0,5.0,.3,.05,key='v11_daily_cost')
        if st.button('Run daily backtest',key='v11_daily_run'):
            try:
                d=daily(symbol)
                result=_daily_backtest(d,cost)
                if result is None:st.warning(f'{symbol}: fewer than 250 valid daily records; backtest not run.')
                else:
                    st.dataframe(result,use_container_width=True,hide_index=True)
                    st.download_button('Export daily backtest CSV',result.to_csv(index=False).encode(),'PSX_daily_backtest.csv','text/csv',key='v11_daily_export')
            except Exception as e:st.error(f'Daily data error: {e}')
        st.warning('EMA crossover only, long-only, next-open execution. Buy-and-hold is a reference comparison, not a KSE-100 benchmark. Holdout may have fewer than 30 trades and is labeled insufficient. No claim of predictive accuracy.')
    with tabs[2]:_journal()
    with tabs[3]:_health()
    with tabs[4]:_market_filter()
