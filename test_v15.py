import pandas as pd
from v15_trade_research import evaluate
x=pd.DataFrame({'Open':[100.]*60,'High':[101.]*60,'Low':[99.]*60,'Close':[100.]*60,'Volume':[1000.]*60})
d,r=evaluate(x)
assert r['entry'] is None and r['status'].startswith('WATCH')
print('V15 smoke test passed')
