"""PSX V6 launcher. Keep the user's working V4 dashboard as core_v4.py."""
from pathlib import Path
import pandas as pd
import streamlit as st

core = Path(__file__).with_name('core_v4.py')
if not core.exists():
    st.error('Missing core_v4.py. Keep your original V4 app in the repository as core_v4.py.')
    st.stop()

source = core.read_text(encoding='utf-8')
# Avoid a crash when Daily-only mode clears intraday session state.
source = source.replace("rows=st.session_state['rows']", "rows=st.session_state.get('rows', pd.DataFrame(columns=['Symbol']))")
source = source.replace("match=rows[rows.Symbol==sym]", "match=rows[rows['Symbol']==sym] if 'Symbol' in rows.columns else pd.DataFrame()")
# Increase the V4 per-click scan cap, but keep a bounded limit to protect free API quotas.
# All instances of the original 5-stock slice are updated, including membership checks.
source = source.replace('picks[:5]', 'picks[:20]')
# Make the current limitation clear; it is not unlimited all-market scanning.
source = source.replace('maximum five selected stocks per run', 'up to 20 selected stocks per run (provider limits apply)')
source = source.replace('Automatic 5m: maximum five selected stocks per run.', 'Automatic 5m: up to 20 selected stocks per run, subject to API limits.')
# Run the original V4 application in the same Streamlit script execution context.
exec(compile(source, str(core), 'exec'), {'__name__': '__main__', '__file__': str(core)})
from portfolio import render_portfolio
render_portfolio()
