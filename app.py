"""PSX Pro V5 safe launcher for existing V4 dashboard.

Keep the existing full dashboard in core_v4.py. This launcher fixes missing
session-state keys before V4 executes, and attaches the portfolio section.
"""
from pathlib import Path
import pandas as pd
import streamlit as st

# The V4 chart reads 'rows' even after Daily-only clears that state key.
# An empty DataFrame with the expected columns prevents KeyError and
# attribute-access errors without inventing any prices or signals.
if 'rows' not in st.session_state:
    st.session_state['rows'] = pd.DataFrame(columns=[
        'Symbol', 'Source', 'Last 5m', 'Close', 'Signal', 'Support',
        'Resistance', 'Level 1', 'Level 2', 'Stop / Invalidation'
    ])
if 'bars' not in st.session_state:
    st.session_state['bars'] = {}
if 'days' not in st.session_state:
    st.session_state['days'] = {}

core = Path(__file__).with_name('core_v4.py')
if not core.is_file():
    st.error('core_v4.py missing. Rename your previous full app.py to core_v4.py and keep it beside this app.py.')
    st.stop()

# V4's own st.set_page_config runs inside the original app, as before.
source = core.read_text(encoding='utf-8')
# Patch the exact V4 failure, including after Daily-only clears session state.
source = source.replace("rows=st.session_state['rows']", "rows=st.session_state.get('rows', pd.DataFrame(columns=['Symbol']))")
source = source.replace("match=rows[rows.Symbol==sym]", "match=rows[rows['Symbol']==sym] if 'Symbol' in rows.columns else pd.DataFrame()")
exec(compile(source, str(core), 'exec'), {'__name__': '__main__', '__file__': str(core)})

# Attach holdings management unless the original V4 already includes it.
from portfolio import render_portfolio
render_portfolio()
