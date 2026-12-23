"""行情数据：东方财富公开接口拉取 + 本地 CSV 缓存/导入。

东财 K 线接口（免 key）：
https://push2his.eastmoney.com/api/qt/stock/kline/get
secid: 沪市 1.代码，深市 0.代码；klt: 101 日 102 周 103 月 5/15/30/60 分钟；
fqt: 0 不复权 1 前复权 2 后复权。
"""
import json
import os
import time
import urllib.request

import pandas as pd

CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")

COLUMNS = ["open", "close", "high", "low", "volume", "amount", "turnover", "pct"]


def is_us(code: str) -> bool:
    return any(c.isalpha() for c in code.strip())


def secid(code: str) -> str:
    code = code.strip().upper()
    if is_us(code):
        return "105." + code  # 纳斯达克；纽交所股票 fetch 时自动回退 106
    return ("1." if code.startswith(("6", "9", "5")) else "0.") + code


def fetch_eastmoney(code: str, klt: int = 101, fqt: int = 1,
                    beg: str = "0", end: str = "20500101", timeout: int = 15) -> pd.DataFrame:
    url = ("https://push2his.eastmoney.com/api/qt/stock/kline/get"
           f"?secid={secid(code)}&klt={klt}&fqt={fqt}&beg={beg}&end={end}"
           "&fields1=f1,f2,f3,f4,f5,f6"
           "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61")
    payload = None
    for attempt in range(3):  # 东财偶发断连，重试
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    data = payload.get("data") or {}
    if not data.get("klines") and is_us(code) and secid(code).startswith("105."):
        # 纽交所上市（如 BABA）回退 106
        url2 = url.replace("secid=105.", "secid=106.")
        for attempt in range(3):
            try:
                req2 = urllib.request.Request(url2, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req2, timeout=timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                break
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(2 * (attempt + 1))
        data = payload.get("data") or {}
    klines = data.get("klines") or []
    if not klines:
        raise ValueError(f"东财无数据：{code}（检查代码/网络）")
    rows = []
    for line in klines:
        p = line.split(",")
        # 日期,开,收,高,低,量(手),额,振幅,涨跌幅,涨跌额,换手率
        rows.append([p[0], float(p[1]), float(p[2]), float(p[3]), float(p[4]),
                     float(p[5]) * (1 if is_us(code) else 100), float(p[6]), float(p[10]), float(p[8])])
    df = pd.DataFrame(rows, columns=["datetime"] + COLUMNS)
    df["datetime"] = pd.to_datetime(df["datetime"])
    df = df.set_index("datetime").sort_index()
    df.attrs["name"] = data.get("name", code)
    df.attrs["code"] = code
    return df


def load(code: str, klt: int = 101, fqt: int = 1, use_cache: bool = True) -> pd.DataFrame:
    """优先读缓存 CSV，没有或 use_cache=False 时联网拉并写缓存。"""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, f"{code}_{klt}_{fqt}.csv")
    if use_cache and os.path.exists(path):
        df = pd.read_csv(path, parse_dates=["datetime"]).set_index("datetime")
        df.attrs["code"] = code
        return df
    df = fetch_eastmoney(code, klt=klt, fqt=fqt)
    df.to_csv(path)
    return df


def load_csv(path: str) -> pd.DataFrame:
    """导入本地 CSV，兼容中文表头（日期/开盘/最高/最低/收盘/成交量）与英文表头。"""
    df = pd.read_csv(path, encoding="utf-8-sig")
    rename = {"日期": "datetime", "时间": "datetime", "开盘": "open", "最高": "high",
              "最低": "low", "收盘": "close", "成交量(股)": "volume",
              "成交量": "volume", "成交额(元)": "amount", "成交额": "amount",
              "换手率(%)": "turnover", "涨跌幅(%)": "pct"}
    df = df.rename(columns={c: rename.get(c, c) for c in df.columns})
    if "datetime" not in df.columns:
        raise ValueError("CSV 缺少日期列")
    df["datetime"] = pd.to_datetime(df["datetime"])
    df = df.set_index("datetime").sort_index()
    for col in ["open", "high", "low", "close", "volume"]:
        if col not in df.columns:
            raise ValueError(f"CSV 缺少 {col} 列")
        df[col] = df[col].astype(float)
    return df


def latest_price(code: str) -> tuple:
    """真实最新价：东财日K最后一根收盘（盘中为实时价）。返回 (价格, 名称, 日期)。"""
    df = fetch_eastmoney(code, klt=101, fqt=0)
    return float(df["close"].iloc[-1]), df.attrs.get("name", code), df.index[-1]
