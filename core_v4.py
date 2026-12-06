import os
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import requests
import streamlit as st

PKT = timezone(timedelta(hours=5))
API = 'https://psxdata-api.fastapicloud.dev'
COLUMNS = ['DateTime','Symbol','Open','High','Low','Close','Volume']
st.set_page_config(page_title='PSX Pro V4',page_icon='📈',layout='wide')
st.title('📈 PSX Pro V4 | Chart & Signal Research')
st.caption('5m, 15m, 1H, Daily • Chart levels • RSI/MACD/Volume • No orders')

@st.cache_data(ttl=1800)
def universe():
    r=requests.get(API+'/stocks',timeout=25);r.raise_for_status();x=r.json();items=x.get('data',[]) if isinstance(x,dict) else x
    return sorted({(z if isinstance(z,str) else z.get('symbol','')).strip().upper() for z in items if isinstance(z,(str,dict)) and (z if isinstance(z,str) else z.get('symbol',''))})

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
    df=pd.DataFrame(raw).copy()
    if df.empty:return pd.DataFrame(columns=COLUMNS)
    if isinstance(raw,pd.DataFrame) and isinstance(raw.index,pd.DatetimeIndex) and 'datetime' not in [str(c).lower() for c in df.columns]:df['datetime']=raw.index.to_list()
    df.columns=[str(c).strip().lower() for c in df.columns]
    if 'datetime' not in df and 'date' in df:df=df.rename(columns={'date':'datetime'})
    if 'symbol' not in df and symbol:df['symbol']=symbol
    required=[x.lower() for x in COLUMNS]
    missing=set(required)-set(df.columns)
    if missing:raise ValueError('Missing: '+', '.join(sorted(missing)))
    df=df[required].copy()
    def ts(value):
        try:
            t=pd.Timestamp(value)
            if pd.isna(t):return pd.NaT
            return (t.tz_localize(PKT) if t.tzinfo is None else t).tz_convert('UTC')
        except (ValueError,TypeError):return pd.NaT
    df['datetime']=pd.to_datetime(df['datetime'].map(ts),utc=True)
    df['symbol']=df['symbol'].astype(str).str.strip().str.upper()
    for c in ['open','high','low','close','volume']:df[c]=pd.to_numeric(df[c],errors='coerce')
    df=df.dropna(subset=required)
    ok=(df[['open','high','low','close']]>0).all(axis=1)&(df.volume>=0)&(df.low<=df[['open','close']].min(axis=1))&(df.high>=df[['open','close']].max(axis=1))
    df=df.loc[ok].rename(columns=dict(zip(required,COLUMNS))).sort_values(['Symbol','DateTime']).reset_index(drop=True)
    if df.duplicated(['Symbol','DateTime']).any():raise ValueError('Duplicate symbol/timestamp')
    return df

def completed(df):
    if df.empty:return df
    local=df.DateTime.dt.tz_convert(PKT)
    if not ((local.dt.minute%5==0)&(local.dt.second==0)).all():raise ValueError('5-minute timestamps not aligned')
    return df[df.DateTime+pd.Timedelta(minutes=5)<=pd.Timestamp.now(tz='UTC')].copy()

def aggregate(df,minutes):
    if df.empty:return df
    data=df.copy();data['Local']=data.DateTime.dt.tz_convert(PKT);parts=[]
    for _,g in data.groupby(data.Local.dt.date):
        g=g.set_index('Local').sort_index();rule=f'{minutes}min'
        a=g.resample(rule,origin='start_day').agg({'Open':'first','High':'max','Low':'min','Close':'last','Volume':'sum'})
        counts=g.Close.resample(rule,origin='start_day').count()
        a=a[counts==minutes//5].dropna(subset=['Open','Close'])
        if len(a):
            a['DateTime']=a.index.tz_convert('UTC');parts.append(a.reset_index(drop=True)[['DateTime','Open','High','Low','Close','Volume']])
    return pd.concat(parts,ignore_index=True) if parts else pd.DataFrame(columns=['DateTime','Open','High','Low','Close','Volume'])

def technical(df,minimum=30):
    if df is None or len(df)<minimum:return None
    d=df.sort_values('DateTime').reset_index(drop=True);c=d.Close
    fast=c.ewm(span=9,adjust=False).mean();slow=c.ewm(span=21,adjust=False).mean()
    delta=c.diff();up=delta.clip(lower=0);down=(-delta).clip(lower=0)
    gain=up.iloc[1:15].mean();loss=down.iloc[1:15].mean()
    for i in range(15,len(c)):
        gain=(gain*13+up.iloc[i])/14;loss=(loss*13+down.iloc[i])/14
    rsi=50 if gain==0 and loss==0 else 100 if loss==0 else 100-100/(1+gain/loss)
    prev=c.shift(1);tr=pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1).iloc[1:]
    atr=tr.iloc[:14].mean()
    for v in tr.iloc[14:]:atr=(13*atr+v)/14
    macd=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean();hist=macd-macd.ewm(span=9,adjust=False).mean()
    trend='BULL' if fast.iloc[-1]>slow.iloc[-1] and rsi>=50 else 'BEAR' if fast.iloc[-1]<slow.iloc[-1] and rsi<50 else 'MIXED'
    return dict(trend=trend,rsi=float(rsi),atr=float(atr),ema9=float(fast.iloc[-1]),ema21=float(slow.iloc[-1]),macd=float(hist.iloc[-1]))

def pattern(df):
    if len(df)<2:return 'N/A'
    a,b=df.iloc[-2],df.iloc[-1];span=max(float(b.High-b.Low),1e-9);body=abs(b.Close-b.Open)
    lower=min(b.Open,b.Close)-b.Low;upper=b.High-max(b.Open,b.Close)
    if body/span<=.1:return 'Doji'
    if lower>=2*body and upper<=body:return 'Hammer-shaped'
    if upper>=2*body and lower<=body:return 'Inverted hammer-shaped'
    if b.Close>b.Open and a.Close<a.Open and b.Open<=a.Close and b.Close>=a.Open:return 'Bullish engulfing'
    if b.Close<b.Open and a.Close>a.Open and b.Open>=a.Close and b.Close<=a.Open:return 'Bearish engulfing'
    return 'None'

def analyze(symbol,d,day,source):
    if len(d)<50:return None
    d=d.sort_values('DateTime').reset_index(drop=True)
    m5=technical(d);m15=technical(aggregate(d,15),15);m60=technical(aggregate(d,60),16);md=technical(day)
    ready=all(x is not None for x in [m5,m15,m60,md])
    buy=ready and all(x['trend']=='BULL' for x in [m5,m15,m60,md]) and m5['rsi']<=70
    sell=ready and all(x['trend']=='BEAR' for x in [m5,m15,m60,md])
    signal='STRONG BUY' if buy else 'SELL / EXIT' if sell else 'WAIT'
    close=float(d.Close.iloc[-1]);risk=m5['atr']*1.5
    support=float(d.Low.tail(20).min());resistance=float(d.High.tail(20).max())
    if buy:entry=f'{max(0,close-m5["atr"]*.25):.2f}–{close+m5["atr"]*.25:.2f}';t1=close+risk;t2=close+2*risk;stop=max(0,close-risk)
    elif sell:entry=f'{max(0,close-m5["atr"]*.25):.2f}–{close+m5["atr"]*.25:.2f}';t1=max(0,close-risk);t2=max(0,close-2*risk);stop=close+risk
    else:entry='No new entry';t1=support;t2=resistance;stop=np.nan
    return {'Symbol':symbol,'Source':source,'Last 5m':d.DateTime.iloc[-1],'Close':round(close,2),'Signal':signal,'Daily':md['trend'] if md else 'N/A','1H':m60['trend'] if m60 else 'N/A','15m':m15['trend'] if m15 else 'N/A','5m':m5['trend'],'Pattern':pattern(d),'Entry / Exit':entry,'Level 1':round(t1,2),'Level 2':round(t2,2),'Stop / Invalidation':round(stop,2) if np.isfinite(stop) else None,'Support':round(support,2),'Resistance':round(resistance,2),'RSI14':round(m5['rsi'],1),'ATR14':round(m5['atr'],2)}

def chart(df,symbol,frame,record,show_levels,show_osc,hide_gaps):
    d=df.sort_values('DateTime').tail(350).reset_index(drop=True)
    x=d.DateTime.dt.tz_convert(PKT).dt.strftime('%d %b %H:%M') if hide_gaps else d.DateTime.dt.tz_convert(PKT)
    if hide_gaps:x=np.arange(len(d))
    fig=make_subplots(rows=3 if show_osc else 1,cols=1,shared_xaxes=True,vertical_spacing=.035,row_heights=[.65,.18,.17] if show_osc else [1],subplot_titles=['Price & trading levels','Volume','RSI 14'] if show_osc else ['Price & trading levels'])
    fig.add_trace(go.Candlestick(x=x,open=d.Open,high=d.High,low=d.Low,close=d.Close,name='Candles',increasing_line_color='#0fae84',decreasing_line_color='#e65b63'),row=1,col=1)
    for n,color in [(9,'#2689d7'),(21,'#e67a32')]:fig.add_trace(go.Scatter(x=x,y=d.Close.ewm(span=n,adjust=False).mean(),mode='lines',name=f'EMA {n}',line=dict(color=color,width=1.6)),row=1,col=1)
    if show_levels and record:
        levels={'Support':(record['Support'],'#7e95ac'),'Resistance':(record['Resistance'],'#7e95ac')}
        if record['Signal']!='WAIT':levels.update({'Target 1':(record['Level 1'],'#21aa83'),'Target 2':(record['Level 2'],'#148d71'),'Stop / invalidation':(record['Stop / Invalidation'],'#dc5c69')})
        for label,(price,color) in levels.items():
            if price is not None and np.isfinite(price):fig.add_hline(y=price,line_dash='dash',line_color=color,annotation_text=f'{label}: {price:.2f}',annotation_position='right',row=1,col=1)
    if show_osc:
        colors=np.where(d.Close>=d.Open,'#0fae84','#e65b63')
        fig.add_trace(go.Bar(x=x,y=d.Volume,marker_color=colors,name='Volume'),row=2,col=1)
        delta=d.Close.diff();gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False).mean();loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean();rsi=100-100/(1+gain/loss.replace(0,np.nan));rsi=rsi.fillna(50)
        fig.add_trace(go.Scatter(x=x,y=rsi,name='RSI 14',line=dict(color='#8c65d9')),row=3,col=1)
        for level in [30,70]:fig.add_hline(y=level,line_dash='dot',line_color='#a0a9b4',row=3,col=1)
        fig.update_yaxes(range=[0,100],row=3,col=1)
    if hide_gaps:
        ticks=np.unique(np.linspace(0,len(d)-1,min(10,len(d)),dtype=int))
        fig.update_xaxes(tickmode='array',tickvals=ticks,ticktext=d.DateTime.dt.tz_convert(PKT).dt.strftime('%d %b %H:%M').iloc[ticks].tolist(),row=3 if show_osc else 1,col=1)
    fig.update_layout(height=790 if show_osc else 570,margin=dict(l=30,r=130,t=60,b=30),xaxis_rangeslider_visible=False,legend=dict(orientation='h',y=1.08),title=f'{symbol} • {frame} • PKT')
    fig.update_xaxes(rangeslider_visible=False)
    return fig

with st.sidebar:
    st.header('Stock selection')
    try:available=universe();st.success(f'{len(available)} available symbols/instruments')
    except Exception as e:available=[];st.warning(f'Listing unavailable: {e}')
    picks=st.multiselect('Stocks',available,default=[s for s in ['MARI','FFC','PSO'] if s in available])
    st.caption('Automatic 5m: maximum five selected stocks per run.')

tabs=st.tabs(['📊 Scanner','📈 Advanced Chart','🧪 Backtesting','🧮 Options Simulator','📚 Learning'])
with tabs[0]:
    mode=st.radio('Data mode',['Automatic 5m (pyPSX)','Manual 5m CSV','Hybrid (auto + manual fallback)','Daily-only'],horizontal=True)
    upload=st.file_uploader('5m CSV: DateTime,Symbol,Open,High,Low,Close,Volume',type='csv') if mode in ['Manual 5m CSV','Hybrid (auto + manual fallback)'] else None
    if st.button('Analyze data',type='primary'):
        manual=pd.DataFrame(columns=COLUMNS);results=[];bars={};days={}
        if upload:
            try:manual=completed(normalize(pd.read_csv(upload)))
            except Exception as e:st.error(f'CSV: {e}')
        if mode=='Daily-only':
            rows=[]
            for sym in picks[:30]:
                try:
                    dd=normalize(daily(sym),sym);m=technical(dd)
                    if m:rows.append({'Symbol':sym,'Date':dd.DateTime.iloc[-1],'Daily trend':m['trend'],'RSI':round(m['rsi'],1)})
                except Exception as e:st.warning(f'{sym}: {e}')
            st.session_state['daily_rows']=pd.DataFrame(rows);st.session_state.pop('rows',None)
        else:
            auth=False
            if mode!='Manual 5m CSV':
                try:
                    a=st.secrets.get('PYPSX_API_KEY_ID','');b=st.secrets.get('PYPSX_API_SECRET_KEY','')
                    if not a or not b:raise ValueError('pyPSX Secrets missing')
                    os.environ['PYPSX_API_KEY_ID']=str(a);os.environ['PYPSX_API_SECRET_KEY']=str(b);auth=True
                except Exception as e:st.warning(f'pyPSX: {e}')
            candidates=sorted(set(picks[:5])|set(manual.Symbol.unique())) if mode=='Hybrid (auto + manual fallback)' else sorted(manual.Symbol.unique()) if mode=='Manual 5m CSV' else picks[:5]
            for sym in candidates:
                five=pd.DataFrame(columns=COLUMNS);source='AUTO 5M'
                if auth and sym in picks[:5]:
                    try:five=completed(normalize(intraday(sym),sym))
                    except Exception as e:st.warning(f'{sym}: automatic data unavailable ({e})')
                if len(five)<50 and mode!='Automatic 5m (pyPSX)':
                    fallback=manual[manual.Symbol==sym].copy()
                    if len(fallback)>=50:five=fallback;source='MANUAL 5M'
                if len(five)<50:st.warning(f'{sym}: fewer than 50 completed 5m candles');continue
                dd=None
                try:dd=normalize(daily(sym),sym)
                except Exception as e:st.warning(f'{sym}: daily trend unavailable ({e})')
                record=analyze(sym,five,dd,source)
                if record:results.append(record);bars[sym]=five;days[sym]=dd
            st.session_state['rows']=pd.DataFrame(results);st.session_state['bars']=bars;st.session_state['days']=days;st.session_state.pop('daily_rows',None)
    if 'rows' in st.session_state:
        rows=st.session_state['rows']
        if len(rows):st.dataframe(rows,use_container_width=True,hide_index=True);st.download_button('Export signals CSV',rows.to_csv(index=False).encode(),'PSX_signals.csv','text/csv')
        else:st.info('No valid 5m analysis available.')
    if 'daily_rows' in st.session_state:st.dataframe(st.session_state['daily_rows'],use_container_width=True,hide_index=True)
with tabs[1]:
    bars=st.session_state.get('bars',{})
    if not bars:st.info('Scanner tab mein pehle data Analyze karo.')
    else:
        sym=st.selectbox('Chart stock',sorted(bars),key='chart_sym')
        frame=st.radio('Timeframe',['5m','15m','1H','Daily'],horizontal=True)
        show_levels=st.checkbox('Support, resistance, targets and stop lines',value=True)
        show_osc=st.checkbox('Volume and RSI panels',value=True)
        hide_gaps=st.checkbox('Remove overnight/weekend chart gaps',value=True)
        if frame=='5m':data=bars[sym]
        elif frame=='15m':data=aggregate(bars[sym],15)
        elif frame=='1H':data=aggregate(bars[sym],60)
        else:data=st.session_state.get('days',{}).get(sym)
        if data is None or len(data)<2:st.warning('Not enough verified candles for this timeframe.')
        else:
            rows=st.session_state['rows'];match=rows[rows.Symbol==sym];record=match.iloc[0].to_dict() if len(match) else None
            # Price levels are derived from 5m signal; display them only on the 5m chart.
            if frame!='5m' and show_levels:st.caption('5m trading levels are shown only on the 5m chart to avoid confusing timeframes.')
            st.plotly_chart(chart(data,sym,frame,record,show_levels and frame=='5m',show_osc,hide_gaps),use_container_width=True)
            st.caption('Chart timestamps shown in Pakistan time. Gap removal compresses non-trading intervals; it does not alter candles or indicator values. No unverified BUY/SELL markers are invented.')
with tabs[2]:
    st.subheader('EMA 9/21 crossover backtest')
    bars=st.session_state.get('bars',{})
    if not bars:st.info('Scanner tab mein pehle data Analyze karo.')
    else:
        sym=st.selectbox('Backtest stock',sorted(bars),key='bt_sym');cost=st.number_input('Round-trip costs + slippage (%)',0.0,5.0,0.25,0.05)
        d=bars[sym].sort_values('DateTime').reset_index(drop=True);c=d.Close
        fast=c.ewm(span=9,adjust=False).mean();slow=c.ewm(span=21,adjust=False).mean()
        buy=(fast>slow)&(fast.shift(1)<=slow.shift(1));sell=(fast<slow)&(fast.shift(1)>=slow.shift(1))
        active=None;trades=[]
        for i in range(22,len(d)-1):
            if active is None and buy.iloc[i]:active=(i+1,float(d.Open.iloc[i+1]))
            elif active is not None and sell.iloc[i]:
                j,price=active;end=float(d.Open.iloc[i+1]);trades.append({'Entry':d.DateTime.iloc[j],'Exit':d.DateTime.iloc[i+1],'Net %':(end/price-1)*100-cost});active=None
        if active is not None:
            j,price=active;trades.append({'Entry':d.DateTime.iloc[j],'Exit':d.DateTime.iloc[-1],'Net %':(float(d.Close.iloc[-1])/price-1)*100-cost})
        if trades:
            t=pd.DataFrame(trades);returns=t['Net %']/100;equity=(1+returns).cumprod();peak=pd.concat([pd.Series([1.0]),equity],ignore_index=True).cummax().iloc[1:].reset_index(drop=True)
            a,b,c1,d1=st.columns(4);a.metric('Trades',len(t));b.metric('Win rate',f'{(returns>0).mean()*100:.1f}%');c1.metric('Compounded return',f'{(equity.iloc[-1]-1)*100:.2f}%');d1.metric('Max drawdown',f'{(equity.reset_index(drop=True)/peak-1).min()*100:.2f}%')
            st.line_chart(pd.DataFrame({'Equity':pd.concat([pd.Series([1.0]),equity],ignore_index=True)}));st.dataframe(t,use_container_width=True,hide_index=True)
        else:st.info('No trades in sample.')
        st.warning('Illustrative EMA crossover only, not full multi-timeframe backtest. Costs are assumed. Execution constraints, taxes and liquidity not modeled.')
with tabs[3]:
    st.subheader('Educational options payoff simulator')
    kind=st.selectbox('Strategy',['Long Call','Long Put','Bull Call Spread','Bear Put Spread','Iron Condor'])
    spot=st.number_input('Underlying reference price',min_value=.01,value=100.0)
    strike=st.number_input('Primary strike',min_value=.01,value=100.0)
    premium=st.number_input('Primary premium',min_value=0.0,value=5.0)
    width=st.number_input('Strike spacing',min_value=.01,value=10.0)
    second=st.number_input('Second premium / net credit',min_value=0.0,value=2.0)
    x=np.linspace(max(.01,spot*.5),spot*1.5,201)
    if kind=='Long Call':y=np.maximum(x-strike,0)-premium
    elif kind=='Long Put':y=np.maximum(strike-x,0)-premium
    elif kind=='Bull Call Spread':y=np.maximum(x-strike,0)-np.maximum(x-strike-width,0)-(premium-second)
    elif kind=='Bear Put Spread':y=np.maximum(strike-x,0)-np.maximum(strike-width-x,0)-(premium-second)
    else:y=second-np.maximum(strike-x,0)-np.maximum(x-strike-width,0)+np.maximum(strike-width-x,0)+np.maximum(x-strike-2*width,0)
    fig=go.Figure(go.Scatter(x=x,y=y));fig.add_hline(y=0,line_dash='dash');fig.update_layout(xaxis_title='Price at expiry',yaxis_title='P/L per unit');st.plotly_chart(fig,use_container_width=True)
    st.caption('Generic payoff model, not verified PSX option chain or live contracts.')
with tabs[4]:
    st.markdown('**Doji:** very small candle body. **Hammer-shaped:** long lower wick. **Inverted hammer-shaped:** long upper wick. **Engulfing:** two-candle reversal candidate. These patterns require context and are not standalone buy/sell instructions.')
st.caption('No automatic trading. Automatic 5m access is provider-dependent; manual CSV remains available. Validate data and timestamps before acting.')
