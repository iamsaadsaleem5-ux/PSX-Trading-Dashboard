import unittest
import pandas as pd
from indicators import position_size,atr,equity_metrics

class TestIndicators(unittest.TestCase):
    def test_position_size(self):
        self.assertEqual(position_size(100000,1,720,700),50)
        self.assertEqual(position_size(100000,1,700,700),0)
    def test_metrics(self):
        m=equity_metrics([.1,-.1]);self.assertEqual(m['trades'],2)
        self.assertAlmostEqual(m['return_pct'],-1.0)
    def test_atr(self):
        d=pd.DataFrame({'DateTime':pd.date_range('2026-01-01',periods=20),'High':[11.0]*20,'Low':[9.0]*20,'Close':[10.0]*20})
        self.assertAlmostEqual(atr(d),2.0)

if __name__=='__main__':unittest.main()
