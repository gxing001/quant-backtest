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
KDJ金叉、唐奇安突破、趋势+RSI回调、MACD+RSI+布林+KDJ共振、ICT扫单反转。

## ICT 工具箱（v0.5，quant/ict.py）
ICT（Inner Circle Trader）的机构订单流概念，纯 pandas/numpy 实现：
- **FVG 公允价值缺口**：三根 K 线缺口，看涨/看跌，标记回踩与完全回补。
- **订单块 Order Block**：位移（大实体 + 突破结构）前最后一根反向 K 线区间，
  标记回踩与失效。
- **市场结构 BOS/MSS**：基于摆动高低点（默认左右各 5 根确认），
  顺势突破 = BOS，逆势突破 = MSS（结构反转）。
- **流动性**：摆动高 = BSL、摆动低 = SSL，等高 EQH / 等低 EQL（容差可调），
  刺破后收回 = 扫单 sweep。
- **溢价/折价**：最近摆动区间 50% 均衡线，线上溢价区、线下折价区。
- 无未来函数：摆动点要等右侧 K 线走完才确认，信号只用已确认结构
  （细节见 quant/ict.py 文件头注释）。

用法：顶部「指标 ▾」菜单底部有 ICT 五个开关（FVG缺口 / 订单块 /
结构BOS/MSS / 流动性EQH/EQL / 均衡线），勾选后在主图绘制；
看涨红系、看跌青绿，已回补/失效的区间画淡。策略下拉选「ICT扫单反转」
可回测示例策略：扫 SSL 流动性 → MSS 向上 → 回踩看涨 FVG/订单块入场，
止损放扫单低点下，止盈固定盈亏比或对侧流动性，参数可调。

局限：ICT 原生是外汇/加密日内体系（Killzone 时段、分钟级结构），
A股 T+1 不能日内进出、还有涨跌停，日线套用触发稀少且信号滞后
（摆动确认本身慢 5 根）。002031 全历史日线实测该策略仅 6 笔交易、
总收益为负——当结构观察工具用，别当盈利系统。分钟周期（5/15/30）
更接近 ICT 原生场景，但 T+1 约束仍在。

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
