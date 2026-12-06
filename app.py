"""Existing V6 + V7 dashboard launcher with Quick Trade Levels."""
from pathlib import Path
import pandas as pd
import streamlit as st

core=Path(__file__).resolve().with_name('core_v4.py')
if not core.is_file():
    st.error('core_v4.py missing. Keep the existing V4 dashboard under that name.')
    st.stop()
source=core.read_text(encoding='utf-8')
source=source.replace("rows=st.session_state['rows']", "rows=st.session_state.get('rows', pd.DataFrame(columns=['Symbol']))")
source=source.replace("match=rows[rows.Symbol==sym]", "match=rows[rows['Symbol']==sym] if 'Symbol' in rows.columns else pd.DataFrame()")
source=source.replace('picks[:5]','picks[:20]')
source=source.replace('Automatic 5m: maximum five selected stocks per run.', 'Automatic 5m: up to 20 stocks per run, provider limits apply.')
exec(compile(source,str(core),'exec'),{'__name__':'__main__','__file__':str(core)})

from portfolio import render_portfolio
render_portfolio()
from price_action_v7 import render_price_action
render_price_action()
from quick_levels import render_quick_levels
render_quick_levels()
