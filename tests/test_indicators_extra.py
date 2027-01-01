import numpy as np
import pandas as pd

from quant import indicators as ind
from quant.strategies import STRATEGIES


def make_df(n=300, seed=1):
    rng = np.random.default_rng(seed)
    close = 100 + np.cumsum(rng.standard_normal(n))
    return pd.DataFrame(
        {"open": close, "high": close + 1, "low": close - 1,
         "close": close,
         "volume": rng.integers(100, 200, n).astype(float)},
        index=pd.bdate_range("2025-01-01", periods=n))


def test_vegas_tunnel_shapes():
    df = make_df()
    out = ind.vegas_tunnel(df["close"])
    assert len(out) == 5
    assert all(len(s) == len(df) for s in out)


def test_psar_bullish_in_uptrend():
    n = 60
    close = np.linspace(100, 160, n)
    df = pd.DataFrame({"open": close, "high": close + 0.5,
                       "low": close - 0.5, "close": close,
                       "volume": np.ones(n) * 100},
                      index=pd.bdate_range("2025-01-01", periods=n))
    sar, bull = ind.psar(df)
    assert bool(bull.iloc[-1])
    assert sar.iloc[-1] < close[-1]


def test_bbkd_keys():
    df = make_df()
    out = ind.bbkd(df)
    assert set(out) == {"bb_up", "bb_mid", "bb_lo", "k", "d", "j", "bbkd_bull"}
    assert out["bbkd_bull"].dtype == bool


def test_six_score_strategy_runs():
    df = make_df()
    func, spec = STRATEGIES["六指标打分(MACD/BBKD/VEGAS/量/SAR/ICT)"]
    buy, sell, overlays, subplots = func(df, {k: v[0] for k, v in spec.items()})
    assert len(buy) == len(df) and len(sell) == len(df)
    assert "打分" in subplots


def test_candle_patterns_and_box():
    df = make_df()
    pats = ind.candle_patterns(df)
    assert set(pats) >= {"doji", "hammer", "shooting_star", "long_bull"}
    box = ind.darvas_box(df)
    assert len(box["box_top"]) == len(df)
    fib = ind.fib_levels(df)
    assert "fib_0.618" in fib
    sup, res = ind.support_resistance(df)
    assert len(sup) == len(df) and len(res) == len(df)
    mvp = ind.ants_mvp(df)
    assert mvp["momentum"].dtype == bool
