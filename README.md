# A股量化回测（图形界面）

Python + Tkinter 桌面程序，内置 TradingView 风格指标与 8 个策略。

## 运行
```bash
pip install pandas numpy matplotlib
python3 app.py
```
Windows 自带 Tkinter；Linux 若缺：`sudo apt install python3-tk`。

## 用法
1. 输入股票代码（如 002031），选周期，点「联网拉取行情」（东方财富接口，前复权，自动缓存到 data/）。
   也可「导入本地CSV」，兼容中文表头（日期/开盘/最高/最低/收盘/成交量）。
2. 选策略，调参数（参数框随策略自动生成）。
3. 设初始资金/佣金/滑点，点「运行回测」。
4. 看 K 线买卖点、指标副图、净值曲线、指标汇总和交易明细表；可导出交易记录 CSV。

## 内置策略
均线金叉（EMA/SMA）、MACD金叉、RSI超卖反弹、布林带回归、Supertrend趋势、
KDJ金叉、唐奇安突破、趋势+RSI回调。

## 指标（quant/indicators.py，Pine 语义对齐）
EMA、SMA、MACD、RSI（Wilder）、ATR、布林带（总体标准差）、Supertrend、
KDJ、VWAP、crossover/crossunder。写新策略直接 import 用。

## 回测规则（quant/engine.py）
- 信号收盘确认，次日开盘成交，无未来函数。
- T+1、100 股一手、涨停买不进/跌停卖不出（主板10%/创业板科创板20%/北交所30%）。
- 佣金默认万2.5最低5元，卖出印花税0.05%，滑点默认0.1%。

## 加新策略
在 quant/strategies.py 写函数 `f(df, params) -> (buy, sell, overlays, subplots)`，
注册进 STRATEGIES 字典，界面自动出现。

## 注意
- 回测结果不代表未来收益；单票全仓策略回撤通常很大，先看最大回撤再看收益。
- 图表只画最近 400 根 K 线，回测用全量数据。

## TradingView 风格功能（v0.3）
- 顶部工具栏：图表类型（蜡烛/Heikin Ashi/折线/面积）、对数坐标、指标菜单、
  画线（趋势线/水平线/矩形/斐波那契）、K线回放、价格提醒。
- 自选股列表双击加载；鼠标移动显示 OHLCV 读数；红涨绿跌。
- 成交量副图、成交均价线、现价虚线默认开启。
- 数据可自定义：代码（A股数字/美股字母如 AAPL）、周期、复权、起止日期；
  也可导入本地 CSV。
- 数据验证：`python3 tests/validate_data.py`（A股东财vs腾讯、美股东财vs Yahoo）。
- 版本记录见 CHANGELOG.md，计划见 ROADMAP.md。
