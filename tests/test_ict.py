"""ICT 工具箱单元测试：合成 K 线验证 FVG/OB/BOS/MSS/sweep/EQH 识别与无未来函数。

运行: python3 -m unittest discover -s tests -p 'test_*.py'
"""
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from quant import ict
from quant.strategies import STRATEGIES


def make_df(candles):
    """candles: [(open, high, low, close), ...] -> 与 data.py 同列名的 df。"""
    idx = pd.bdate_range("2026-01-01", periods=len(candles))
    return pd.DataFrame(
        [{"open": o, "close": c, "high": h, "low": l, "volume": 1000.0}
         for o, h, l, c in candles], index=idx)


def flat(n, price=10.0):
    return [(price, price + 0.1, price - 0.1, price)] * n


class TestFVG(unittest.TestCase):
    def test_bullish_fvg_and_mitigation(self):
        df = make_df([
            (10.0, 10.2, 9.9, 10.1),    # 0
            (10.1, 10.9, 10.1, 10.8),   # 1 位移阳线
            (10.8, 11.0, 10.5, 10.9),   # 2 low 10.5 > 第0根 high 10.2 -> 看涨FVG [10.2,10.5]
            (10.9, 11.1, 10.6, 11.0),   # 3 未回踩
            (11.0, 11.0, 10.4, 10.7),   # 4 回踩进区间 (touched)
            (10.7, 10.8, 10.1, 10.3),   # 5 low<=10.2 完全回补 (mitigated)
        ])
        fvg = ict.find_fvg(df)
        self.assertEqual(len(fvg), 1)
        z = fvg[0]
        self.assertEqual(z["direction"], "bullish")
        self.assertEqual(z["formed_idx"], 2)
        self.assertAlmostEqual(z["bottom"], 10.2)
        self.assertAlmostEqual(z["top"], 10.5)
        self.assertEqual(z["touched_idx"], 4)
        self.assertEqual(z["mitigated_idx"], 5)

    def test_bearish_fvg_unmitigated(self):
        df = make_df([
            (10.0, 10.1, 9.8, 9.9),
            (9.9, 9.9, 9.1, 9.2),
            (9.2, 9.5, 9.0, 9.1),       # high 9.5 < 第0根 low 9.8 -> 看跌FVG [9.5,9.8]
            (9.1, 9.3, 8.9, 9.0),
        ])
        fvg = ict.find_fvg(df)
        self.assertEqual(len(fvg), 1)
        self.assertEqual(fvg[0]["direction"], "bearish")
        self.assertIsNone(fvg[0]["mitigated_idx"])

    def test_min_gap_filter(self):
        df = make_df([(10.0, 10.2, 9.9, 10.1), (10.1, 10.4, 10.1, 10.3),
                      (10.3, 10.5, 10.25, 10.4)])
        self.assertEqual(len(ict.find_fvg(df)), 1)          # 缺口 0.05
        self.assertEqual(len(ict.find_fvg(df, min_gap_pct=1.0)), 0)


class TestStructure(unittest.TestCase):
    def _trend_df(self):
        # 摆动窗口 left=right=2：先做出摆动高 11 后突破 (BOS)，
        # 再做出摆动低 10.4 后跌破 (MSS 向下)
        return make_df([
            (10.0, 10.3, 9.9, 10.2),    # 0
            (10.2, 10.6, 10.1, 10.5),   # 1
            (10.5, 11.0, 10.45, 10.8),  # 2 摆动高 11.0 (confirm=4)
            (10.8, 10.9, 10.5, 10.6),   # 3
            (10.6, 10.8, 10.4, 10.7),   # 4 摆动低 10.4? low 10.4 为局部低 (confirm=6)
            (10.7, 11.2, 10.6, 11.15),  # 5 close>11 突破摆动高
            (11.15, 11.3, 11.0, 11.2),  # 6
            (11.2, 11.25, 10.9, 11.0),  # 7
            (11.0, 11.05, 10.3, 10.35), # 8 close<10.4 跌破摆动低
            (10.35, 10.5, 10.2, 10.4),  # 9
        ])

    def test_bos_then_mss(self):
        df = self._trend_df()
        events = ict.structure_events(df, left=2, right=2)
        kinds = [(e["idx"], e["kind"], e["direction"]) for e in events]
        self.assertIn((5, "BOS", "bullish"), kinds)
        self.assertIn((8, "MSS", "bearish"), kinds)

    def test_no_lookahead_swing_confirmation(self):
        df = self._trend_df()
        swings = ict.swing_points(df, left=2, right=2)
        for s in swings:
            self.assertEqual(s["confirm_idx"], s["idx"] + 2)
        # 截断到摆动高确认之前：不应出现任何结构事件
        early = ict.structure_events(df.iloc[:4], left=2, right=2)
        self.assertEqual(early, [])
        # 全部事件 idx 必须 >= 对应摆动点 confirm_idx
        confirm = {s["idx"]: s["confirm_idx"] for s in swings}
        for e in ict.structure_events(df, left=2, right=2):
            self.assertGreaterEqual(e["idx"], confirm[e["swing_idx"]])

    def test_prefix_invariance(self):
        """无未来函数：用全量算出的早期事件，截断数据重算结果一致。"""
        df = self._trend_df()
        full = ict.structure_events(df, left=2, right=2)
        for k in range(5, len(df) + 1):
            part = ict.structure_events(df.iloc[:k], left=2, right=2)
            expect = [e for e in full if e["idx"] < k]
            self.assertEqual([(e["idx"], e["kind"]) for e in part],
                             [(e["idx"], e["kind"]) for e in expect])


class TestLiquidity(unittest.TestCase):
    def test_ssl_sweep(self):
        df = make_df([
            (10.0, 10.2, 9.8, 10.0),    # 0
            (10.0, 10.1, 9.6, 9.8),     # 1
            (9.8, 10.0, 9.5, 9.9),      # 2 摆动低 9.5 (confirm=4)
            (9.9, 10.2, 9.7, 10.1),     # 3
            (10.1, 10.3, 9.9, 10.2),    # 4
            (10.2, 10.25, 9.4, 10.0),   # 5 刺破 9.5 收回 10.0 -> sweep SSL
            (10.0, 10.4, 9.9, 10.3),    # 6
        ])
        sw = ict.sweeps(df, left=2, right=2)
        self.assertEqual(len(sw), 1)
        self.assertEqual(sw[0]["kind"], "SSL")
        self.assertEqual(sw[0]["idx"], 5)
        self.assertAlmostEqual(sw[0]["level"], 9.5)
        self.assertAlmostEqual(sw[0]["extreme"], 9.4)

    def test_eqh_pair(self):
        # 两个等高摆动高 11.00 / 11.01（容差 0.2% 内）-> EQH
        candles = [
            (10.0, 10.3, 9.9, 10.2), (10.2, 10.6, 10.1, 10.5),
            (10.5, 11.0, 10.4, 10.8),                     # 2 摆动高 11.00
            (10.8, 10.9, 10.3, 10.5), (10.5, 10.7, 10.2, 10.4),
            (10.4, 10.6, 10.1, 10.3), (10.3, 10.8, 10.2, 10.6),
            (10.6, 11.01, 10.5, 10.9),                    # 7 摆动高 11.01
            (10.9, 10.95, 10.5, 10.7), (10.7, 10.8, 10.4, 10.6),
        ]
        pools = ict.liquidity_pools(make_df(candles), left=2, right=2,
                                    eq_tol_pct=0.2)
        eqh = [p for p in pools if p["kind"] == "EQH"]
        self.assertEqual(len(eqh), 1)
        self.assertEqual(eqh[0]["idxs"], [2, 7])
        self.assertEqual(eqh[0]["confirm_idx"], 9)


class TestOrderBlock(unittest.TestCase):
    def test_bullish_ob_on_displacement_break(self):
        # 前段小振幅压低 ATR，摆动高 10.6，阴线后大阳线位移突破
        candles = flat(16, 10.0)
        candles += [
            (10.0, 10.6, 9.95, 10.5),   # 16 摆动高 10.6 (left=right=2, confirm=18)
            (10.5, 10.55, 10.2, 10.3),  # 17
            (10.3, 10.4, 10.1, 10.2),   # 18 阴线 = 候选订单块
            (10.2, 11.2, 10.15, 11.1),  # 19 大实体阳线 close>10.6 位移突破
            (11.1, 11.3, 10.9, 11.2),   # 20
            (11.2, 11.25, 10.35, 10.8), # 21 回踩订单块区间 [10.1,10.4]
            (10.8, 11.0, 10.7, 10.9),   # 22
        ]
        obs = ict.order_blocks(make_df(candles), left=2, right=2,
                               displacement_atr=1.0)
        bull = [o for o in obs if o["direction"] == "bullish"]
        self.assertEqual(len(bull), 1)
        self.assertEqual(bull[0]["idx"], 18)
        self.assertEqual(bull[0]["formed_idx"], 19)
        self.assertAlmostEqual(bull[0]["bottom"], 10.1)
        self.assertAlmostEqual(bull[0]["top"], 10.4)
        self.assertEqual(bull[0]["touched_idx"], 21)
        self.assertIsNone(bull[0]["invalidated_idx"])


class TestPremiumDiscount(unittest.TestCase):
    def test_equilibrium_uses_confirmed_swings_only(self):
        df = TestStructure()._trend_df()
        pd_ = ict.premium_discount(df, left=2, right=2)
        eq = pd_["equilibrium"]
        # 摆动高 confirm=4、摆动低 confirm=6，均衡线 6 之前应为 NaN
        self.assertTrue(eq.iloc[:6].isna().all())
        self.assertAlmostEqual(eq.iloc[6], (11.0 + 10.4) / 2)


class TestStrategySmoke(unittest.TestCase):
    def test_strategy_runs_and_signals_aligned(self):
        df = make_df(flat(60))
        func, spec = STRATEGIES["ICT扫单反转"]
        p = {k: v[0] for k, v in spec.items()}
        buy, sell, overlays, _ = func(df, p)
        self.assertEqual(len(buy), len(df))
        self.assertEqual(int(buy.sum()), 0)   # 横盘无扫单无 MSS，不应乱发信号
        self.assertIn("ICT均衡线", overlays)


if __name__ == "__main__":
    unittest.main()
