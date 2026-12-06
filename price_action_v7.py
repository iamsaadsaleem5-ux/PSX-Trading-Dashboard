"""PSX V7 price action extension; reads genuine analyzed 5m candles only."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st


def pivots(df, window=3):
    d=df.sort_values('DateTime').reset_index(drop=True)
    highs=[];lows=[]
    for i in range(window,len(d)-window):
        h=float(d.High.iloc[i]);l=float(d.Low.iloc[i])
        if h>max(d.High.iloc[i-window:i]) and h>=max(d.High.iloc[i+1:i+window+1]):highs.append((i,h))
        if l<min(d.Low.iloc[i-window:i]) and l<=min(d.Low.iloc[i+1:i+window+1]):lows.append((i,l))
    return highs,lows


def evaluate(df,window=3,zone_atr=.5,volume_factor=1.5):
    d=df.sort_values('DateTime').reset_index(drop=True)
    if len(d)<50:raise ValueError('At least 50 completed 5m bars required')
    highs,lows=pivots(d,window)
    hh=hl=lh=ll=False
    if len(highs)>=2:hh=highs[-1][1]>highs[-2][1];lh=highs[-1][1]<highs[-2][1]
    if len(lows)>=2:hl=lows[-1][1]>lows[-2][1];ll=lows[-1][1]<lows[-2][1]
    structure='BULLISH HH/HL' if hh and hl else 'BEARISH LH/LL' if lh and ll else 'SIDEWAYS / MIXED'
    close=float(d.Close.iloc[-1]);prev=d.iloc[-21:-1]
    resistance=float(prev.High.max());support=float(prev.Low.min())
    prior=float(d.Close.iloc[-2]);vavg=float(prev.Volume.mean())
    ratio=float(d.Volume.iloc[-1]/vavg) if vavg>0 else np.nan
    up=close>resistance and prior<=resistance
    down=close<support and prior>=support
    volok=np.isfinite(ratio) and ratio>=volume_factor
    signal='BULLISH BREAKOUT' if up and volok else 'BEARISH BREAKDOWN' if down and volok else 'WATCH / WAIT'
    previous=d.Close.shift(1)
    tr=pd.concat([d.High-d.Low,(d.High-previous).abs(),(d.Low-previous).abs()],axis=1).max(axis=1).iloc[1:]
    atr=float(tr.iloc[:14].mean())
    for value in tr.iloc[14:]:atr=(13*atr+float(value))/14
    radius=zone_atr*atr
    # Lines use last two *confirmed* pivots, no look-ahead to latest bars.
    return dict(structure=structure,signal=signal,highs=highs,lows=lows,close=close,
                support=support,resistance=resistance,atr=atr,ratio=ratio,
                demand=(max(0,support-radius),support+radius),
                supply=(max(0,resistance-radius),resistance+radius),
                breakout=up,breakdown=down,volume_confirmed=volok)


def chart(d,result,symbol):
    d=d.sort_values('DateTime').reset_index(drop=True).tail(300).reset_index(drop=True)
    x=np.arange(len(d));fig=go.Figure()
    fig.add_trace(go.Candlestick(x=x,open=d.Open,high=d.High,low=d.Low,close=d.Close,name='5m candles'))
    for name,zone,color in [('Demand',result['demand'],'rgba(30,170,120,.13)'),('Supply',result['supply'],'rgba(225,80,95,.13)')]:
        fig.add_hrect(y0=zone[0],y1=zone[1],fillcolor=color,line_width=0,annotation_text=name,annotation_position='right')
    for name,kind,color in [('Swing highs','highs','#d97767'),('Swing lows','lows','#28a989')]:
        points=result[kind]
        if len(points)>=2:
            # Recalculate pivot index positions for the trimmed chart.
            full_len=len(d)
            indices=[i for i,v in points if i>=max(0,points[-1][0]-full_len)]
            # Use the last two swing values and their relative distances; projection is illustrative.
            pair=points[-2:];distance=pair[-1][0]-pair[0][0]
            if distance>0:
                last_x=len(d)-1-(result['bar_count']-1-pair[-1][0])
                start_x=last_x-distance
                fig.add_trace(go.Scatter(x=[start_x,last_x],y=[pair[0][1],pair[-1][1]],mode='lines+markers',name=name,line=dict(color=color,dash='dot',width=2)))
    ticks=np.unique(np.linspace(0,len(d)-1,min(9,len(d)),dtype=int))
    fig.update_xaxes(tickmode='array',tickvals=ticks,ticktext=d.DateTime.dt.tz_convert('Asia/Karachi').dt.strftime('%d %b %H:%M').iloc[ticks].tolist(),rangeslider_visible=False)
    fig.update_layout(title=f'{symbol} | Market structure and zones',height=530,margin=dict(l=30,r=90,t=65,b=40),legend=dict(orientation='h',y=1.12))
    return fig


def render_price_action():
    st.divider();st.header('📐 V7 | Market Structure & Price Action')
    st.caption('Confirmed swing pivots, support/demand zones, supply zones and completed-candle breakout checks. Not a trained AI model.')
    bars=st.session_state.get('bars',{})
    if not bars:
        st.info('Scanner mein pehle stocks Analyze karo. V7 genuine 5-minute candles se calculation karega.')
        return
    a,b,c=st.columns(3)
    window=a.slider('Swing confirmation candles each side',2,8,3)
    zone=b.slider('Zone half-width (ATR multiple)',0.1,2.0,0.5,0.1)
    factor=c.slider('Breakout volume threshold (× average)',1.0,4.0,1.5,0.25)
    reports=[]
    for sym,d in sorted(bars.items()):
        try:
            info=evaluate(d,window,zone,factor);info['bar_count']=len(d)
            reports.append({'Symbol':sym,'Structure':info['structure'],'Setup':info['signal'],'Last Close':round(info['close'],2),
                            'Support':round(info['support'],2),'Resistance':round(info['resistance'],2),
                            'Demand Zone':f"{info['demand'][0]:.2f} - {info['demand'][1]:.2f}",
                            'Supply Zone':f"{info['supply'][0]:.2f} - {info['supply'][1]:.2f}",
                            'Volume / 20-bar Avg':round(info['ratio'],2) if np.isfinite(info['ratio']) else None})
        except Exception as error:st.warning(f'{sym}: {error}')
    if not reports:return
    report=pd.DataFrame(reports)
    st.dataframe(report,use_container_width=True,hide_index=True)
    st.download_button('Download V7 price-action report',report.to_csv(index=False).encode(),'PSX_V7_price_action.csv','text/csv')
    sym=st.selectbox('Show chart for',report.Symbol.tolist(),key='v7_chart_stock')
    d=bars[sym].sort_values('DateTime').reset_index(drop=True)
    info=evaluate(d,window,zone,factor);info['bar_count']=len(d)
    st.plotly_chart(chart(d,info,sym),use_container_width=True)
    st.info('Breakout/breakdown requires the latest completed candle to cross the previous 20-bar extreme AND meet the volume threshold. This is a setup alert, not an order or profit prediction.')
    st.caption('Swing points are confirmed only after future candles close. The most recent unconfirmed pivots are excluded. Zone widths are heuristic; backtesting with no look-ahead is still required before trading.')
