"""TradingView 风格图表功能：K线类型变换 + 指标注册表。"""
import numpy as np
import pandas as pd

from . import indicators as ind


def heikin_ashi(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    ha_close = (df["open"] + df["high"] + df["low"] + df["close"]) / 4
    ha_open = pd.Series(np.nan, index=df.index)
    ha_open.iloc[0] = (df["open"].iloc[0] + df["close"].iloc[0]) / 2
    for i in range(1, len(df)):
        ha_open.iloc[i] = (ha_open.iloc[i - 1] + ha_close.iloc[i - 1]) / 2
    out["open"] = ha_open
    out["close"] = ha_close
    out["high"] = pd.concat([df["high"], ha_open, ha_close], axis=1).max(axis=1)
    out["low"] = pd.concat([df["low"], ha_open, ha_close], axis=1).min(axis=1)
    return out


# 指标注册表: 名称 -> (类型 overlay/subplot, 计算函数 df -> {线名: Series})
def _ema(df, n):
    return {f"EMA{n}": ind.ema(df["close"], n)}


def _sma(df, n):
    return {f"SMA{n}": ind.sma(df["close"], n)}


def _bb(df):
    up, mid, lo = ind.bollinger(df["close"], 20, 2.0)
    return {"BB上轨": up, "BB中轨": mid, "BB下轨": lo}


def _vwap(df):
    return {"VWAP": ind.vwap(df)}


def _supertrend(df):
    st, _ = ind.supertrend(df, 10, 3.0)
    return {"Supertrend": st}


def _macd(df):
    line, sig, hist = ind.macd(df["close"])
    return {"DIF": line, "DEA": sig, "柱": hist}


def _rsi(df):
    return {"RSI14": ind.rsi(df["close"], 14)}


def _kdj(df):
    k, d, j = ind.stochastic(df, 9, 3, 3)
    return {"K": k, "D": d, "J": j}


def _atr(df):
    return {"ATR14": ind.atr(df, 14)}


def _avg_price(df):
    """成交均价 = 成交额/成交量（当日 VWAP），无成交额时用典型价。"""
    if "amount" in df.columns:
        return {"成交均价": df["amount"] / df["volume"].replace(0, float("nan"))}
    return {"成交均价": (df["high"] + df["low"] + df["close"]) / 3}


def _volume(df):
    return {"成交量": df["volume"]}



def _vegas(df):
    f, s1, s2, l1, l2 = ind.vegas_tunnel(df["close"])
    return {"VEGAS过滤12": f, "VEGAS144": s1, "VEGAS169": s2,
            "VEGAS576": l1, "VEGAS676": l2}


def _psar(df):
    sar, _ = ind.psar(df)
    return {"SAR": sar}


def _darvas(df):
    box = ind.darvas_box(df)
    return {"Darvas箱顶": box["box_top"], "Darvas箱底": box["box_bottom"]}


def _sr(df):
    sup, res = ind.support_resistance(df)
    return {"支撑15": sup, "压力15": res}


def _fib(df):
    return ind.fib_levels(df)


def _mvp(df):
    m = ind.ants_mvp(df)
    return {"MVP涨幅%": m["ret_pct"], "MVP量比": m["vol_ratio"]}

INDICATORS = {
    "EMA20": ("overlay", lambda df: _ema(df, 20)),
    "EMA60": ("overlay", lambda df: _ema(df, 60)),
    "SMA5": ("overlay", lambda df: _sma(df, 5)),
    "SMA20": ("overlay", lambda df: _sma(df, 20)),
    "布林带BB": ("overlay", _bb),
    "VWAP": ("overlay", _vwap),
    "成交均价": ("overlay", _avg_price),
    "Supertrend": ("overlay", _supertrend),
    "MACD": ("subplot", _macd),
    "RSI": ("subplot", _rsi),
    "KDJ": ("subplot", _kdj),
    "ATR": ("subplot", _atr),
    "成交量": ("subplot", _volume),
    "VEGAS隧道": ("overlay", _vegas),
    "SAR抛物线": ("overlay", _psar),
    "Darvas箱型": ("overlay", _darvas),
    "支撑压力": ("overlay", _sr),
    "FIBO回撤": ("overlay", _fib),
    "ANTS-MVP动能": ("subplot", _mvp),
}

FIB_LEVELS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1.0]
