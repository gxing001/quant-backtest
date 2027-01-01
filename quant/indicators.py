"""TradingView 风格指标（Pine Script 语义对齐）。

对齐要点：
- EMA: ta.ema，alpha=2/(n+1)，首值用 SMA 种子（Pine 同）。
- RSI: ta.rsi，Wilder 平滑（RMA），不是简单平均。
- ATR: ta.atr，Wilder 平滑的 True Range。
- MACD: ta.macd，快慢 EMA 差，信号线为 MACD 的 EMA，柱 = MACD-信号。
- Bollinger: ta.bb，中轨 SMA，带宽为总体标准差（ddof=0，Pine 同）。
- Supertrend: ta.supertrend，ATR 通道 + 趋势翻转。
- Stochastic: ta.stoch，未平滑 %K；KDJ 为其 SMA 平滑变体。
- VWAP: ta.vwap，按日重置（日内数据）；日线数据退化为累计。
"""
import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    # Pine ta.ema: 首个有效值为前 n 个的 SMA，之后递推
    alpha = 2.0 / (n + 1)
    out = pd.Series(np.nan, index=s.index, dtype=float)
    vals = s.to_numpy(dtype=float)
    seed = np.nanmean(vals[:n]) if len(vals) >= n else np.nan
    if len(vals) < n or np.isnan(seed):
        return out
    prev = seed
    out.iloc[n - 1] = prev
    for i in range(n, len(vals)):
        prev = alpha * vals[i] + (1 - alpha) * prev
        out.iloc[i] = prev
    return out


def rma(s: pd.Series, n: int) -> pd.Series:
    """Wilder 平滑，Pine ta.rma。"""
    alpha = 1.0 / n
    out = pd.Series(np.nan, index=s.index, dtype=float)
    vals = s.to_numpy(dtype=float)
    # 找第一个非 NaN 起点
    start = 0
    while start < len(vals) and np.isnan(vals[start]):
        start += 1
    if start + n > len(vals):
        return out
    prev = np.mean(vals[start:start + n])
    out.iloc[start + n - 1] = prev
    for i in range(start + n, len(vals)):
        if np.isnan(vals[i]):
            out.iloc[i] = prev
            continue
        prev = alpha * vals[i] + (1 - alpha) * prev
        out.iloc[i] = prev
    return out


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    line = ema(close, fast) - ema(close, slow)
    sig = ema(line.dropna(), signal).reindex(close.index)
    hist = line - sig
    return line, sig, hist


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = rma(gain, n)
    avg_loss = rma(loss, n)
    rs = avg_gain / avg_loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    out[avg_loss == 0] = 100.0
    return out


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["close"].shift(1)
    return pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev_close).abs(),
        (df["low"] - prev_close).abs(),
    ], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return rma(true_range(df), n)


def bollinger(close: pd.Series, n: int = 20, mult: float = 2.0):
    mid = sma(close, n)
    std = close.rolling(n).std(ddof=0)  # Pine ta.stdev 默认总体标准差
    return mid + mult * std, mid, mid - mult * std


def supertrend(df: pd.DataFrame, period: int = 10, mult: float = 3.0):
    """返回 (supertrend 线, direction)；direction=1 上升趋势，-1 下降（Pine ta.supertrend 语义取反符号）。"""
    hl2 = (df["high"] + df["low"]) / 2
    a = atr(df, period)
    upper = hl2 + mult * a
    lower = hl2 - mult * a
    close = df["close"].to_numpy(dtype=float)
    up = upper.to_numpy(dtype=float)
    lo = lower.to_numpy(dtype=float)
    n = len(df)
    final_up = np.full(n, np.nan)
    final_lo = np.full(n, np.nan)
    st = np.full(n, np.nan)
    direction = np.ones(n)
    for i in range(n):
        if np.isnan(up[i]):
            continue
        if i == 0 or np.isnan(final_up[i - 1]):
            final_up[i], final_lo[i] = up[i], lo[i]
        else:
            final_up[i] = up[i] if (up[i] < final_up[i - 1] or close[i - 1] > final_up[i - 1]) else final_up[i - 1]
            final_lo[i] = lo[i] if (lo[i] > final_lo[i - 1] or close[i - 1] < final_lo[i - 1]) else final_lo[i - 1]
        if i == 0 or np.isnan(st[i - 1]):
            direction[i] = 1
        elif st[i - 1] == final_up[i - 1]:
            direction[i] = 1 if close[i] > final_up[i] else -1
        else:
            direction[i] = -1 if close[i] < final_lo[i] else 1
        st[i] = final_lo[i] if direction[i] == 1 else final_up[i]
    return (pd.Series(st, index=df.index),
            pd.Series(direction, index=df.index))


def stochastic(df: pd.DataFrame, n: int = 14, k_smooth: int = 3, d_smooth: int = 3):
    """KDJ：%K 为 n 日 RSV 的 k_smooth 日 SMA，%D 为 %K 的 d_smooth 日 SMA，J=3K-2D。"""
    ll = df["low"].rolling(n).min()
    hh = df["high"].rolling(n).max()
    rsv = (df["close"] - ll) / (hh - ll).replace(0, np.nan) * 100
    k = sma(rsv, k_smooth)
    d = sma(k, d_smooth)
    j = 3 * k - 2 * d
    return k, d, j


def vwap(df: pd.DataFrame) -> pd.Series:
    """按日重置的 VWAP；日线数据每根独立，等于当日典型价。"""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = tp * df["volume"]
    dates = pd.Series(df.index.date, index=df.index)
    cum_pv = pv.groupby(dates).cumsum()
    cum_v = df["volume"].groupby(dates).cumsum()
    return cum_pv / cum_v.replace(0, np.nan)


def crossover(a: pd.Series, b) -> pd.Series:
    """Pine ta.crossover：a 上穿 b。"""
    b = b if isinstance(b, pd.Series) else pd.Series(b, index=a.index, dtype=float)
    return (a > b) & (a.shift(1) <= b.shift(1))


def crossunder(a: pd.Series, b) -> pd.Series:
    b = b if isinstance(b, pd.Series) else pd.Series(b, index=a.index, dtype=float)
    return (a < b) & (a.shift(1) >= b.shift(1))


def vegas_tunnel(close: pd.Series, filter_n: int = 12,
                 short1: int = 144, short2: int = 169,
                 long1: int = 576, long2: int = 676):
    """VEGAS 隧道（詩魂 BBKD V11 默认参数）：过滤线 EMA12 +
    短隧道 EMA144/169 + 长隧道 EMA576/676。数据不足时长隧道为 NaN。"""
    return (ema(close, filter_n), ema(close, short1), ema(close, short2),
            ema(close, long1), ema(close, long2))


def psar(df: pd.DataFrame, step: float = 0.02, max_step: float = 0.2):
    """抛物线 SAR（全能K线 V11）。返回 (sar, bullish) 两个 Series。"""
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    close = df["close"].to_numpy(dtype=float)
    n = len(df)
    sar = np.full(n, np.nan)
    bull = np.zeros(n, dtype=bool)
    if n < 2:
        return pd.Series(sar, index=df.index), pd.Series(bull, index=df.index)
    is_bull = close[1] > close[0]
    cur = low[0] if is_bull else high[0]
    ep = high[0] if is_bull else low[0]
    af = step
    for i in range(1, n):
        cur = cur + af * (ep - cur)
        if is_bull:
            if low[i] < cur:
                is_bull, cur, ep, af = False, ep, low[i], step
            elif high[i] > ep:
                ep, af = high[i], min(af + step, max_step)
        else:
            if high[i] > cur:
                is_bull, cur, ep, af = True, ep, high[i], step
            elif low[i] < ep:
                ep, af = low[i], min(af + step, max_step)
        sar[i] = cur
        bull[i] = is_bull
    return pd.Series(sar, index=df.index), pd.Series(bull, index=df.index)


def bbkd(df: pd.DataFrame, bb_n: int = 20, bb_mult: float = 2.0,
         kd_n: int = 9, k_smooth: int = 3, d_smooth: int = 3):
    """BBKD（詩魂 BBKD V11）：布林(20,2) + KD(9,3,3) 组合读数。

    返回 dict：布林三轨、K/D/J、以及多头状态 bbkd_bull
    （收盘在中轨与上轨之间 且 K>D 且 K<80 未超买）。
    """
    up, mid, lo = bollinger(df["close"], bb_n, bb_mult)
    k, d, j = stochastic(df, kd_n, k_smooth, d_smooth)
    bull = (df["close"] > mid) & (df["close"] < up) & (k > d) & (k < 80)
    return {"bb_up": up, "bb_mid": mid, "bb_lo": lo,
            "k": k, "d": d, "j": j, "bbkd_bull": bull.fillna(False)}


def candle_patterns(df: pd.DataFrame):
    """单根K线形态（酒田K线 V23）：十字/蜻蜓/锤子/吊人/流星/长阳长阴。

    按实体与影线比例判定，返回 dict of bool Series。
    """
    o, h, l, c = df["open"], df["high"], df["low"], df["close"]
    body = (c - o).abs()
    rng = (h - l).replace(0, np.nan)
    upper = h - np.maximum(o, c)
    lower = np.minimum(o, c) - l
    atr14 = atr(df, 14)
    return {
        "doji": (body <= 0.1 * rng).fillna(False),
        "dragonfly": ((lower >= 2 * body) & (upper <= 0.1 * rng)
                      & (body <= 0.2 * rng)).fillna(False),
        "hammer": ((lower >= 2 * body) & (upper <= 0.2 * rng)
                   & (c > o)).fillna(False),
        "hanging_man": ((lower >= 2 * body) & (upper <= 0.2 * rng)
                        & (c < o)).fillna(False),
        "shooting_star": ((upper >= 2 * body) & (lower <= 0.2 * rng)
                          & (c < o)).fillna(False),
        "long_bull": ((c - o) >= 1.5 * atr14).fillna(False),
        "long_bear": ((o - c) >= 1.5 * atr14).fillna(False),
    }


def darvas_box(df: pd.DataFrame, size: int = 5):
    """Darvas 箱型（酒田 V23，箱子规模5）：近 size 根高低点成箱，
    收盘突破箱顶为 breakout，跌破箱底为 breakdown。"""
    top = df["high"].shift(1).rolling(size).max()
    bottom = df["low"].shift(1).rolling(size).min()
    return {"box_top": top, "box_bottom": bottom,
            "breakout": (df["close"] > top).fillna(False),
            "breakdown": (df["close"] < bottom).fillna(False)}


def fib_levels(df: pd.DataFrame, lookback: int = 60):
    """FIBO 回撤位（酒田 V23 倍率）：以近 lookback 根高低点为区间。"""
    hi = df["high"].rolling(lookback).max()
    lo = df["low"].rolling(lookback).min()
    ratios = [0.236, 0.382, 0.5, 0.618, 0.764]
    return {f"fib_{r}": hi - (hi - lo) * r for r in ratios}


def support_resistance(df: pd.DataFrame, period: int = 15):
    """水平支撑/压力（酒田 V23 周期15）：近 period 根最低/最高。"""
    return (df["low"].shift(1).rolling(period).min(),
            df["high"].shift(1).rolling(period).max())


def ants_mvp(df: pd.DataFrame, days: int = 10, mom_ratio: float = 0.8,
             price_pct: float = 20.0, vol_pct: float = 20.0):
    """ANTS-MVP 动能（酒田 V23 默认）：观测期内涨幅与放量同时达标。

    momentum: days 日涨幅 >= price_pct% 且量比 >= 1+vol_pct/100；
    strength: 涨幅占门槛比例（封顶1）。
    """
    ret = df["close"].pct_change(days) * 100
    vol_ratio = df["volume"] / df["volume"].shift(days).rolling(days).mean()
    price_ok = ret >= price_pct * mom_ratio
    vol_ok = vol_ratio >= 1 + vol_pct / 100 * mom_ratio
    return {"ret_pct": ret, "vol_ratio": vol_ratio,
            "momentum": (price_ok & vol_ok).fillna(False),
            "strength": (ret / price_pct).clip(0, 1)}
