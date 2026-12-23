"""模拟账户（模拟仓）：虚拟资金买卖、持仓成本、盈亏，JSON 持久化。"""
import json
import os
from datetime import datetime

DEFAULT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "data", "paper_account.json")


class PaperAccount:
    def __init__(self, path: str = DEFAULT_PATH, initial_cash: float = 100_000.0):
        self.path = path
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                state = json.load(f)
            self.cash = state["cash"]
            self.positions = state["positions"]   # code -> {shares, avg_cost, name}
            self.trades = state["trades"]
            self.initial_cash = state.get("initial_cash", initial_cash)
        else:
            self.cash = initial_cash
            self.initial_cash = initial_cash
            self.positions = {}
            self.trades = []
            self.save()

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"cash": self.cash, "positions": self.positions,
                       "trades": self.trades, "initial_cash": self.initial_cash},
                      f, ensure_ascii=False, indent=2)

    def reset(self, initial_cash: float = 100_000.0):
        self.cash = self.initial_cash = initial_cash
        self.positions, self.trades = {}, []
        self.save()

    @staticmethod
    def _is_us(code):
        return any(c.isalpha() for c in code)

    def buy(self, code: str, name: str, price: float, shares: int,
            commission: float = 0.00025, min_commission: float = 5.0) -> str:
        lot = 1 if self._is_us(code) else 100
        shares = int(shares / lot) * lot
        if shares < lot:
            return f"股数不足一手（{lot}股）"
        amount = shares * price
        fee = max(amount * commission, min_commission)
        if amount + fee > self.cash:
            return f"资金不足：需 {amount + fee:,.0f}，可用 {self.cash:,.0f}"
        self.cash -= amount + fee
        pos = self.positions.get(code, {"shares": 0, "avg_cost": 0.0, "name": name})
        total_cost = pos["avg_cost"] * pos["shares"] + amount + fee
        pos["shares"] += shares
        pos["avg_cost"] = total_cost / pos["shares"]
        pos["name"] = name or pos["name"]
        self.positions[code] = pos
        self.trades.append(self._record("买入", code, price, shares, fee))
        self.save()
        return f"模拟买入 {code} {shares}股 @ {price:.2f}，手续费 {fee:.2f}"

    def sell(self, code: str, price: float, shares: int,
             commission: float = 0.00025, min_commission: float = 5.0,
             stamp_tax: float = 0.0005) -> str:
        pos = self.positions.get(code)
        if not pos or pos["shares"] == 0:
            return f"无 {code} 持仓"
        shares = min(shares, pos["shares"])
        amount = shares * price
        fee = max(amount * commission, min_commission)
        if not self._is_us(code):
            fee += amount * stamp_tax
        pnl = amount - fee - pos["avg_cost"] * shares
        self.cash += amount - fee
        pos["shares"] -= shares
        if pos["shares"] == 0:
            del self.positions[code]
        self.trades.append(self._record("卖出", code, price, shares, fee, pnl))
        self.save()
        return f"模拟卖出 {code} {shares}股 @ {price:.2f}，盈亏 {pnl:+,.0f}"

    def _record(self, side, code, price, shares, fee, pnl=None):
        return {"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "side": side, "code": code, "price": round(price, 3),
                "shares": shares, "fee": round(fee, 2),
                "pnl": round(pnl, 2) if pnl is not None else None}

    def summary(self, prices: dict) -> dict:
        """prices: code -> 最新价。返回总资产/盈亏/持仓明细。"""
        rows, market_value = [], 0.0
        for code, pos in self.positions.items():
            price = prices.get(code, pos["avg_cost"])
            value = price * pos["shares"]
            market_value += value
            pnl = value - pos["avg_cost"] * pos["shares"]
            rows.append({"code": code, "name": pos["name"], "shares": pos["shares"],
                         "avg_cost": round(pos["avg_cost"], 3), "price": price,
                         "value": round(value, 2), "pnl": round(pnl, 2),
                         "pnl_pct": round(pnl / (pos["avg_cost"] * pos["shares"]) * 100, 2)
                         if pos["shares"] else 0})
        total = self.cash + market_value
        return {"cash": round(self.cash, 2), "market_value": round(market_value, 2),
                "total": round(total, 2),
                "total_pnl": round(total - self.initial_cash, 2),
                "total_pnl_pct": round((total / self.initial_cash - 1) * 100, 2),
                "positions": rows}
