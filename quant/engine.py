"""A股回测引擎：信号在收盘后产生，次日开盘成交（无未来函数）。

A股规则：
- T+1：当日买入次日才能卖（信号次日成交天然满足，引擎另做持仓日校验）。
- 100 股一手，向下取整。
- 涨停买不进、跌停卖不出（按涨跌幅近似：主板 10%，创业板/科创板 20%，北交所 30%）。
- 佣金默认万 2.5、最低 5 元；卖出印花税 0.05%（2023-08-28 起减半后税率）。
- 滑点按成交价比例计。
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd


def limit_pct(code: str) -> float:
    if code.startswith(("300", "301", "688", "689")):
        return 0.20
    if code.startswith(("4", "8", "9")):
        return 0.30
    return 0.10


@dataclass
class Trade:
    entry_date: pd.Timestamp
    exit_date: pd.Timestamp
    entry_price: float
    exit_price: float
    shares: int
    pnl: float
    ret_pct: float
    bars_held: int


@dataclass
class Result:
    equity: pd.Series
    trades: list = field(default_factory=list)
    metrics: dict = field(default_factory=dict)


def run_backtest(df: pd.DataFrame, buy_signal: pd.Series, sell_signal: pd.Series,
                 code: str = "", cash: float = 100_000.0,
                 commission: float = 0.00025, min_commission: float = 5.0,
                 stamp_tax: float = 0.0005, slippage: float = 0.001,
                 position_pct: float = 0.98) -> Result:
    """buy/sell_signal 为布尔 Series（收盘确认），次根开盘价成交。"""
    us = any(c.isalpha() for c in (code or ""))
    lim = 10.0 if us else (limit_pct(code) if code else 0.10)  # 美股无涨跌停
    lot = 1 if us else 100                                    # 美股 1 股起
    if us:
        stamp_tax = 0.0                                       # 美股无印花税
    buy = buy_signal.reindex(df.index).fillna(False).to_numpy(dtype=bool)
    sell = sell_signal.reindex(df.index).fillna(False).to_numpy(dtype=bool)
    opens = df["open"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    pcts = df["pct"].to_numpy(dtype=float) if "pct" in df.columns else np.full(len(df), np.nan)

    cash_now = cash
    shares = 0
    entry_i = -1
    entry_price = 0.0
    entry_cost = 0.0
    equity = np.zeros(len(df))
    trades = []

    for i in range(len(df)):
        # 用上一根的信号在本根开盘成交
        if i > 0:
            price = opens[i]
            day_pct = pcts[i] / 100 if not np.isnan(pcts[i]) else 0.0
            if shares == 0 and buy[i - 1] and day_pct < lim - 0.001:
                fill = price * (1 + slippage)
                budget = cash_now * position_pct
                lots = int(budget / fill / lot)
                if lots >= 1:
                    shares = lots * lot
                    amount = shares * fill
                    fee = max(amount * commission, min_commission)
                    cash_now -= amount + fee
                    entry_i, entry_price, entry_cost = i, fill, amount + fee
            elif shares > 0 and sell[i - 1] and i > entry_i and day_pct > -lim + 0.001:
                fill = price * (1 - slippage)
                amount = shares * fill
                fee = max(amount * commission, min_commission) + amount * stamp_tax
                cash_now += amount - fee
                pnl = (amount - fee) - entry_cost
                trades.append(Trade(df.index[entry_i], df.index[i], entry_price, fill,
                                    shares, pnl, pnl / entry_cost * 100, i - entry_i))
                shares = 0
        equity[i] = cash_now + shares * closes[i]

    # 期末未平仓按最后收盘价计入净值，不强制平仓
    eq = pd.Series(equity, index=df.index, name="equity")
    return Result(eq, trades, compute_metrics(eq, trades, df))


def compute_metrics(eq: pd.Series, trades: list, df: pd.DataFrame) -> dict:
    total_ret = eq.iloc[-1] / eq.iloc[0] - 1
    days = max((eq.index[-1] - eq.index[0]).days, 1)
    annual = (1 + total_ret) ** (365 / days) - 1 if total_ret > -1 else -1
    peak = eq.cummax()
    max_dd = ((eq - peak) / peak).min()
    daily_ret = eq.pct_change().dropna()
    sharpe = (daily_ret.mean() / daily_ret.std() * np.sqrt(252)
              if daily_ret.std() > 0 else 0.0)
    wins = [t for t in trades if t.pnl > 0]
    gross_win = sum(t.pnl for t in wins)
    gross_loss = -sum(t.pnl for t in trades if t.pnl <= 0)
    bh = df["close"].iloc[-1] / df["close"].iloc[0] - 1
    return {
        "总收益率%": round(total_ret * 100, 2),
        "年化收益%": round(annual * 100, 2),
        "最大回撤%": round(max_dd * 100, 2),
        "夏普比率": round(float(sharpe), 2),
        "交易次数": len(trades),
        "胜率%": round(len(wins) / len(trades) * 100, 1) if trades else 0,
        "盈亏比": round(gross_win / gross_loss, 2) if gross_loss > 0 else float("inf"),
        "平均持仓天数": round(np.mean([t.bars_held for t in trades]), 1) if trades else 0,
        "买入持有%": round(bh * 100, 2),
        "期末净值": round(float(eq.iloc[-1]), 2),
    }
