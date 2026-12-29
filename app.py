#!/usr/bin/env python3
"""A股量化回测图形界面。

运行: python3 app.py
依赖: pandas, numpy, matplotlib（pip install pandas numpy matplotlib）
"""
import os
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import matplotlib
matplotlib.use("TkAgg")
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.collections import LineCollection
from matplotlib.patches import Rectangle

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from quant import data as qdata
from quant.engine import run_backtest
from quant.strategies import SPECIAL_STRATEGIES, STRATEGIES
from quant.grid import run_grid, run_martingale
from quant.paper import PaperAccount
from quant import ict
from quant.tv import INDICATORS, FIB_LEVELS, heikin_ashi

# ICT 工具箱子项（形状绘制，不走 INDICATORS 线条注册表）
ICT_ITEMS = ["ICT-FVG缺口", "ICT-订单块", "ICT-结构BOS/MSS", "ICT-流动性EQH/EQL", "ICT-均衡线"]
ICT_BULL, ICT_BEAR = "#f23645", "#089981"   # 看涨红系 / 看跌青绿（TV 配色）

# ---- TradingView 深色主题 ----
TV_BG = "#131722"        # 窗口/图表背景
TV_PANEL = "#1e222d"     # 面板/工具栏背景
TV_BORDER = "#2a2e39"    # 边框/分隔线
TV_TEXT = "#d1d4dc"      # 主文字
TV_MUTED = "#787b86"     # 次级文字
TV_BLUE = "#2962ff"      # 强调蓝
TV_HOVER = "#2a2e39"     # 按钮 hover
TV_GRID = "#1e222d"      # 图表网格
TV_LINES = ["#ff9800", "#ab47bc", "#00bcd4", "#2962ff", "#f23645",
            "#089981", "#ffeb3b", "#e91e63"]  # 均线/指标线 TV 常用色轮换

# 中文字体
for f in fm.findSystemFonts():
    if any(k in f for k in ("NotoSansCJK", "NotoSerifCJK", "wqy", "SimHei", "msyh")):
        plt.rcParams["font.family"] = fm.FontProperties(fname=f).get_name()
        break
plt.rcParams["axes.unicode_minus"] = False

UP, DOWN = "#f23645", "#089981"  # TV 红涨绿跌


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("A股量化回测")
        self.geometry("1280x820")
        self.df = None
        self.param_vars = {}
        self.chart_type = tk.StringVar(value="蜡烛图")
        self.log_scale = tk.BooleanVar(value=False)
        self.active_indicators = {"成交量", "成交均价"}
        self.indicator_vars = {}
        self.ict_vars = {}
        self.draw_tool = tk.StringVar(value="无")
        self.drawings = []          # (类型, x1, y1, x2, y2)
        self._draw_start = None
        self.replay_idx = None      # None=全量；否则只显示到该根
        self.alerts = []            # (代码, 价格, 方向)
        self.watchlist = ["002031", "600519", "000001", "300750", "688981"]
        self._last_draw = None
        self._apply_theme()
        self._build_ui()
        self._on_strategy_change()

    # ---------- TradingView 深色主题 ----------
    def _apply_theme(self):
        self.configure(background=TV_BG)
        self.option_add("*Menu.background", TV_PANEL)
        self.option_add("*Menu.foreground", TV_TEXT)
        self.option_add("*Menu.activeBackground", TV_BLUE)
        self.option_add("*Menu.activeForeground", "#ffffff")
        self.option_add("*Menu.selectColor", TV_BLUE)
        st = ttk.Style(self)
        st.theme_use("clam")  # clam 才允许完整改色
        st.configure(".", background=TV_BG, foreground=TV_TEXT,
                     fieldbackground=TV_PANEL, bordercolor=TV_BORDER,
                     lightcolor=TV_BORDER, darkcolor=TV_BORDER,
                     troughcolor=TV_PANEL, selectbackground=TV_BLUE,
                     selectforeground="#ffffff", insertcolor=TV_TEXT,
                     font=("", 10))
        st.configure("TFrame", background=TV_BG)
        st.configure("Toolbar.TFrame", background=TV_PANEL)
        st.configure("Panel.TFrame", background=TV_PANEL)
        st.configure("TLabel", background=TV_PANEL, foreground=TV_TEXT)
        st.configure("Toolbar.TLabel", background=TV_PANEL, foreground=TV_MUTED)
        st.configure("Muted.TLabel", background=TV_PANEL, foreground=TV_MUTED)
        st.configure("Panel.TLabel", background=TV_PANEL, foreground=TV_TEXT)
        st.configure("TButton", background=TV_PANEL, foreground=TV_TEXT,
                     bordercolor=TV_BORDER, padding=(8, 4), relief="flat")
        st.map("TButton", background=[("active", TV_HOVER), ("pressed", TV_BLUE)],
               foreground=[("active", "#ffffff"), ("pressed", "#ffffff")])
        st.configure("Accent.TButton", background=TV_BLUE, foreground="#ffffff",
                     bordercolor=TV_BLUE, padding=(8, 6), relief="flat",
                     font=("", 10, "bold"))
        st.map("Accent.TButton", background=[("active", "#1e53e5"), ("pressed", "#1848c8")],
               foreground=[("active", "#ffffff")])
        st.configure("TMenubutton", background=TV_PANEL, foreground=TV_TEXT,
                     bordercolor=TV_BORDER, padding=(8, 4), relief="flat",
                     arrowcolor=TV_MUTED)
        st.map("TMenubutton", background=[("active", TV_HOVER)],
               foreground=[("active", "#ffffff")])
        st.configure("TCheckbutton", background=TV_PANEL, foreground=TV_TEXT,
                     indicatorbackground=TV_PANEL, indicatorforeground="#ffffff")
        st.map("TCheckbutton", background=[("active", TV_PANEL)],
               foreground=[("active", "#ffffff")],
               indicatorbackground=[("selected", TV_BLUE)])
        st.configure("TEntry", fieldbackground=TV_PANEL, foreground=TV_TEXT,
                     bordercolor=TV_BORDER, insertcolor=TV_TEXT, padding=4)
        st.map("TEntry", bordercolor=[("focus", TV_BLUE)])
        st.configure("TCombobox", fieldbackground=TV_PANEL, foreground=TV_TEXT,
                     background=TV_PANEL, bordercolor=TV_BORDER,
                     arrowcolor=TV_MUTED, padding=4,
                     selectbackground=TV_PANEL, selectforeground=TV_TEXT)
        st.map("TCombobox", fieldbackground=[("readonly", TV_PANEL)],
               foreground=[("readonly", TV_TEXT)],
               background=[("active", TV_HOVER)],
               bordercolor=[("focus", TV_BLUE)])
        st.configure("TSpinbox", fieldbackground=TV_PANEL, foreground=TV_TEXT,
                     background=TV_PANEL, bordercolor=TV_BORDER,
                     arrowcolor=TV_MUTED, insertcolor=TV_TEXT, padding=4)
        st.map("TSpinbox", background=[("active", TV_HOVER)],
               bordercolor=[("focus", TV_BLUE)])
        st.configure("TSeparator", background=TV_BORDER)
        st.configure("Treeview", background=TV_BG, foreground=TV_TEXT,
                     fieldbackground=TV_BG, bordercolor=TV_BORDER,
                     rowheight=24)
        st.map("Treeview", background=[("selected", TV_BLUE)],
               foreground=[("selected", "#ffffff")])
        st.configure("Treeview.Heading", background=TV_PANEL,
                     foreground=TV_MUTED, bordercolor=TV_BORDER,
                     relief="flat", padding=4)
        st.map("Treeview.Heading", background=[("active", TV_HOVER)],
               foreground=[("active", TV_TEXT)])
        st.configure("TScrollbar", background=TV_PANEL, troughcolor=TV_BG,
                     bordercolor=TV_BORDER, arrowcolor=TV_MUTED)

    @staticmethod
    def _dark_listbox(lb):
        lb.configure(background=TV_PANEL, foreground=TV_TEXT,
                     selectbackground=TV_BLUE, selectforeground="#ffffff",
                     highlightbackground=TV_BORDER, highlightcolor=TV_BLUE,
                     borderwidth=1, relief="flat", activestyle="none")
        return lb

    # ---------- 界面 ----------
    def _build_ui(self):
        # ---- TradingView 风格顶部工具栏 ----
        bar = ttk.Frame(self, padding=6, style="Toolbar.TFrame")
        bar.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(bar, text="图表:", style="Toolbar.TLabel").pack(side=tk.LEFT)
        cb = ttk.Combobox(bar, textvariable=self.chart_type, width=10, state="readonly",
                          values=["蜡烛图", "Heikin Ashi", "折线图", "面积图"])
        cb.pack(side=tk.LEFT, padx=2)
        cb.bind("<<ComboboxSelected>>", lambda e: self.redraw())
        ttk.Checkbutton(bar, text="对数坐标", variable=self.log_scale,
                        command=self.redraw).pack(side=tk.LEFT, padx=4)
        ind_btn = ttk.Menubutton(bar, text="指标 ▾")
        ind_menu = tk.Menu(ind_btn, tearoff=0)
        for name in INDICATORS:
            var = tk.BooleanVar(value=name in ("成交量", "成交均价"))
            self.indicator_vars[name] = var
            ind_menu.add_checkbutton(label=name, variable=var,
                                     command=lambda n=name: self._toggle_indicator(n))
        ind_menu.add_separator()
        for name in ICT_ITEMS:
            var = tk.BooleanVar(value=False)
            self.ict_vars[name] = var
            ind_menu.add_checkbutton(label=name, variable=var,
                                     command=self.redraw)
        ind_btn["menu"] = ind_menu
        ind_btn.pack(side=tk.LEFT, padx=4)
        ttk.Label(bar, text="画线:", style="Toolbar.TLabel").pack(side=tk.LEFT, padx=(8, 0))
        ttk.Combobox(bar, textvariable=self.draw_tool, width=10, state="readonly",
                     values=["无", "趋势线", "水平线", "矩形", "斐波那契"]).pack(side=tk.LEFT, padx=2)
        ttk.Button(bar, text="清除画线", command=self._clear_drawings).pack(side=tk.LEFT, padx=2)
        ttk.Label(bar, text="回放:", style="Toolbar.TLabel").pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(bar, text="⏮", width=3, command=lambda: self._replay(-50)).pack(side=tk.LEFT)
        ttk.Button(bar, text="◀", width=3, command=lambda: self._replay(-1)).pack(side=tk.LEFT)
        ttk.Button(bar, text="▶", width=3, command=lambda: self._replay(1)).pack(side=tk.LEFT)
        ttk.Button(bar, text="⏭", width=3, command=lambda: self._replay(None)).pack(side=tk.LEFT)
        ttk.Button(bar, text="价格提醒", command=self._add_alert).pack(side=tk.LEFT, padx=6)
        self.legend = ttk.Label(bar, text="", font=("", 9), style="Toolbar.TLabel")
        self.legend.pack(side=tk.RIGHT, padx=6)

        left = ttk.Frame(self, padding=8, style="Panel.TFrame")
        left.pack(side=tk.LEFT, fill=tk.Y)
        right = ttk.Frame(self)
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        ttk.Label(left, text="自选股（双击加载）", font=("", 11, "bold"), style="Panel.TLabel").pack(anchor="w")
        self.watch_box = self._dark_listbox(tk.Listbox(left, height=5))
        for c in self.watchlist:
            self.watch_box.insert(tk.END, c)
        self.watch_box.pack(fill=tk.X, pady=2)
        self.watch_box.bind("<Double-Button-1>", self._watch_pick)
        wrow = ttk.Frame(left, style="Panel.TFrame")
        wrow.pack(fill=tk.X)
        ttk.Button(wrow, text="加入自选", command=self._watch_add).pack(side=tk.LEFT, expand=True, fill=tk.X)
        ttk.Button(wrow, text="移出", command=self._watch_del).pack(side=tk.LEFT, expand=True, fill=tk.X)
        ttk.Separator(left).pack(fill=tk.X, pady=6)
        ttk.Label(left, text="股票代码", font=("", 11, "bold"), style="Panel.TLabel").pack(anchor="w")
        row = ttk.Frame(left, style="Panel.TFrame")
        row.pack(fill=tk.X, pady=2)
        self.code_var = tk.StringVar(value="002031")
        ttk.Entry(row, textvariable=self.code_var, width=12).pack(side=tk.LEFT)
        self.klt_var = tk.StringVar(value="日K")
        ttk.Combobox(row, textvariable=self.klt_var, width=7, state="readonly",
                     values=["日K", "周K", "月K", "60分钟", "30分钟", "15分钟", "5分钟"]).pack(side=tk.LEFT, padx=4)
        frow = ttk.Frame(left, style="Panel.TFrame")
        frow.pack(fill=tk.X, pady=2)
        ttk.Label(frow, text="复权").pack(side=tk.LEFT)
        self.fqt_var = tk.StringVar(value="前复权")
        ttk.Combobox(frow, textvariable=self.fqt_var, width=8, state="readonly",
                     values=["前复权", "不复权", "后复权"]).pack(side=tk.LEFT, padx=4)
        drow = ttk.Frame(left, style="Panel.TFrame")
        drow.pack(fill=tk.X, pady=2)
        ttk.Label(drow, text="区间").pack(side=tk.LEFT)
        self.beg_var = tk.StringVar(value="")
        self.end_var = tk.StringVar(value="")
        ttk.Entry(drow, textvariable=self.beg_var, width=11).pack(side=tk.LEFT, padx=2)
        ttk.Label(drow, text="~").pack(side=tk.LEFT)
        ttk.Entry(drow, textvariable=self.end_var, width=11).pack(side=tk.LEFT, padx=2)
        ttk.Label(left, text="日期格式 2024-01-01，留空=全部", style="Muted.TLabel").pack(anchor="w")
        ttk.Button(left, text="联网拉取行情", command=self.fetch_data).pack(fill=tk.X, pady=2)
        ttk.Button(left, text="导入本地CSV", command=self.import_csv).pack(fill=tk.X, pady=2)
        self.data_label = ttk.Label(left, text="未加载数据", style="Muted.TLabel", wraplength=210)
        self.data_label.pack(anchor="w", pady=4)

        ttk.Separator(left).pack(fill=tk.X, pady=6)
        ttk.Label(left, text="策略", font=("", 11, "bold"), style="Panel.TLabel").pack(anchor="w")
        self.strategy_var = tk.StringVar(value="均线金叉")
        cb = ttk.Combobox(left, textvariable=self.strategy_var, state="readonly",
                          values=list(STRATEGIES.keys()) + list(SPECIAL_STRATEGIES.keys()))
        cb.pack(fill=tk.X, pady=2)
        cb.bind("<<ComboboxSelected>>", lambda e: self._on_strategy_change())
        self.param_frame = ttk.Frame(left, style="Panel.TFrame")
        self.param_frame.pack(fill=tk.X)

        ttk.Separator(left).pack(fill=tk.X, pady=6)
        ttk.Label(left, text="回测设置", font=("", 11, "bold"), style="Panel.TLabel").pack(anchor="w")
        self.cash_var = tk.StringVar(value="100000")
        self.comm_var = tk.StringVar(value="0.025")
        self.slip_var = tk.StringVar(value="0.1")
        for label, var, unit in [("初始资金", self.cash_var, "元"),
                                 ("佣金率", self.comm_var, "%"),
                                 ("滑点", self.slip_var, "%")]:
            r = ttk.Frame(left, style="Panel.TFrame")
            r.pack(fill=tk.X, pady=1)
            ttk.Label(r, text=label, width=9).pack(side=tk.LEFT)
            ttk.Entry(r, textvariable=var, width=10).pack(side=tk.LEFT)
            ttk.Label(r, text=unit).pack(side=tk.LEFT)
        ttk.Button(left, text="▶ 运行回测", command=self.run, style="Accent.TButton").pack(fill=tk.X, pady=8)
        ttk.Button(left, text="导出交易记录CSV", command=self.export_trades).pack(fill=tk.X, pady=2)
        ttk.Button(left, text="💰 模拟账户（真实行情）", command=self.open_paper).pack(fill=tk.X, pady=2)
        self.status = ttk.Label(left, text="", style="Muted.TLabel", wraplength=210)
        self.status.pack(anchor="w", pady=4)

        self.fig = plt.Figure(figsize=(9, 5.2), dpi=100, facecolor=TV_BG)
        self.canvas = FigureCanvasTkAgg(self.fig, master=right)
        self.canvas.get_tk_widget().configure(background=TV_BG, highlightbackground=TV_BORDER)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        nav = NavigationToolbar2Tk(self.canvas, right)
        nav.configure(background=TV_PANEL)
        for w in nav.winfo_children():
            try:
                w.configure(background=TV_PANEL)
            except tk.TclError:
                pass
        nav.update()
        self.canvas.mpl_connect("motion_notify_event", self._on_mouse_move)
        self.canvas.mpl_connect("button_press_event", self._on_mouse_press)
        self.canvas.mpl_connect("button_release_event", self._on_mouse_release)

        bottom = ttk.Frame(right, style="Panel.TFrame")
        bottom.pack(fill=tk.X)
        self.metrics_label = ttk.Label(bottom, text="运行回测后显示指标", font=("", 10), padding=6, style="Panel.TLabel")
        self.metrics_label.pack(anchor="w")
        cols = ("买入日", "卖出日", "买入价", "卖出价", "股数", "盈亏", "收益率%", "持有天数")
        self.tree = ttk.Treeview(right, columns=cols, show="headings", height=7)
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=105, anchor="center")
        self.tree.pack(fill=tk.X)
        self.tree.tag_configure("profit", foreground=UP)
        self.tree.tag_configure("loss", foreground=DOWN)
        self.last_result = None

    def _on_strategy_change(self):
        for w in self.param_frame.winfo_children():
            w.destroy()
        self.param_vars = {}
        name = self.strategy_var.get()
        _, params = (SPECIAL_STRATEGIES[name] if name in SPECIAL_STRATEGIES
                     else STRATEGIES[name])
        for name, spec in params.items():
            r = ttk.Frame(self.param_frame, style="Panel.TFrame")
            r.pack(fill=tk.X, pady=1)
            ttk.Label(r, text=name, width=13).pack(side=tk.LEFT)
            default = spec[0]
            var = tk.StringVar(value=str(default))
            self.param_vars[name] = (var, spec)
            if isinstance(spec[1], list):
                ttk.Combobox(r, textvariable=var, width=10, state="readonly",
                             values=[str(v) for v in spec[1]]).pack(side=tk.LEFT)
            else:
                ttk.Spinbox(r, textvariable=var, width=10,
                            from_=spec[1], to=spec[2], increment=spec[3]).pack(side=tk.LEFT)

    def _params(self):
        out = {}
        for name, (var, spec) in self.param_vars.items():
            raw = var.get()
            default = spec[0]
            if isinstance(default, bool):
                out[name] = raw == "True"
            elif isinstance(default, int):
                out[name] = int(float(raw))
            elif isinstance(default, float):
                out[name] = float(raw)
            else:
                out[name] = raw
        return out

    # ---------- 数据 ----------
    def fetch_data(self):
        code = self.code_var.get().strip()
        klt = {"日K": 101, "周K": 102, "月K": 103, "60分钟": 60,
               "30分钟": 30, "15分钟": 15, "5分钟": 5}[self.klt_var.get()]
        self.status.config(text=f"拉取 {code} 行情中…")

        def work():
            try:
                fqt = {"前复权": 1, "不复权": 0, "后复权": 2}[self.fqt_var.get()]
                df = qdata.load(code, klt=klt, fqt=fqt, use_cache=False)
                beg, end = self.beg_var.get().strip(), self.end_var.get().strip()
                if beg:
                    df = df[df.index >= beg]
                if end:
                    df = df[df.index <= end]
                self.after(0, lambda: self._set_data(df, code))
            except Exception as e:
                self.after(0, lambda: self.status.config(text=f"拉取失败：{e}"))
        threading.Thread(target=work, daemon=True).start()

    def import_csv(self):
        path = filedialog.askopenfilename(filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            df = qdata.load_csv(path)
            self._set_data(df, self.code_var.get().strip())
        except Exception as e:
            messagebox.showerror("导入失败", str(e))

    def _set_data(self, df, code):
        self.df = df
        self.code = code
        name = df.attrs.get("name", "")
        self.data_label.config(
            text=f"{code} {name}\n{len(df)} 根K线\n{df.index[0].date()} ~ {df.index[-1].date()}")
        self.status.config(text="数据已加载，可运行回测")
        self._check_alerts()
        self._draw(df, {}, {}, None)

    # ---------- 回测 ----------
    def run(self):
        if self.df is None:
            messagebox.showwarning("无数据", "先联网拉取行情或导入 CSV")
            return
        name = self.strategy_var.get()
        try:
            common = dict(code=getattr(self, "code", ""),
                          cash=float(self.cash_var.get()),
                          commission=float(self.comm_var.get()) / 100,
                          slippage=float(self.slip_var.get()) / 100)
            if name in SPECIAL_STRATEGIES:
                kind, _ = SPECIAL_STRATEGIES[name]
                p = self._params()
                if kind == "grid":
                    result = run_grid(self.df, step_pct=p["网格步长%"],
                                      shares_per_grid=p["每格股数"],
                                      max_position_pct=p["最大仓位%"], **common)
                else:
                    result = run_martingale(self.df, first_amount=p["首仓金额"],
                                            add_step_pct=p["加仓跌幅%"],
                                            multiplier=p["加仓倍数"],
                                            take_profit_pct=p["止盈%"],
                                            max_adds=p["最大加仓次数"], **common)
                overlays, subplots = {}, {}
            else:
                func, _ = STRATEGIES[name]
                buy, sell, overlays, subplots = func(self.df, self._params())
                result = run_backtest(self.df, buy, sell, **common)
        except Exception as e:
            messagebox.showerror("回测失败", str(e))
            return
        self.last_result = result
        m = result.metrics
        self.metrics_label.config(text="  ".join(f"{k}: {v}" for k, v in m.items()))
        for item in self.tree.get_children():
            self.tree.delete(item)
        for t in result.trades:
            self.tree.insert("", "end", tags=("profit" if t.pnl >= 0 else "loss",),
                             values=(
                str(t.entry_date.date()), str(t.exit_date.date()),
                f"{t.entry_price:.2f}", f"{t.exit_price:.2f}", t.shares,
                f"{t.pnl:+.0f}", f"{t.ret_pct:+.2f}", t.bars_held))
        self._draw(self.df, overlays, subplots, result)
        self.status.config(text=f"回测完成：{len(result.trades)} 笔交易")

    def export_trades(self):
        if not self.last_result or not self.last_result.trades:
            messagebox.showwarning("无交易", "先运行回测")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv",
                                            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        pd.DataFrame([{
            "买入日": t.entry_date, "卖出日": t.exit_date, "买入价": t.entry_price,
            "卖出价": t.exit_price, "股数": t.shares, "盈亏": round(t.pnl, 2),
            "收益率%": round(t.ret_pct, 2), "持有天数": t.bars_held,
        } for t in self.last_result.trades]).to_csv(path, index=False, encoding="utf-8-sig")
        self.status.config(text=f"已导出 {path}")



    # ---------- 模拟账户 ----------
    def open_paper(self):
        if getattr(self, "paper_win", None) is not None and self.paper_win.winfo_exists():
            self.paper_win.lift()
            return
        self.paper = PaperAccount()
        win = tk.Toplevel(self)
        self.paper_win = win
        win.title("模拟账户（虚拟资金 · 真实行情）")
        win.geometry("760x560")
        win.configure(background=TV_BG)
        self.paper_summary = ttk.Label(win, text="", font=("", 11, "bold"), padding=8)
        self.paper_summary.pack(anchor="w")
        row = ttk.Frame(win, padding=4)
        row.pack(fill=tk.X)
        ttk.Label(row, text="代码").pack(side=tk.LEFT)
        self.paper_code = tk.StringVar(value=self.code_var.get())
        ttk.Entry(row, textvariable=self.paper_code, width=12).pack(side=tk.LEFT, padx=2)
        ttk.Label(row, text="股数").pack(side=tk.LEFT)
        self.paper_shares = tk.StringVar(value="1000")
        ttk.Entry(row, textvariable=self.paper_shares, width=10).pack(side=tk.LEFT, padx=2)
        ttk.Button(row, text="模拟买入", command=lambda: self._paper_trade(True)).pack(side=tk.LEFT, padx=2)
        ttk.Button(row, text="模拟卖出", command=lambda: self._paper_trade(False)).pack(side=tk.LEFT, padx=2)
        ttk.Button(row, text="刷新行情", command=self._paper_refresh).pack(side=tk.LEFT, padx=2)
        ttk.Button(row, text="重置账户", command=self._paper_reset).pack(side=tk.LEFT, padx=2)
        cols = ("代码", "名称", "持仓", "成本价", "现价", "市值", "盈亏", "盈亏%")
        self.paper_tree = ttk.Treeview(win, columns=cols, show="headings", height=8)
        for c in cols:
            self.paper_tree.heading(c, text=c)
            self.paper_tree.column(c, width=90, anchor="center")
        self.paper_tree.pack(fill=tk.X, padx=4)
        self.paper_tree.tag_configure("profit", foreground=UP)
        self.paper_tree.tag_configure("loss", foreground=DOWN)
        ttk.Label(win, text="成交记录", font=("", 10, "bold"), padding=4).pack(anchor="w")
        self.paper_log = self._dark_listbox(tk.Listbox(win, height=10))
        self.paper_log.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self._paper_refresh()

    def _paper_prices(self):
        prices = {}
        for code in self.paper.positions:
            try:
                prices[code] = qdata.latest_price(code)[0]
            except Exception:
                pass
        return prices

    def _paper_refresh(self):
        def work():
            prices = self._paper_prices()
            self.after(0, lambda: self._paper_render(prices))
        threading.Thread(target=work, daemon=True).start()

    def _paper_render(self, prices):
        s = self.paper.summary(prices)
        self.paper_summary.config(
            text=f"总资产 {s['total']:,.0f}  可用 {s['cash']:,.0f}  市值 {s['market_value']:,.0f}  "
                 f"总盈亏 {s['total_pnl']:+,.0f} ({s['total_pnl_pct']:+.2f}%)")
        for item in self.paper_tree.get_children():
            self.paper_tree.delete(item)
        for r in s["positions"]:
            self.paper_tree.insert("", "end",
                                   tags=("profit" if r["pnl"] >= 0 else "loss",),
                                   values=(
                r["code"], r["name"], r["shares"], f"{r['avg_cost']:.2f}",
                f"{r['price']:.2f}", f"{r['value']:,.0f}",
                f"{r['pnl']:+,.0f}", f"{r['pnl_pct']:+.2f}"))
        self.paper_log.delete(0, tk.END)
        for t in reversed(self.paper.trades[-50:]):
            pnl = f" 盈亏{t['pnl']:+,.0f}" if t["pnl"] is not None else ""
            self.paper_log.insert(tk.END,
                f"{t['time']} {t['side']} {t['code']} {t['shares']}股 @ {t['price']:.2f}{pnl}")

    def _paper_trade(self, is_buy):
        code = self.paper_code.get().strip().upper()
        try:
            shares = int(self.paper_shares.get())
        except ValueError:
            messagebox.showwarning("股数", "股数填整数")
            return
        def work():
            try:
                price, name, when = qdata.latest_price(code)
                if is_buy:
                    msg = self.paper.buy(code, name, price, shares)
                else:
                    msg = self.paper.sell(code, price, shares)
                msg += f"（真实价 {when.date()}）"
            except Exception as e:
                msg = f"行情获取失败：{e}"
            self.after(0, lambda: (self.status.config(text=msg), self._paper_refresh()))
        threading.Thread(target=work, daemon=True).start()

    def _paper_reset(self):
        from tkinter import simpledialog
        cash = simpledialog.askfloat("重置模拟账户", "初始虚拟资金:", initialvalue=100000)
        if cash:
            self.paper.reset(cash)
            self._paper_refresh()

    # ---------- TradingView 功能 ----------
    def redraw(self):
        if self._last_draw is not None:
            df, ov, sub, res = self._last_draw
            self._draw(df, ov, sub, res)

    def _toggle_indicator(self, name):
        if self.indicator_vars[name].get():
            self.active_indicators.add(name)
        else:
            self.active_indicators.discard(name)
        self.redraw()

    def _clear_drawings(self):
        self.drawings = []
        self.redraw()

    def _replay(self, step):
        if self.df is None:
            return
        if step is None:
            self.replay_idx = None
        else:
            cur = self.replay_idx if self.replay_idx is not None else len(self.df)
            self.replay_idx = max(30, min(len(self.df), cur + step))
        self.redraw()

    def _watch_pick(self, event):
        sel = self.watch_box.curselection()
        if sel:
            self.code_var.set(self.watch_box.get(sel[0]))
            self.fetch_data()

    def _watch_add(self):
        code = self.code_var.get().strip()
        if code and code not in self.watchlist:
            self.watchlist.append(code)
            self.watch_box.insert(tk.END, code)

    def _watch_del(self):
        sel = self.watch_box.curselection()
        if sel:
            self.watchlist.pop(sel[0])
            self.watch_box.delete(sel[0])

    def _add_alert(self):
        from tkinter import simpledialog
        price = simpledialog.askfloat("价格提醒", "提醒价格（到达时弹窗）:")
        if price:
            self.alerts.append((self.code_var.get().strip(), price))
            self.status.config(text=f"已设提醒：{self.code_var.get()} @ {price}")
            self._check_alerts()

    def _check_alerts(self):
        if self.df is None:
            return
        last = float(self.df["close"].iloc[-1])
        for code, price in list(self.alerts):
            if code == getattr(self, "code", "") and abs(last - price) / price < 0.005:
                messagebox.showinfo("价格提醒", f"{code} 现价 {last:.2f}，已到达提醒价 {price}")
                self.alerts.remove((code, price))

    def _main_ax(self):
        return self.fig.axes[0] if self.fig.axes else None

    def _on_mouse_move(self, event):
        if event.inaxes is None or self.df is None or event.xdata is None:
            return
        df = self._display_df()
        i = int(round(event.xdata))
        if 0 <= i < len(df):
            r = df.iloc[i]
            pct = (r["close"] / r["open"] - 1) * 100 if r["open"] else 0
            self.legend.config(
                text=f"{df.index[i].date()} 开{r['open']:.2f} 高{r['high']:.2f} "
                     f"低{r['low']:.2f} 收{r['close']:.2f} {pct:+.2f}% 量{int(r['volume']):,}")

    def _on_mouse_press(self, event):
        if self.draw_tool.get() == "无" or event.inaxes is not self._main_ax():
            return
        self._draw_start = (event.xdata, event.ydata)

    def _on_mouse_release(self, event):
        if self._draw_start is None or event.xdata is None:
            return
        x1, y1 = self._draw_start
        self.drawings.append((self.draw_tool.get(), x1, y1, event.xdata, event.ydata))
        self._draw_start = None
        self.redraw()

    def _display_df(self):
        df = self.df
        if self.replay_idx is not None:
            df = df.iloc[:self.replay_idx]
        return df.tail(400)

    # ---------- ICT 工具箱绘制 ----------
    def _draw_ict(self, ax, full_df, cut, n_show):
        """在主图绘制 ICT 结构。full_df 为全量（回放截断后）数据，
        cut 为显示窗口在全量中的起始位置，n_show 为显示根数。"""
        on = {name for name, var in self.ict_vars.items() if var.get()}
        if not on or len(full_df) < 30:
            return
        try:
            r = ict.analyze(full_df)
        except Exception:
            return
        end = cut + n_show - 1

        def zone_rect(z, dead_idx):
            """FVG/订单块矩形：形成根画到回补/失效根（或窗口末尾）。
            只画窗口内形成的区间，避免远古未回补区横贯全图压扁 Y 轴。"""
            if z["formed_idx"] < cut:
                return
            x1 = z["formed_idx"]
            x2 = min(dead_idx if dead_idx is not None else end, end)
            if x2 < cut or z["formed_idx"] > end or x2 <= x1:
                return
            color = ICT_BULL if z["direction"] == "bullish" else ICT_BEAR
            dead = dead_idx is not None and dead_idx <= end
            ax.add_patch(Rectangle((x1 - cut - 0.5, z["bottom"]), x2 - x1 + 1,
                                   z["top"] - z["bottom"], facecolor=color,
                                   edgecolor=color if not dead else "none",
                                   linewidth=0.9, alpha=0.05 if dead else 0.24,
                                   zorder=1))

        if "ICT-FVG缺口" in on:
            for z in r["fvg"]:
                zone_rect(z, z["mitigated_idx"])
        if "ICT-订单块" in on:
            for z in r["order_blocks"]:
                zone_rect(z, z["invalidated_idx"])
        if "ICT-结构BOS/MSS" in on:
            for e in r["structure"]:
                if not (cut <= e["idx"] <= end):
                    continue
                color = TV_BLUE if e["kind"] == "BOS" else "#ff9800"
                x1 = max(e["swing_idx"], cut)
                ax.plot([x1 - cut, e["idx"] - cut], [e["level"], e["level"]],
                        color=color, linewidth=1.0, linestyle="--", zorder=4)
                ax.text(e["idx"] - cut, e["level"], f" {e['kind']}",
                        color=color, fontsize=7, fontweight="bold",
                        va="bottom" if e["direction"] == "bullish" else "top",
                        zorder=5)
        if "ICT-流动性EQH/EQL" in on:
            for p in r["pools"]:
                if p["kind"] not in ("EQH", "EQL") or p["idxs"][0] < cut:
                    continue
                x1 = p["idxs"][0]
                dead = p["swept_idx"] if p["swept_idx"] is not None else p["broken_idx"]
                x2 = min(dead if dead is not None else end, end)
                if x2 < cut or p["idxs"][0] > end or x2 <= x1:
                    continue
                ax.plot([x1 - cut, x2 - cut], [p["level"], p["level"]],
                        color="#ab47bc", linewidth=1.1, linestyle=":",
                        alpha=0.45 if dead is not None and dead <= end else 0.95,
                        zorder=4)
                ax.text(x2 - cut, p["level"], f" {p['kind']}", color="#ce93d8",
                        fontsize=7, va="center", zorder=5)
        if "ICT-均衡线" in on:
            eq = r["premium_discount"]["equilibrium"].iloc[cut:cut + n_show]
            ax.plot(range(n_show), eq, color="#ab47bc", linewidth=1.0,
                    linestyle="--", label="ICT均衡线", zorder=3)

    # ---------- 绘图 ----------
    def _draw(self, df, overlays, subplots, result):
        self._last_draw = (df, overlays, subplots, result)
        if self.replay_idx is not None:
            df = df.iloc[:self.replay_idx]
            overlays = {k: v.iloc[:self.replay_idx] for k, v in overlays.items()}
            subplots = {t: {k: v.iloc[:self.replay_idx] for k, v in lines.items()}
                        for t, lines in subplots.items()}
            if result is not None:
                from quant.engine import Result
                result = Result(result.equity.iloc[:self.replay_idx],
                                [t for t in result.trades if t.exit_date <= df.index[-1]],
                                result.metrics)
        # 合并工具栏手动开启的指标
        overlays = dict(overlays)
        subplots = dict(subplots)
        for name in self.active_indicators:
            kind, fn = INDICATORS[name]
            try:
                lines = fn(df)
            except Exception:
                continue
            if kind == "overlay":
                overlays.update(lines)
            else:
                subplots[name] = lines
        full_df = df            # ICT 在全量上计算，绘制时按 cut 偏移
        cut = 0
        # 图表只画最近 400 根（回测用全量），避免蜡烛绘制卡顿
        if len(df) > 400:
            cut = len(df) - 400
            df = df.iloc[cut:]
            overlays = {k: v.iloc[cut:] for k, v in overlays.items()}
            subplots = {t: {k: v.iloc[cut:] for k, v in lines.items()}
                        for t, lines in subplots.items()}
            if result is not None:
                from quant.engine import Result
                result = Result(result.equity.iloc[cut:],
                                [t for t in result.trades if t.entry_date >= df.index[0]],
                                result.metrics)
        self.fig.clear()
        n_sub = len(subplots) + (1 if result is not None else 0)
        ratios = [3] + [1] * n_sub
        axes = self.fig.subplots(len(ratios), 1, sharex=True,
                                 gridspec_kw={"height_ratios": ratios, "hspace": 0.08})
        if not isinstance(axes, (list,)) and n_sub == 0:
            axes = [axes]
        ax = axes[0]
        for a in axes:
            a.set_facecolor(TV_BG)
            for sp in a.spines.values():
                sp.set_color(TV_BORDER)
            a.tick_params(colors=TV_MUTED, labelsize=9)
            a.yaxis.label.set_color(TV_MUTED)
            a.xaxis.label.set_color(TV_MUTED)
            a.title.set_color(TV_TEXT)
        x = range(len(df))
        plot_df = heikin_ashi(df) if self.chart_type.get() == "Heikin Ashi" else df
        if self.chart_type.get() in ("折线图", "面积图"):
            ax.plot(x, df["close"], color=TV_BLUE, linewidth=1.4)
            if self.chart_type.get() == "面积图":
                ax.fill_between(x, df["close"], df["close"].min(), alpha=0.18, color=TV_BLUE)
        width = 0.6
        for i, (_, r) in enumerate(plot_df.iterrows() if self.chart_type.get() in ("蜡烛图", "Heikin Ashi") else []):
            color = UP if r["close"] >= r["open"] else DOWN
            ax.add_patch(Rectangle((i - width / 2, min(r["open"], r["close"])), width,
                                   abs(r["close"] - r["open"]) or 0.01,
                                   facecolor=color, edgecolor=color, linewidth=0.5))
        if self.chart_type.get() in ("蜡烛图", "Heikin Ashi"):
            segments = [[(i, r["low"]), (i, r["high"])] for i, (_, r) in enumerate(plot_df.iterrows())]
            colors = [UP if r["close"] >= r["open"] else DOWN for _, r in plot_df.iterrows()]
            ax.add_collection(LineCollection(segments, colors=colors, linewidths=0.6))
        for i, (name, s) in enumerate(overlays.items()):
            ax.plot(x, s, label=name, linewidth=1.1,
                    color=TV_LINES[i % len(TV_LINES)])
        self._draw_ict(ax, full_df, cut, len(df))
        if result is not None:
            for t in result.trades:
                ei = df.index.get_loc(t.entry_date)
                xi = df.index.get_loc(t.exit_date)
                ax.scatter([ei], [t.entry_price * 0.97], marker="^", s=70, color=UP, zorder=5)
                ax.scatter([xi], [t.exit_price * 1.03], marker="v", s=70, color=DOWN, zorder=5)
        last_close = float(df["close"].iloc[-1])
        prev_close = float(df["close"].iloc[-2]) if len(df) > 1 else last_close
        last_color = UP if last_close >= prev_close else DOWN
        ax.axhline(last_close, color=last_color, linewidth=0.8,
                   linestyle=(0, (4, 4)), alpha=0.8)
        ax.text(len(df) - 0.4, last_close, f"{last_close:.2f}", fontsize=9,
                color="#ffffff", va="center", ha="left", fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.25", facecolor=last_color,
                          edgecolor="none"))
        ax.set_title(f"{getattr(self, 'code', '')} {self.strategy_var.get()}", loc="left", color=TV_TEXT, fontsize=12, fontweight="bold")
        ax.grid(color=TV_GRID, linewidth=0.7)
        if ax.get_legend_handles_labels()[0]:
            leg = ax.legend(loc="upper left", fontsize=8, ncol=4,
                            facecolor=TV_PANEL, edgecolor=TV_BORDER,
                            labelcolor=TV_TEXT, framealpha=0.9)
        for tool, x1, y1, x2, y2 in self.drawings:
            if tool == "趋势线":
                ax.plot([x1, x2], [y1, y2], color="#ab47bc", linewidth=1.4)
            elif tool == "水平线":
                ax.axhline(y1, color="#ab47bc", linewidth=1.2, linestyle="--")
                ax.text(len(df) - 1, y1, f" {y1:.2f}", color="#ce93d8", fontsize=8, va="center")
            elif tool == "矩形":
                ax.add_patch(Rectangle((min(x1, x2), min(y1, y2)), abs(x2 - x1), abs(y2 - y1),
                                       fill=False, edgecolor="#ab47bc", linewidth=1.2))
            elif tool == "斐波那契":
                for lv in FIB_LEVELS:
                    y = y1 + (y2 - y1) * lv
                    ax.plot([x1, x2], [y, y], color="#ff9800", linewidth=0.9, linestyle=":")
                    ax.text(x2, y, f" {lv:.3f} {y:.2f}", color="#ffb74d", fontsize=7, va="center")
        if self.log_scale.get():
            ax.set_yscale("log")
        # 副图
        idx = 1
        for title, lines in subplots.items():
            a = axes[idx]
            idx += 1
            for i, (name, s) in enumerate(lines.items()):
                if name == "柱":
                    a.bar(x, s, color=[UP if v >= 0 else DOWN for v in s.fillna(0)],
                          width=0.7, alpha=0.75)
                elif name == "成交量":
                    a.bar(x, s, color=[UP if c >= o else DOWN
                                       for c, o in zip(df["close"], df["open"])],
                          width=0.7, alpha=0.55)
                else:
                    a.plot(x, s, label=name, linewidth=1.0,
                           color=TV_LINES[i % len(TV_LINES)])
            a.set_ylabel(title, fontsize=9)
            a.grid(color=TV_GRID, linewidth=0.7)
            if a.get_legend_handles_labels()[0]:
                a.legend(loc="upper left", fontsize=8, ncol=4,
                         facecolor=TV_PANEL, edgecolor=TV_BORDER,
                         labelcolor=TV_TEXT, framealpha=0.9)
        if result is not None:
            a = axes[idx]
            a.plot(x, result.equity, color=TV_BLUE, linewidth=1.4)
            a.fill_between(x, result.equity, result.equity.min(),
                           color=TV_BLUE, alpha=0.12)
            a.set_ylabel("净值", fontsize=9)
            a.grid(color=TV_GRID, linewidth=0.7)
        # x 轴日期刻度
        step = max(len(df) // 8, 1)
        axes[-1].set_xticks(list(x)[::step])
        axes[-1].set_xticklabels([str(df.index[i].date()) for i in list(x)[::step]],
                                 rotation=30, fontsize=8)
        self.fig.tight_layout()
        self.canvas.draw()


if __name__ == "__main__":
    App().mainloop()
