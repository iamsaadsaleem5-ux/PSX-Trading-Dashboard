"""PSX launcher: original V4 + existing V6-V12 + V15 setup research."""
from pathlib import Path
import pandas as pd
import streamlit as st
core=Path(__file__).resolve().with_name('core_v4.py')
if not core.is_file():
    st.error('core_v4.py missing');st.stop()
source=core.read_text(encoding='utf-8')
source=source.replace("rows=st.session_state['rows']","rows=st.session_state.get('rows', pd.DataFrame(columns=['Symbol']))")
source=source.replace("match=rows[rows.Symbol==sym]","match=rows[rows['Symbol']==sym] if 'Symbol' in rows.columns else pd.DataFrame()")
source=source.replace('picks[:5]','picks[:20]')
exec(compile(source,str(core),'exec'),{'__name__':'__main__','__file__':str(core)})
from portfolio import render_portfolio
render_portfolio()
from price_action_v7 import render_price_action
render_price_action()
from quick_levels import render_quick_levels
render_quick_levels()
from v10_intelligence import render_v10
render_v10()
from v11_suite import render_v11
render_v11()
from swing_v12 import render_v12
render_v12()
from v15_trade_research import render_v15
render_v15()
