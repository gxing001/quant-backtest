"""ICT（Inner Circle Trader）工具箱：FVG / 订单块 / 市场结构 / 流动性 / 溢价折价。

纯 pandas/numpy，无新依赖。输入 df 列名与 quant/data.py 一致：
open / close / high / low / volume，索引为 datetime。

无未来函数约定（重要）：
- 摆动高/低点（swing）需要右侧 ``right`` 根 K 线走完才能确认，
  因此每个摆动点带 ``confirm_idx = idx + right``，在 confirm_idx 之前
  它对任何信号都不可见；BOS/MSS、流动性池、扫单、均衡线都只使用
  已确认（confirm_idx <= 当前根）的摆动点。
- FVG 在第三根 K 线收盘后才成立（formed_idx = 第三根的位置）。
- 订单块在位移 K 线收盘、结构突破确认后才成立（formed_idx = 位移根）。
- 回补（mitigated）/失效（invalidated）/扫单（swept）只记录事后事实，
  不回头修改形成时点的信息；策略在某根 K 线上只能使用该根及以前
  已确认的事件（见 strategies.ict_strategy 的状态机）。

所有 idx 均为位置索引（0 起），date 为 df.index[idx]。
方向约定：``bullish`` 看涨（红系）、``bearish`` 看跌（绿系），与 A股红涨绿跌一致。
"""
import numpy as np
import pandas as pd

from . import indicators as ind


def _ohlc(df):
    return (df["open"].to_numpy(dtype=float), df["close"].to_numpy(dtype=float),
            df["high"].to_numpy(dtype=float), df["low"].to_numpy(dtype=float))


# ---------------------------------------------------------------- 摆动点
def swing_points(df: pd.DataFrame, left: int = 5, right: int = 5) -> list:
    """摆动高/低点：high 严格大于左右各 left/right 根为摆动高（低点镜像）。

    返回 [{idx, date, price, kind: 'high'|'low', confirm_idx}]，按 idx 排序。
    confirm_idx = idx + right，在此之前该摆动点不可用（无未来函数）。
    """
    _, _, high, low = _ohlc(df)
    n = len(df)
    out = []
    for i in range(left, n - right):
        if high[i] > high[i - left:i].max() and high[i] > high[i + 1:i + right + 1].max():
            out.append({"idx": i, "date": df.index[i], "price": float(high[i]),
                        "kind": "high", "confirm_idx": i + right})
        if low[i] < low[i - left:i].min() and low[i] < low[i + 1:i + right + 1].min():
            out.append({"idx": i, "date": df.index[i], "price": float(low[i]),
                        "kind": "low", "confirm_idx": i + right})
    return out


# ---------------------------------------------------------------- FVG
def find_fvg(df: pd.DataFrame, min_gap_pct: float = 0.0) -> list:
    """公允价值缺口（Fair Value Gap）：三根 K 线缺口。

    看涨 FVG：第 3 根 low > 第 1 根 high，区间 [第1根high, 第3根low]；
    看跌镜像。formed_idx = 第 3 根位置（收盘后成立）。
    touched_idx = 之后首次回踩进区间的根；mitigated_idx = 之后首次完全
    回补（看涨: low <= 区间下沿）的根，None 表示尚未回补。
    min_gap_pct: 缺口高度占价格的最小百分比，过滤噪声小缺口。
    """
    _, _, high, low = _ohlc(df)
    n = len(df)
    out = []
    for i in range(1, n - 1):
        if low[i + 1] > high[i - 1]:
            bottom, top, direction = high[i - 1], low[i + 1], "bullish"
        elif high[i + 1] < low[i - 1]:
            bottom, top, direction = high[i + 1], low[i - 1], "bearish"
        else:
            continue
        if (top - bottom) / bottom * 100 < min_gap_pct:
            continue
        touched = mitigated = None
        for j in range(i + 2, n):
            if direction == "bullish":
                if touched is None and low[j] <= top:
                    touched = j
                if low[j] <= bottom:
                    mitigated = j
                    break
            else:
                if touched is None and high[j] >= bottom:
                    touched = j
                if high[j] >= top:
                    mitigated = j
                    break
        out.append({"direction": direction, "idx": i, "formed_idx": i + 1,
                    "date": df.index[i + 1], "top": float(top), "bottom": float(bottom),
                    "touched_idx": touched, "mitigated_idx": mitigated})
    return out


# ---------------------------------------------------------------- 市场结构
def structure_events(df: pd.DataFrame, left: int = 5, right: int = 5,
                     swings: list = None) -> list:
    """BOS / MSS：收盘突破最近已确认摆动高/低点。

    - BOS（Break of Structure）：顺当前趋势方向的突破，趋势延续。
    - MSS（Market Structure Shift）：逆当前趋势方向的突破，趋势反转。
    趋势未确立（首个突破）记为 BOS 并确立趋势。
    每个摆动价位只触发一次；新摆动点确认后替换待突破价位。
    事件只能发生在摆动点 confirm_idx 当根或之后（无未来函数）：
    若确认时价格已越过价位，事件记在确认根（当时才"知道"这个摆动点）。
    返回 [{idx, date, kind: 'BOS'|'MSS', direction, level, swing_idx}]。
    """
    _, close, _, _ = _ohlc(df)
    swings = swing_points(df, left, right) if swings is None else swings
    by_confirm = {}
    for s in swings:
        by_confirm.setdefault(s["confirm_idx"], []).append(s)
    events = []
    trend = 0                      # 1 上升 / -1 下降 / 0 未确立
    pend_high = pend_low = None    # 待突破的摆动点 dict
    for i in range(len(df)):
        for s in by_confirm.get(i, []):
            if s["kind"] == "high":
                pend_high = s
            else:
                pend_low = s
        if pend_high is not None and close[i] > pend_high["price"]:
            kind = "MSS" if trend == -1 else "BOS"
            events.append({"idx": i, "date": df.index[i], "kind": kind,
                           "direction": "bullish", "level": pend_high["price"],
                           "swing_idx": pend_high["idx"]})
            trend, pend_high = 1, None
        elif pend_low is not None and close[i] < pend_low["price"]:
            kind = "MSS" if trend == 1 else "BOS"
            events.append({"idx": i, "date": df.index[i], "kind": kind,
                           "direction": "bearish", "level": pend_low["price"],
                           "swing_idx": pend_low["idx"]})
            trend, pend_low = -1, None
    return events


# ---------------------------------------------------------------- 订单块
def order_blocks(df: pd.DataFrame, left: int = 5, right: int = 5,
                 displacement_atr: float = 1.0, body_ratio: float = 0.6,
                 lookback: int = 10, events: list = None) -> list:
    """订单块（Order Block）：位移突破结构前最后一根反向 K 线的区间。

    位移（displacement）定义：结构突破根实体 >= displacement_atr * ATR14
    （ATR 取前一根，避免用当根信息放大阈值），且实体占整根振幅 >= body_ratio。
    看涨订单块 = 突破前 lookback 根内最后一根阴线，区间 [low, high]；看跌镜像。
    formed_idx = 位移根；touched_idx = 之后首次回踩区间；
    invalidated_idx = 之后收盘穿越区间远端（看涨: close < bottom），
    None 表示仍然有效。
    """
    open_, close, high, low = _ohlc(df)
    n = len(df)
    atr_prev = ind.atr(df, 14).shift(1).to_numpy(dtype=float)
    events = structure_events(df, left, right) if events is None else events
    out = []
    for ev in events:
        i = ev["idx"]
        body = abs(close[i] - open_[i])
        rng = high[i] - low[i]
        if np.isnan(atr_prev[i]) or body < displacement_atr * atr_prev[i]:
            continue
        if rng <= 0 or body / rng < body_ratio:
            continue
        if ev["direction"] == "bullish" and close[i] <= open_[i]:
            continue
        if ev["direction"] == "bearish" and close[i] >= open_[i]:
            continue
        ob_idx = None
        for j in range(i - 1, max(-1, i - 1 - lookback), -1):
            if ev["direction"] == "bullish" and close[j] < open_[j]:
                ob_idx = j
                break
            if ev["direction"] == "bearish" and close[j] > open_[j]:
                ob_idx = j
                break
        if ob_idx is None:
            continue
        bottom, top = float(low[ob_idx]), float(high[ob_idx])
        touched = invalidated = None
        for j in range(i + 1, n):
            if ev["direction"] == "bullish":
                if touched is None and low[j] <= top:
                    touched = j
                if close[j] < bottom:
                    invalidated = j
                    break
            else:
                if touched is None and high[j] >= bottom:
                    touched = j
                if close[j] > top:
                    invalidated = j
                    break
        out.append({"direction": ev["direction"], "idx": ob_idx, "formed_idx": i,
                    "date": df.index[ob_idx], "top": top, "bottom": bottom,
                    "touched_idx": touched, "invalidated_idx": invalidated,
                    "structure": ev["kind"]})
    return out


# ---------------------------------------------------------------- 流动性
def liquidity_pools(df: pd.DataFrame, left: int = 5, right: int = 5,
                    eq_tol_pct: float = 0.2, swings: list = None) -> list:
    """流动性池：摆动高 = BSL（买方流动性）、摆动低 = SSL（卖方流动性），
    两个相近摆动高/低（相对差 <= eq_tol_pct%，间隔 > left+right 根）合并为
    EQH / EQL（等高/等低，止损最密集处）。

    池子在摆动点 confirm_idx（EQH/EQL 取第二个摆动点的确认根）之后才可见。
    swept_idx = 之后首次刺破价位但收盘收回（扫单 sweep）的根；
    broken_idx = 之后首次收盘穿越价位的根。两者谁先发生记谁，池子随即失效。
    返回 [{kind: 'BSL'|'SSL'|'EQH'|'EQL', level, idxs, confirm_idx,
           swept_idx, broken_idx}]。
    """
    _, close, high, low = _ohlc(df)
    swings = swing_points(df, left, right) if swings is None else swings
    pools = []
    used = set()
    # 先配 EQH/EQL：同类摆动点两两比对，取时间上相邻的合格配对
    for kind, pool_kind in (("high", "EQH"), ("low", "EQL")):
        pts = [s for s in swings if s["kind"] == kind]
        for a, b in zip(pts, pts[1:]):
            if id(a) in used or id(b) in used:
                continue
            if b["idx"] - a["idx"] <= left + right:
                continue
            if abs(a["price"] - b["price"]) / a["price"] * 100 <= eq_tol_pct:
                pools.append({"kind": pool_kind,
                              "level": float((a["price"] + b["price"]) / 2),
                              "idxs": [a["idx"], b["idx"]],
                              "confirm_idx": b["confirm_idx"],
                              "swept_idx": None, "broken_idx": None})
                used.add(id(a))
                used.add(id(b))
    for s in swings:
        if id(s) in used:
            continue
        pools.append({"kind": "BSL" if s["kind"] == "high" else "SSL",
                      "level": s["price"], "idxs": [s["idx"]],
                      "confirm_idx": s["confirm_idx"],
                      "swept_idx": None, "broken_idx": None})
    n = len(df)
    for p in pools:
        for j in range(p["confirm_idx"], n):
            if p["kind"] in ("BSL", "EQH"):
                if close[j] > p["level"]:
                    p["broken_idx"] = j
                    break
                if high[j] > p["level"]:      # 刺破后收盘收回 = 扫单
                    p["swept_idx"] = j
                    break
            else:
                if close[j] < p["level"]:
                    p["broken_idx"] = j
                    break
                if low[j] < p["level"]:
                    p["swept_idx"] = j
                    break
    pools.sort(key=lambda p: p["confirm_idx"])
    return pools


def sweeps(df: pd.DataFrame, left: int = 5, right: int = 5,
           eq_tol_pct: float = 0.2, pools: list = None) -> list:
    """扫单事件列表：[{idx, date, kind（池子类型）, level, extreme}]。
    extreme = 扫单根的极值（SSL/EQL 为 low，BSL/EQH 为 high），
    策略止损放 extreme 外侧。"""
    _, _, high, low = _ohlc(df)
    pools = liquidity_pools(df, left, right, eq_tol_pct) if pools is None else pools
    out = []
    for p in pools:
        j = p["swept_idx"]
        if j is None:
            continue
        extreme = float(low[j]) if p["kind"] in ("SSL", "EQL") else float(high[j])
        out.append({"idx": j, "date": df.index[j], "kind": p["kind"],
                    "level": p["level"], "extreme": extreme})
    out.sort(key=lambda s: s["idx"])
    return out


# ---------------------------------------------------------------- 溢价/折价
def premium_discount(df: pd.DataFrame, left: int = 5, right: int = 5,
                     swings: list = None) -> dict:
    """溢价/折价区：最近已确认摆动高、低构成的区间，50% 为均衡线（EQ）。

    返回 {equilibrium: Series（每根当时已知的均衡价，未确立为 NaN，
    只用已确认摆动点，无未来函数）, high, low, eq, zone}，
    zone 为最后一根收盘相对均衡的位置：'premium' / 'discount' / None。
    ICT 惯例：折价区找多、溢价区找空。
    """
    swings = swing_points(df, left, right) if swings is None else swings
    by_confirm = {}
    for s in swings:
        by_confirm.setdefault(s["confirm_idx"], []).append(s)
    eq = np.full(len(df), np.nan)
    last_high = last_low = None
    for i in range(len(df)):
        for s in by_confirm.get(i, []):
            if s["kind"] == "high":
                last_high = s["price"]
            else:
                last_low = s["price"]
        if last_high is not None and last_low is not None and last_high > last_low:
            eq[i] = (last_high + last_low) / 2
    series = pd.Series(eq, index=df.index, name="ICT均衡线")
    zone = None
    if last_high is not None and last_low is not None and last_high > last_low:
        zone = "premium" if df["close"].iloc[-1] > (last_high + last_low) / 2 else "discount"
    return {"equilibrium": series, "high": last_high, "low": last_low,
            "eq": float(eq[-1]) if len(eq) and not np.isnan(eq[-1]) else None,
            "zone": zone}


# ---------------------------------------------------------------- 一键分析
def analyze(df: pd.DataFrame, swing: int = 5, eq_tol_pct: float = 0.2,
            displacement_atr: float = 1.0, min_gap_pct: float = 0.0) -> dict:
    """一次算齐全部 ICT 结构，供 GUI 绘制与策略使用。

    swing: 摆动点左右确认根数。返回 dict：
    swings / fvg / structure / order_blocks / pools / sweeps / premium_discount。
    """
    swings = swing_points(df, swing, swing)
    events = structure_events(df, swing, swing, swings=swings)
    pools = liquidity_pools(df, swing, swing, eq_tol_pct, swings=swings)
    return {
        "swings": swings,
        "fvg": find_fvg(df, min_gap_pct),
        "structure": events,
        "order_blocks": order_blocks(df, swing, swing, displacement_atr,
                                     events=events),
        "pools": pools,
        "sweeps": sweeps(df, pools=pools),
        "premium_discount": premium_discount(df, swing, swing, swings=swings),
    }
