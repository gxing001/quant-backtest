"""富途式网格 / 马丁格尔(DCA) 策略回测。

网格（基准价网格）：以基准价为锚，跌 step% 买一份、涨 step% 卖一份，
成交后基准价移到成交价。日线回测用收盘价触发（保守口径，避免日内高低点顺序假设的乐观偏差）；实盘盘中触发收益会不同。
马丁格尔：首仓买入，跌 add_step% 加仓（金额翻倍），
均价涨 take_profit% 全部卖出并重置。
"""
import numpy as np
import pandas as pd

from .engine import Result, Trade, compute_metrics, limit_pct


def _fees(amount, commission, min_commission, sell=False, stamp_tax=0.0005):
    fee = max(amount * commission, min_commission)
    if sell:
        fee += amount * stamp_tax
    return fee


def run_grid(df, code="", cash=100_000.0, step_pct=1.0, shares_per_grid=1000,
             max_position_pct=90.0, commission=0.00025, min_commission=5.0,
             slippage=0.0005):
    us = any(c.isalpha() for c in (code or ""))
    lot = 1 if us else 100
    shares_per_grid = max(lot, int(shares_per_grid / lot) * lot)
    step = step_pct / 100
    ref = float(df["open"].iloc[0])   # 初始基准价
    cash_now, shares = cash, 0
    lots = []  # FIFO: (买入日idx, 价格, 股数, 成本含费)
    equity = np.zeros(len(df))
    trades = []
    for i in range(len(df)):
        hi = lo = close = float(df["close"].iloc[i])  # 收盘价触发，保守口径
        for _ in range(50):
            buy_at = ref * (1 - step)
            sell_at = ref * (1 + step)
            if lo <= buy_at:
                fill = buy_at * (1 + slippage)
                amount = shares_per_grid * fill
                fee = _fees(amount, commission, min_commission)
                pos_value = shares * close
                if cash_now >= amount + fee and (pos_value + amount) <= cash * max_position_pct / 100:
                    cash_now -= amount + fee
                    shares += shares_per_grid
                    lots.append((i, fill, shares_per_grid, amount + fee))
                    ref = buy_at
                    continue
                break
            if hi >= sell_at and shares >= shares_per_grid:
                # T+1：只能卖昨日及以前买的
                sellable = sum(s for j, _, s, _ in lots if j < i)
                if sellable < shares_per_grid:
                    break
                fill = sell_at * (1 - slippage)
                amount = shares_per_grid * fill
                fee = _fees(amount, commission, min_commission, sell=True,
                            stamp_tax=0 if us else 0.0005)
                cash_now += amount - fee
                shares -= shares_per_grid
                # FIFO 结算
                remain, cost = shares_per_grid, 0.0
                entry_i, entry_price = lots[0][0], lots[0][1]
                while remain > 0:
                    j, p, s, c = lots[0]
                    take = min(s, remain)
                    cost += c * take / s
                    remain -= take
                    if take == s:
                        lots.pop(0)
                    else:
                        lots[0] = (j, p, s - take, c * (s - take) / s)
                pnl = (amount - fee) - cost
                trades.append(Trade(df.index[entry_i], df.index[i], entry_price, fill,
                                    shares_per_grid, pnl, pnl / cost * 100, i - entry_i))
                ref = sell_at
                continue
            break
        equity[i] = cash_now + shares * close
    eq = pd.Series(equity, index=df.index, name="equity")
    return Result(eq, trades, compute_metrics(eq, trades, df))


def run_martingale(df, code="", cash=100_000.0, first_amount=10_000.0,
                   add_step_pct=5.0, multiplier=2.0, take_profit_pct=5.0,
                   max_adds=5, commission=0.00025, min_commission=5.0,
                   slippage=0.0005):
    us = any(c.isalpha() for c in (code or ""))
    lot = 1 if us else 100
    cash_now, shares, cost_total, adds, last_buy_price, entry_i = cash, 0, 0.0, 0, 0.0, -1
    equity = np.zeros(len(df))
    trades = []
    for i in range(len(df)):
        close = float(df["close"].iloc[i])
        if shares == 0:
            amount_target = first_amount
            fill = close * (1 + slippage)
            sh = int(amount_target / fill / lot) * lot
            if sh >= lot and cash_now >= sh * fill:
                fee = _fees(sh * fill, commission, min_commission)
                cash_now -= sh * fill + fee
                shares, cost_total, adds = sh, sh * fill + fee, 0
                last_buy_price, entry_i = fill, i
        else:
            avg = cost_total / shares
            if close >= avg * (1 + take_profit_pct / 100) and i > entry_i:
                fill = close * (1 - slippage)
                amount = shares * fill
                fee = _fees(amount, commission, min_commission, sell=True,
                            stamp_tax=0 if us else 0.0005)
                cash_now += amount - fee
                pnl = (amount - fee) - cost_total
                trades.append(Trade(df.index[entry_i], df.index[i], avg, fill,
                                    shares, pnl, pnl / cost_total * 100, i - entry_i))
                shares, cost_total = 0, 0.0
            elif close <= last_buy_price * (1 - add_step_pct / 100) and adds < max_adds:
                amount_target = first_amount * (multiplier ** (adds + 1))
                fill = close * (1 + slippage)
                sh = int(amount_target / fill / lot) * lot
                if sh >= lot and cash_now >= sh * fill:
                    fee = _fees(sh * fill, commission, min_commission)
                    cash_now -= sh * fill + fee
                    shares += sh
                    cost_total += sh * fill + fee
                    adds += 1
                    last_buy_price = fill
        equity[i] = cash_now + shares * close
    eq = pd.Series(equity, index=df.index, name="equity")
    return Result(eq, trades, compute_metrics(eq, trades, df))
