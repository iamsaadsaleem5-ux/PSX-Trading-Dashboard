# PSX Pro V5: Safe KeyError Fix + Portfolio

This is a small **launcher** that preserves your existing V4 app, rather than replacing its entire feature set. It fixes the `KeyError: 'rows'` that happens when Daily-only mode clears the `rows` key and Advanced Chart still reads it.

## Replace safely

1. In GitHub, **rename your existing `app.py` to `core_v4.py`** using the pencil editor filename field. Commit that rename. Do not delete its content.
2. Upload the new `app.py` and `portfolio.py` from this ZIP to the **same repository root**. Commit changes.
3. Keep your existing `requirements.txt` unchanged.
4. Streamlit Cloud will launch the new `app.py`, which runs your original V4 code and adds My Portfolio underneath.
5. In Streamlit, choose **Daily-only**, click **Analyze data**, then check Advanced Chart and the new portfolio section.

## Security

Do not paste pyPSX keys into GitHub. Keep them in Streamlit Secrets. If previously exposed, revoke and regenerate them.

## Notes

- The launcher fixes the observed missing session-state key and avoids a crash when the Symbol column is accessed. It does not resolve provider authentication errors.
- The portfolio module uses the last analyzed 5-minute prices. In Daily-only mode, portfolio market prices are intentionally unavailable unless valid 5-minute results exist.
- The portfolio editor has a Download holdings CSV button. Holdings are not permanently saved server-side.
- Existing chart, scanner, backtest, options simulator and learning code remains in `core_v4.py`.
