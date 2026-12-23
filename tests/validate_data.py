"""数据准确性交叉验证：东财 vs 腾讯（A股）、东财 vs Yahoo（美股）。

用法: python3 tests/validate_data.py
判定: 最近 20 个共同交易日收盘价相对误差 < 0.5%（复权口径差异容忍）为通过。
"""
import io
import json
import os
import sys
import time
import urllib.request

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from quant import data as qd


def _get_json(url):
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            return json.loads(urllib.request.urlopen(req, timeout=20).read())
        except Exception:
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))


def tencent_a(code: str) -> pd.Series:
    """腾讯行情前复权日K收盘价。"""
    prefix = "sh" if code.startswith(("6", "9", "5")) else "sz"
    url = (f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
           f"?param={prefix}{code},day,,,60,qfq")
    payload = _get_json(url)
    node = payload["data"][f"{prefix}{code}"]
    rows = node.get("qfqday") or node.get("day") or []
    s = pd.Series({pd.Timestamp(r[0]): float(r[2]) for r in rows})
    return s.sort_index()


def yahoo_us(symbol: str) -> pd.Series:
    """Yahoo Finance 复权收盘价（adjclose），与东财前复权口径接近。"""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           "?range=3mo&interval=1d&events=div,splits")
    payload = _get_json(url)
    result = payload["chart"]["result"][0]
    ts = pd.to_datetime(result["timestamp"], unit="s", utc=True).tz_convert("America/New_York")
    adj = result["indicators"]["adjclose"][0]["adjclose"]
    s = pd.Series(adj, index=ts.normalize().tz_localize(None)).dropna()
    return s.sort_index()


def compare(name: str, a: pd.Series, b: pd.Series, n: int = 20) -> bool:
    joined = pd.concat([a.rename("em"), b.rename("ref")], axis=1, join="inner").tail(n)
    if len(joined) < 5:
        print(f"{name}: 共同交易日不足 ({len(joined)})")
        return False
    err = (joined["em"] / joined["ref"] - 1).abs()
    ok = err.max() < 0.005
    print(f"{name}: {len(joined)} 日对比, 最大相对误差 {err.max()*100:.3f}%, "
          f"东财最新 {joined['em'].iloc[-1]:.2f} vs 参考 {joined['ref'].iloc[-1]:.2f} "
          f"-> {'通过' if ok else '不通过'}")
    return ok


def main():
    results = []
    for code in ["002031", "600519", "300750"]:
        em = qd.load(code, use_cache=False)["close"]
        time.sleep(1)
        results.append(compare(f"A股 {code} 东财vs腾讯", em, tencent_a(code)))
    for sym in ["AAPL", "NVDA", "BABA"]:
        em = qd.load(sym, use_cache=False)["close"]
        time.sleep(1)
        results.append(compare(f"美股 {sym} 东财vsYahoo", em, yahoo_us(sym)))
    print("全部通过" if all(results) else "有未通过项，见上")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
