"""内置策略：每个策略 = 参数定义 + 信号函数(df, params) -> (buy, sell, overlays, subplots)。

overlays: 画在主图上的线 {名称: Series}；subplots: 副图指标 {名称: {线名: Series}}。
"""
import numpy as np
import pandas as pd

from . import ict
from . import indicators as ind


def ma_cross(df, p):
    fast = ind.ema(df["close"], p["快线周期"]) if p["均线类型"] == "EMA" else ind.sma(df["close"], p["快线周期"])
    slow = ind.ema(df["close"], p["慢线周期"]) if p["均线类型"] == "EMA" else ind.sma(df["close"], p["慢线周期"])
    return (ind.crossover(fast, slow), ind.crossunder(fast, slow),
            {f"{p['均线类型']}{p['快线周期']}": fast, f"{p['均线类型']}{p['慢线周期']}": slow}, {})


def macd_cross(df, p):
    line, sig, hist = ind.macd(df["close"], p["快线"], p["慢线"], p["信号线"])
    buy = ind.crossover(line, sig)
    if p["零轴上方才买"]:
        buy = buy & (line > 0)
    return buy, ind.crossunder(line, sig), {}, {"MACD": {"DIF": line, "DEA": sig, "柱": hist}}


def rsi_revert(df, p):
    r = ind.rsi(df["close"], p["周期"])
    buy = ind.crossover(r, p["超卖线"])
    sell = ind.crossunder(r, p["超买线"])
    return buy, sell, {}, {"RSI": {"RSI": r}}


def bollinger_revert(df, p):
    up, mid, lo = ind.bollinger(df["close"], p["周期"], p["倍数"])
    buy = ind.crossover(df["close"], lo)
    sell = ind.crossover(df["close"], mid)
    return buy, sell, {"布林上轨": up, "布林中轨": mid, "布林下轨": lo}, {}


def supertrend_follow(df, p):
    st, direction = ind.supertrend(df, p["ATR周期"], p["倍数"])
    buy = (direction == 1) & (direction.shift(1) == -1)
    sell = (direction == -1) & (direction.shift(1) == 1)
    return buy, sell, {"Supertrend": st}, {}


def kdj_cross(df, p):
    k, d, j = ind.stochastic(df, p["周期"], 3, 3)
    buy = ind.crossover(k, d) & (k < p["低位上限"])
    sell = ind.crossunder(k, d) & (k > p["高位下限"])
    return buy, sell, {}, {"KDJ": {"K": k, "D": d, "J": j}}


def donchian_break(df, p):
    hi = df["high"].shift(1).rolling(p["突破周期"]).max()
    lo = df["low"].shift(1).rolling(p["离场周期"]).min()
    buy = df["close"] > hi
    sell = df["close"] < lo
    return buy, sell, {"唐奇安上轨": hi, "唐奇安下轨": lo}, {}


def combo_trend_rsi(df, p):
    """趋势过滤 + RSI 回调：EMA 多头排列时 RSI 上穿超卖线买入，跌破慢线卖出。"""
    fast = ind.ema(df["close"], p["快线周期"])
    slow = ind.ema(df["close"], p["慢线周期"])
    r = ind.rsi(df["close"], 14)
    buy = ind.crossover(r, p["RSI买入线"]) & (fast > slow)
    sell = ind.crossunder(df["close"], slow)
    return buy, sell, {f"EMA{p['快线周期']}": fast, f"EMA{p['慢线周期']}": slow}, {"RSI": {"RSI": r}}


# 参数定义: (默认值, 最小, 最大, 步长) 或 (默认值, [选项])
STRATEGIES = {
    "均线金叉": (ma_cross, {"均线类型": ("EMA", ["EMA", "SMA"]),
                            "快线周期": (5, 2, 120, 1), "慢线周期": (20, 5, 250, 1)}),
    "MACD金叉": (macd_cross, {"快线": (12, 2, 60, 1), "慢线": (26, 5, 120, 1),
                              "信号线": (9, 2, 60, 1), "零轴上方才买": (False, [False, True])}),
    "RSI超卖反弹": (rsi_revert, {"周期": (14, 2, 60, 1),
                                 "超卖线": (30, 5, 50, 1), "超买线": (70, 50, 95, 1)}),
    "布林带回归": (bollinger_revert, {"周期": (20, 5, 120, 1), "倍数": (2.0, 0.5, 4.0, 0.1)}),
    "Supertrend趋势": (supertrend_follow, {"ATR周期": (10, 2, 60, 1), "倍数": (3.0, 0.5, 8.0, 0.1)}),
    "KDJ金叉": (kdj_cross, {"周期": (9, 3, 60, 1),
                            "低位上限": (30, 10, 60, 1), "高位下限": (70, 40, 90, 1)}),
    "唐奇安突破": (donchian_break, {"突破周期": (20, 5, 120, 1), "离场周期": (10, 3, 120, 1)}),
    "趋势+RSI回调": (combo_trend_rsi, {"快线周期": (20, 5, 120, 1),
                                        "慢线周期": (60, 10, 250, 1), "RSI买入线": (40, 10, 60, 1)}),
}


def macd_rsi_bb_kdj(df, p):
    """四指标共振：MACD/RSI/布林/KDJ 打分，达到买入分买、达到卖出分卖。

    买入分（各1分）：MACD金叉或DIF>DEA且柱放大；RSI上穿超卖线或低于50回升；
    收盘站回布林下轨上方；KDJ低位金叉。
    卖出分（各1分）：MACD死叉；RSI下穿超买线；收盘触布林上轨；KDJ高位死叉。
    """
    line, sig, hist = ind.macd(df["close"], 12, 26, 9)
    r = ind.rsi(df["close"], 14)
    up, mid, lo = ind.bollinger(df["close"], 20, 2.0)
    k, d, j = ind.stochastic(df, 9, 3, 3)

    buy_score = (
        (ind.crossover(line, sig) | ((line > sig) & (hist > hist.shift(1)))).astype(int)
        + (ind.crossover(r, p["RSI超卖线"]) | ((r < 50) & (r > r.shift(1)))).astype(int)
        + ind.crossover(df["close"], lo).astype(int)
        + (ind.crossover(k, d) & (k < 50)).astype(int)
    )
    sell_score = (
        ind.crossunder(line, sig).astype(int)
        + ind.crossunder(r, p["RSI超买线"]).astype(int)
        + (df["close"] >= up).astype(int)
        + (ind.crossunder(k, d) & (k > 50)).astype(int)
    )
    buy = buy_score >= p["买入共振分"]
    sell = sell_score >= p["卖出共振分"]
    overlays = {"布林上轨": up, "布林中轨": mid, "布林下轨": lo}
    subplots = {
        "MACD": {"DIF": line, "DEA": sig, "柱": hist},
        "RSI": {"RSI": r},
        "KDJ": {"K": k, "D": d, "J": j},
    }
    return buy, sell, overlays, subplots


STRATEGIES["MACD+RSI+布林+KDJ共振"] = (macd_rsi_bb_kdj, {
    "买入共振分": (3, 1, 4, 1), "卖出共振分": (2, 1, 4, 1),
    "RSI超卖线": (30, 5, 50, 1), "RSI超买线": (70, 50, 95, 1)})


def ict_strategy(df, p):
    """ICT 示例策略（只做多）：扫 SSL/EQL 流动性 -> MSS 向上 -> 回踩看涨
    FVG/订单块入场。

    状态机逐根推进，只使用当根及以前已确认的 ICT 事件（无未来函数）：
    1. 扫单：SSL/EQL 被刺破后收盘收回，记下扫单极值（止损参考）；
    2. 等待窗内出现 MSS 向上（结构反转确认）；
    3. 之后价格回踩进扫单~MSS 期间形成的看涨 FVG/订单块区间
       （low 进入区间且收盘不破区间下沿）当根收盘发买入信号，
       引擎次根开盘成交（A股 T+1 由引擎保证）；
    4. 止损 = 扫单极值下方（收盘跌破发卖出信号）；止盈 = 固定盈亏比
       或对侧流动性 BSL/EQH（入场时上方最近未扫未破的池子），
       收盘到达发卖出信号；另有最大持仓根数强制离场。
    止损/止盈均以收盘确认、次根开盘成交，口径保守（不假设盘中成交）。
    """
    wait = int(p["等待根数"])
    r = ict.analyze(df, swing=int(p["摆动窗口"]), eq_tol_pct=p["等高容差%"],
                    displacement_atr=p["位移ATR倍数"])
    close = df["close"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    n = len(df)
    buy = np.zeros(n, dtype=bool)
    sell = np.zeros(n, dtype=bool)

    sweep_at = {s["idx"]: s for s in r["sweeps"] if s["kind"] in ("SSL", "EQL")}
    mss_at = {e["idx"]: e for e in r["structure"]
              if e["kind"] == "MSS" and e["direction"] == "bullish"}
    zones = [z for z in r["fvg"] + r["order_blocks"] if z["direction"] == "bullish"]

    state = "idle"          # idle -> swept -> mss -> holding
    sweep = None            # 当前扫单事件
    deadline = -1
    stop = target = None
    held = 0
    for i in range(n):
        if state == "holding":
            held += 1
            if close[i] < stop or close[i] >= target or held >= int(p["最大持仓根数"]):
                sell[i] = True
                state, sweep = "idle", None
            continue
        if state == "idle":
            if i in sweep_at:
                sweep, state, deadline = sweep_at[i], "swept", i + wait
            continue
        if state == "swept":
            if i in mss_at:
                state, deadline = "mss", i + wait
            elif i > deadline:
                state, sweep = "idle", None
            continue
        if state == "mss":
            if close[i] < sweep["extreme"]:        # 扫单低点被收盘跌破，剧本失效
                state, sweep = "idle", None
                continue
            # 入场区：扫单之后、当前根及以前形成的看涨 FVG/订单块
            # （MSS 位移根常是 FVG 的中间根，缺口在 MSS 后 1~2 根才成立）
            hit = [z for z in zones
                   if sweep["idx"] <= z["formed_idx"] < i
                   and low[i] <= z["top"] and close[i] >= z["bottom"]
                   and (z.get("mitigated_idx") is None or z["mitigated_idx"] >= i)
                   and (z.get("invalidated_idx") is None or z["invalidated_idx"] >= i)]
            if hit:
                buy[i] = True
                entry = close[i]                    # 信号价（实际次根开盘成交）
                stop = sweep["extreme"] * 0.999
                if p["止盈模式"] == "对侧流动性":
                    above = [pool["level"] for pool in r["pools"]
                             if pool["kind"] in ("BSL", "EQH")
                             and pool["confirm_idx"] <= i
                             and pool["level"] > entry
                             and (pool["swept_idx"] is None or pool["swept_idx"] > i)
                             and (pool["broken_idx"] is None or pool["broken_idx"] > i)]
                    target = min(above) if above else entry + p["盈亏比"] * (entry - stop)
                else:
                    target = entry + p["盈亏比"] * (entry - stop)
                state, held = "holding", 0
            elif i > deadline:
                state, sweep = "idle", None
    overlays = {"ICT均衡线": r["premium_discount"]["equilibrium"]}
    return (pd.Series(buy, index=df.index), pd.Series(sell, index=df.index),
            overlays, {})


STRATEGIES["ICT扫单反转"] = (ict_strategy, {
    "摆动窗口": (5, 2, 15, 1), "等高容差%": (0.2, 0.0, 2.0, 0.1),
    "位移ATR倍数": (1.0, 0.3, 3.0, 0.1), "等待根数": (20, 3, 120, 1),
    "盈亏比": (2.0, 0.5, 6.0, 0.5), "止盈模式": ("盈亏比", ["盈亏比", "对侧流动性"]),
    "最大持仓根数": (60, 5, 250, 5)})


# 特殊策略（分批仓位，不走信号引擎）：名称 -> (类型, 参数定义)
SPECIAL_STRATEGIES = {
    "网格策略(富途式)": ("grid", {"网格步长%": (1.0, 0.2, 10.0, 0.1),
                                   "每格股数": (1000, 100, 100000, 100),
                                   "最大仓位%": (90, 10, 100, 5)}),
    "马丁格尔DCA(富途式)": ("martingale", {"首仓金额": (10000, 1000, 1000000, 1000),
                                            "加仓跌幅%": (5.0, 1.0, 30.0, 0.5),
                                            "加仓倍数": (2.0, 1.0, 4.0, 0.5),
                                            "止盈%": (5.0, 1.0, 50.0, 0.5),
                                            "最大加仓次数": (5, 0, 10, 1)}),
}


def six_score(df, p):
    """六指标打分（长桥模拟盘同款逻辑）：硬门槛 + 打分。

    硬门槛：价>MA20>MA50、RSI 在区间内、突破20日高或回踩MA20。
    打分（各1分）：MACD多头、BBKD多头、VEGAS站上短隧道、
    成交量配合（突破放量/回踩缩量）、SAR多头、ICT（BOS/FVG/扫单/订单块）。
    达到买入分买入；跌破MA20或SAR翻空卖出。
    """
    close = df["close"]
    ma20, ma50 = ind.sma(close, 20), ind.sma(close, 50)
    r = ind.rsi(close, 14)
    dif, dea, hist = ind.macd(close, 12, 26, 9)
    bb = ind.bbkd(df)
    _, e144, e169, _, _ = ind.vegas_tunnel(close)
    _, sar_bull = ind.psar(df)
    hi20 = df["high"].shift(1).rolling(20).max()
    vol_ratio = df["volume"] / df["volume"].shift(1).rolling(20).mean()
    breakout = close > hi20
    pullback = close <= ma20 * 1.02

    ict_hit = pd.Series(False, index=df.index)
    try:
        res = ict.analyze(df, swing=5)
        for ev in res["structure"]:
            if ev["kind"] in ("BOS", "MSS") and ev["direction"] == "bullish":
                ict_hit.iloc[ev["idx"]] = True
        for z in res["fvg"] + res["order_blocks"]:
            if z["direction"] == "bullish":
                ict_hit.iloc[z["idx"]:z["idx"] + 5] = True
        for s in res["sweeps"]:
            if s["kind"] in ("SSL", "EQL"):
                ict_hit.iloc[s["idx"]] = True
    except Exception:
        pass

    score = (
        ((dif > dea) & (hist > 0)).astype(int)
        + bb["bbkd_bull"].astype(int)
        + ((close > e169) & (e144 > e169 * 0.98)).astype(int)
        + (((breakout) & (vol_ratio >= 1.2))
           | ((~breakout) & (vol_ratio <= 1.0))).astype(int)
        + sar_bull.astype(int)
        + ict_hit.astype(int)
    )
    gate = (close > ma20) & (ma20 > ma50) & (r >= p["RSI下限"]) \
        & (r <= p["RSI上限"]) & (breakout | pullback)
    buy = gate & (score >= p["买入打分"])
    sell = (close < ma20) | (~sar_bull & sar_bull.shift(1).fillna(False))
    overlays = {"MA20": ma20, "MA50": ma50,
                "VEGAS144": e144, "VEGAS169": e169}
    subplots = {"MACD": {"DIF": dif, "DEA": dea, "柱": hist},
                "RSI": {"RSI": r},
                "KDJ": {"K": bb["k"], "D": bb["d"], "J": bb["j"]},
                "打分": {"score": score.astype(float)}}
    return buy.fillna(False), sell.fillna(False), overlays, subplots


STRATEGIES["六指标打分(MACD/BBKD/VEGAS/量/SAR/ICT)"] = (six_score, {
    "买入打分": (3, 1, 6, 1), "RSI下限": (45, 0, 60, 1),
    "RSI上限": (72, 55, 95, 1)})
