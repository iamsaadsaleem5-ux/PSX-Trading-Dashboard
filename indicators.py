import numpy as np
import pandas as pd

def atr(df, n=14):
    if len(df)<n+1:return np.nan
    d=df.sort_values('DateTime').reset_index(drop=True)
    prev=d.Close.shift(1)
    tr=pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1).iloc[1:]
    value=float(tr.iloc[:n].mean())
    for x in tr.iloc[n:]:value=(value*(n-1)+float(x))/n
    return value

def position_size(capital,risk_pct,entry,stop,cost_pct=0):
    if capital<=0 or risk_pct<=0 or entry<=0 or stop<0 or stop>=entry:return 0
    risk_budget=capital*risk_pct/100
    risk_per_share=entry-stop+entry*cost_pct/100
    return max(0,int(min(risk_budget/risk_per_share,capital/(entry*(1+cost_pct/100)))))

def equity_metrics(returns):
    r=np.asarray(returns,dtype=float)
    if len(r)==0:return None
    equity=np.cumprod(1+r)
    peak=np.maximum.accumulate(np.r_[1,equity])[1:]
    return {'trades':len(r),'win_rate':float(np.mean(r>0)*100),'return_pct':float((equity[-1]-1)*100),
            'max_drawdown_pct':float(np.min(equity/peak-1)*100)}
