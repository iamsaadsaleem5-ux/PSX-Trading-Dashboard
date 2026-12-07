import unittest
import pandas as pd
from swing_v12 import rsi_wilder,atr_wilder,evaluate
class TestSwing(unittest.TestCase):
    def test_rsi_all_up(self):self.assertEqual(rsi_wilder(range(1,31)),100)
    def test_rsi_flat(self):self.assertEqual(rsi_wilder([100]*30),50)
    def test_atr(self):
        d=pd.DataFrame({'DateTime':pd.date_range('2026-01-01',periods=80),'High':[11.]*80,'Low':[9.]*80,'Close':[10.]*80,'Open':[10.]*80,'Volume':[100000.]*80})
        self.assertAlmostEqual(atr_wilder(d),2)
        result=evaluate(d,market=None)
        self.assertNotEqual(result['Status'],'BUY CANDIDATE')
        self.assertIn('Market regime unverified',result['Veto reasons'])
if __name__=='__main__':unittest.main()
