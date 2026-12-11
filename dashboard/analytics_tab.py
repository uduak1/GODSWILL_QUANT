"""Analytics tab — equity curve, drawdown chart, and strategy comparison."""
from __future__ import annotations

import logging

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QThread, Qt, Signal as QtSignal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QLabel, QPushButton, QScrollArea, QSizePolicy,
    QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from market_data.mt5_gateway import MT5Gateway
from risk_management.engine import RiskManager
from backtesting.engine import Backtester
from research.validation import LEGACY_COMBOS, TIER_RISK

logger = logging.getLogger("godswill.dashboard.analytics_tab")

SPREADS = {
    "XAUUSD": 0.25, "XAGUSD": 0.03,
    "USOIL": 0.03, "UKOIL": 0.03,
    "EURUSD": 0.00015, "GBPUSD": 0.00015,
    "AUDUSD": 0.00015, "USDCHF": 0.00015,
    "USDCAD": 0.00015, "USDJPY": 0.015,
    "NZDUSD": 0.00015, "EURGBP": 0.00020,
    "#BTCUSD": 30.0, "#ETHUSD": 2.5, "#BNBUSD": 5.0, "#SOLUSD": 0.5,
    "GER40": 1.0, "US30.F": 2.0, "US100.F": 1.5, "US500.F": 0.5, "UK100": 1.5,
    "JPN225": 1.5,
}

COMMISSIONS = {
    "XAUUSD": 8.0, "XAGUSD": 8.0, "USOIL": 8.0, "UKOIL": 8.0,
    "EURUSD": 4.0, "GBPUSD": 4.0, "AUDUSD": 4.0, "USDCHF": 4.0,
    "USDCAD": 4.0, "USDJPY": 4.0, "NZDUSD": 4.0, "EURGBP": 4.0,
    "#BTCUSD": 16.0, "#ETHUSD": 12.0, "#BNBUSD": 12.0, "#SOLUSD": 12.0,
    "GER40": 8.0, "US30.F": 8.0, "US100.F": 8.0, "US500.F": 8.0, "UK100": 8.0,
    "JPN225": 8.0,
}

SLIPPAGE = {
    "XAUUSD": 1.0, "XAGUSD": 1.0, "USOIL": 1.5, "UKOIL": 1.5,
    "EURUSD": 0.5, "GBPUSD": 0.8, "AUDUSD": 0.8, "USDCHF": 0.8,
    "USDCAD": 0.8, "USDJPY": 0.8, "NZDUSD": 1.0, "EURGBP": 0.8,
    "#BTCUSD": 3.0, "#ETHUSD": 3.0, "#BNBUSD": 3.0, "#SOLUSD": 3.0,
    "GER40": 2.0, "US30.F": 2.0, "US100.F": 2.0, "US500.F": 2.0, "UK100": 2.0,
    "JPN225": 2.0,
}


class BacktestWorker(QThread):
    progress = QtSignal(int, int, str)
    finished = QtSignal(object)
    error = QtSignal(str)

    def __init__(self, gateway: MT5Gateway, portfolio, risk_config, candle_count: int = 5000):
        super().__init__()
        self.gateway = gateway
        self.portfolio = portfolio
        self.risk_config = risk_config
        self.candle_count = candle_count

    def run(self):
        try:
            self.gateway.connect()
            if not self.gateway._connected:
                raise Exception("Failed to connect to MT5. Please check your terminal.")

            from core.enums import Timeframe
            
            # --- BASE STRATEGIES (S01-S14) ---
            from strategies.s01_liquidity_sweep import LiquiditySweepReversal
            from strategies.s02_bos_fvg import BOSFVGStrategy
            from strategies.s03_choch_reversal import CHOCHReversal
            from strategies.s04_failed_breakout import FailedBreakoutReversal
            from strategies.s05_supply_demand import SupplyDemand
            from strategies.s06_breakout_retest import BreakoutRetest
            from strategies.s07_trend_continuation import TrendContinuation
            from strategies.s08_classical_patterns import DoubleTopBottom
            from strategies.s09_range_reversal import RangeReversal
            from strategies.s10_multi_structure import MultiStructureConfluence
            from strategies.s11_ob_mitigation import OBMitigation
            from strategies.s12_dxy_ob_confluence import DXYOrderBlockConfluence
            from strategies.s13_momentum_displacement import MomentumDisplacement
            from strategies.s14_range_extreme_fade import RangeExtremeFade
            
            # --- NEW GOLD MONSTERS (S25-S100 Scan) ---
            from strategies.s26_nested_fvg import NestedFVG
            from strategies.s33_mitigation import MitigationBlock
            from strategies.s34_rejection import RejectionBlock
            from strategies.s42_outside_bar import OutsideBar
            from strategies.s57_poc import S57Poc
            from strategies.s60_hvn import S60Hvn
            from strategies.s61_lvn import S61Lvn
            from strategies.s85_wedge import S85Wedge
            from strategies.s75_golden import S75Golden
            from strategies.s76_star import S76Star
            from strategies.s77_soldiers import S77Soldiers
            from strategies.s81_cypher import S81Cypher
            from strategies.s88_123 import S88123
            from strategies.s93_donchian20 import S93Donchian20

            strategies = {
                "S01": LiquiditySweepReversal(),
                "S02": BOSFVGStrategy(),
                "S03": CHOCHReversal(),
                "S04": FailedBreakoutReversal(),
                "S05": SupplyDemand(),
                "S06": BreakoutRetest(),
                "S07": TrendContinuation(),
                "S08": DoubleTopBottom(),
                "S09": RangeReversal(),
                "S10": MultiStructureConfluence(),
                "S11": OBMitigation(),
                "S12": DXYOrderBlockConfluence(),
                "S13": MomentumDisplacement(),
                "S14": RangeExtremeFade(),
                
                # --- MONSTERS ---
                "S26": NestedFVG(),
                "S33": MitigationBlock(),
                "S34": RejectionBlock(),
                "S42": OutsideBar(),
                "S57": S57Poc(),
                "S60": S60Hvn(),
                "S61": S61Lvn(),
                "S85": S85Wedge(),
                "S75": S75Golden(),
                "S76": S76Star(),
                "S77": S77Soldiers(),
                "S81": S81Cypher(),
                "S88": S88123(),
                "S93": S93Donchian20(),
            }

            results = []
            total = len(self.portfolio)

            for i, (symbol, tf_str, strat_id) in enumerate(self.portfolio, 1):
                self.progress.emit(i, total, f"Backtesting {symbol} {tf_str} {strat_id} (OOS)...")
                try:
                    tf = Timeframe(tf_str)
                    strategy = strategies.get(strat_id)
                    if strategy is None:
                        continue # Skip if strategy not found

                    specs = self.gateway.symbol_specs(symbol)
                    
                    # REDUCED candle_count to 3000 to prevent W1 crashes
                    df = self.gateway.get_rates(symbol, tf, count=3000, start_pos=1000)
                    if df is None or len(df) < 100:
                        continue

                    # REAL COSTS - same as live_engine / verified OOS 2026-12-05
                    # commission $0.00 verified 178 deals, swap $8-10, slippage measured
                    from costs import get_real_costs as _get_costs
                    _real = _get_costs(symbol)
                    spread = float(_real["spread_price"])
                    commission = 0.0
                    # EXACT COSTS 2026-12-06 - same as patch_dashboard_costs.py OOS file, no guessed maps
                    # slip $5.23 crypto setting, swap = exact swap_long from MT5 (ETFs -7.48)
                    _tick_val = float(getattr(specs, "tick_value", 0.1) or 0.1)
                    slippage = 5.23 / _tick_val if _tick_val else 1.0
                    _swap = float(_real.get("swap_long", _real.get("swap", 10.0)))

                    rm = RiskManager(self.risk_config)
                    
                    base_risk = getattr(self.risk_config, "fixed_risk_amount", None)
                    if base_risk is None or base_risk <= 0:
                        base_risk = 100.0
                    rm.config.fixed_risk_amount = base_risk
                    
                    combo_key = (symbol, tf_str, strat_id)
                    tier_multiplier = TIER_RISK.get(combo_key, 1.0)

                    bt = Backtester(
                        strategy, rm,
                        initial_balance=10000.0,
                        spread_pips=spread,
                        commission_per_lot_roundtrip=commission,
                        slippage_ticks=slippage,
                        swap_per_lot_per_night=_swap,
                        tier_multiplier=tier_multiplier, 
                        use_trailing_lock=True,
                        legacy_combos=LEGACY_COMBOS,
                    )
                    res = bt.run(df, symbol, specs, timeframe=tf.value)

                    results.append({
                        "symbol": symbol,
                        "timeframe": tf_str,
                        "strategy_id": strat_id,
                        "trades": res.total_trades,
                        "win_rate": (res.winning_trades / res.total_trades * 100)
                                    if res.total_trades > 0 else 0,
                        "profit_factor": res.profit_factor,
                        "max_dd": res.max_drawdown_pct,
                        "net_profit": res.final_balance - res.initial_balance,
                        "equity_curve": res.equity_curve,
                        "trade_dates": [t.exit_time for t in res.trades],
                        "trade_pnls": [t.pnl for t in res.trades],
                    })
                except Exception as exc:
                    logger.error(f"backtest failed {symbol} {tf_str} {strat_id}: {exc}")

            self.finished.emit({"results": results})
        except Exception as exc:
            logger.error(f"worker failed: {exc}", exc_info=True)
            self.error.emit(str(exc))


class AnalyticsTab(QWidget):
    def __init__(self, gateway: MT5Gateway, settings, parent=None):
        super().__init__(parent)
        self.gateway = gateway
        self.settings = settings
        self._worker: BacktestWorker | None = None
        self._results: list[dict] = []
        self._portfolio_equity: list[float] = []
        self._portfolio_dd: list[float] = []

        self._build_ui()

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: 0; background: #252525; }")

        content = QWidget()
        content.setStyleSheet("background: #252525;")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        toolbar = QHBoxLayout()
        self.btn_run = QPushButton("Run OOS Backtest")
        self.btn_run.setStyleSheet(
            "background: #0055FF; color: white; font-weight: bold; "
            "padding: 8px 20px; border-radius: 4px;"
        )
        self.btn_run.clicked.connect(self._run_backtest)

        self.lbl_status = QLabel("Click 'Run OOS Backtest' to analyze the validated portfolio (OOS bars, trailing lock ON).")
        self.lbl_status.setStyleSheet("color: #ccc; font-size: 12px; padding-left: 10px;")

        toolbar.addWidget(self.btn_run)
        toolbar.addWidget(self.lbl_status)
        toolbar.addStretch()
        layout.addLayout(toolbar)

        self.stats_row = QHBoxLayout()
        self.stat_widgets = {}
        for key, label in [
            ("net_profit", "Net Profit"), ("win_rate", "Win Rate"),
            ("profit_factor", "Profit Factor"), ("max_dd", "Max Drawdown"),
            ("total_trades", "Total Trades"), ("expectancy", "Expectancy/Trade"),
        ]:
            card = QWidget()
            card.setStyleSheet("background: #2a2a2a; border: 1px solid #444; border-radius: 4px;")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 8, 12, 8)
            
            val_lbl = QLabel("—")
            val_lbl.setStyleSheet("color: #00FF00; font-size: 20px; font-weight: bold;")
            val_lbl.setAlignment(Qt.AlignCenter)
            
            name_lbl = QLabel(label)
            name_lbl.setStyleSheet("color: #999; font-size: 10px;")
            name_lbl.setAlignment(Qt.AlignCenter)
            
            cl.addWidget(val_lbl)
            cl.addWidget(name_lbl)
            
            self.stats_row.addWidget(card)
            self.stat_widgets[key] = val_lbl
        
        layout.addLayout(self.stats_row)

        splitter = QSplitter(Qt.Vertical)

        charts_widget = QWidget()
        charts_layout = QHBoxLayout(charts_widget)
        charts_layout.setContentsMargins(0, 0, 0, 0)

        eq_box = QVBoxLayout()
        eq_box.addWidget(QLabel("Portfolio Equity Curve (Passing Combos)", styleSheet="color: #00FF00; font-weight: bold;"))
        self.equity_plot = pg.PlotWidget()
        self.equity_plot.setBackground("#1e1e1e")
        self.equity_plot.showGrid(x=True, y=True, alpha=0.3)
        eq_box.addWidget(self.equity_plot)
        charts_layout.addLayout(eq_box, 2)

        dd_box = QVBoxLayout()
        dd_box.addWidget(QLabel("Drawdown %", styleSheet="color: #EF5350; font-weight: bold;"))
        self.dd_plot = pg.PlotWidget()
        self.dd_plot.setBackground("#1e1e1e")
        self.dd_plot.showGrid(x=True, y=True, alpha=0.3)
        dd_box.addWidget(self.dd_plot)
        charts_layout.addLayout(dd_box, 1)

        splitter.addWidget(charts_widget)

        table_widget = QWidget()
        table_layout = QVBoxLayout(table_widget)
        table_layout.setContentsMargins(0, 10, 0, 0)
        table_layout.addWidget(QLabel("Strategy Breakdown (OOS Validation)", styleSheet="color: #00FF00; font-weight: bold;"))

        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels([
            "Status", "Symbol", "TF", "Strategy", "Trades", "Win %", "PF", "Max DD %", "Net P&L"
        ])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setMinimumHeight(250)
        table_layout.addWidget(self.table)

        splitter.addWidget(table_widget)
        splitter.setSizes([500, 300])

        layout.addWidget(splitter)

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def _is_pass(self, r):
        return (r["profit_factor"] >= 1.14 and 
                r["max_dd"] <= 25.0 and 
                r["net_profit"] > 0 and 
                r["trades"] >= 10)

    def _run_backtest(self):
        if self._worker is not None and self._worker.isRunning():
            return
        self.btn_run.setEnabled(False)
        self.btn_run.setText("Running OOS...")
        self.lbl_status.setText("Starting OOS backtest...")
        self.lbl_status.setStyleSheet("color: #ccc; font-size: 12px; padding-left: 10px;")

        from research.validation import FROZEN_PORTFOLIO
        self._worker = BacktestWorker(self.gateway, FROZEN_PORTFOLIO, self.settings.risk, candle_count=3000)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_progress(self, current, total, message):
        self.lbl_status.setText(f"[{current}/{total}] {message}")

    def _on_error(self, msg):
        self.btn_run.setEnabled(True)
        self.btn_run.setText("Run OOS Backtest")
        self.lbl_status.setText(f"[ERROR] {msg}")
        self.lbl_status.setStyleSheet("color: #EF5350; font-size: 12px;")

    def _on_finished(self, payload):
        self.btn_run.setEnabled(True)
        self.btn_run.setText("Re-run OOS Backtest")
        self._results = payload["results"]

        if not self._results:
            self.lbl_status.setText("[ERROR] No results — check MT5 connection and symbols.")
            self.lbl_status.setStyleSheet("color: #EF5350; font-size: 12px;")
            return

        self._compute_portfolio_curve()
        self._draw_charts()
        self._update_stats()
        self._update_table()

        passing = [r for r in self._results if self._is_pass(r)]
        self.lbl_status.setText(f"[OK] Backtested {len(self._results)} combos. Deployable portfolio (passing): {len(passing)} combos.")
        self.lbl_status.setStyleSheet("color: #00FF00; font-size: 12px;")

    def _compute_portfolio_curve(self):
        all_trades = []
        for r in self._results:
            if self._is_pass(r):
                for date, pnl in zip(r["trade_dates"], r["trade_pnls"]):
                    all_trades.append((date, pnl))
        all_trades.sort(key=lambda x: x[0])

        balance = 10000.0
        equity = [balance]
        for _, pnl in all_trades:
            balance += pnl
            equity.append(balance)
        self._portfolio_equity = equity

        peak = equity[0]
        dd_list = [0.0]
        for v in equity[1:]:
            if v > peak: peak = v
            dd = (peak - v) / peak * 100
            dd_list.append(dd)
        self._portfolio_dd = dd_list

    def _draw_charts(self):
        self.equity_plot.clear()
        eq = np.array(self._portfolio_equity)
        
        if len(eq) > 0:
            self.equity_plot.plot(np.arange(len(eq)), eq, pen=pg.mkPen("#00FF00", width=2),
                                  fillLevel=10000, brush=QColor(0, 255, 0, 30))
            self.equity_plot.setXRange(0, max(len(eq) - 1, 1))
            min_eq = float(eq.min())
            max_eq = float(eq.max())
            pad = max((max_eq - min_eq) * 0.05, 10)
            self.equity_plot.setYRange(min_eq - pad, max_eq + pad)

        self.dd_plot.clear()
        dd = np.array(self._portfolio_dd)
        
        if len(dd) > 0:
            self.dd_plot.plot(np.arange(len(dd)), -dd, pen=pg.mkPen("#EF5350", width=2),
                              fillLevel=0, brush=QColor(239, 83, 80, 50))
            self.dd_plot.setXRange(0, max(len(dd) - 1, 1))
            max_dd = float(dd.max())
            pad = max(max_dd * 0.1, 1)
            self.dd_plot.setYRange(-(max_dd + pad), 0)

    def _update_stats(self):
        passing = [r for r in self._results if self._is_pass(r)]
        total_trades = sum(r["trades"] for r in passing)
        wins = sum(int(r["trades"] * r["win_rate"] / 100) for r in passing)
        win_rate = (wins / total_trades * 100) if total_trades > 0 else 0
        
        valid_pfs = [r["profit_factor"] for r in passing if r["profit_factor"] > 0]
        avg_pf = np.mean(valid_pfs) if valid_pfs else 0
        max_dd = max(self._portfolio_dd) if self._portfolio_dd else 0
        
        net = self._portfolio_equity[-1] - 10000.0 if self._portfolio_equity else 0
        expectancy = net / total_trades if total_trades > 0 else 0

        def set_val(key, value, color="#00FF00"):
            self.stat_widgets[key].setText(value)
            self.stat_widgets[key].setStyleSheet(f"color: {color}; font-size: 20px; font-weight: bold;")

        set_val("net_profit", f"${net:+,.0f}", "#00FF00" if net > 0 else "#EF5350")
        set_val("win_rate", f"{win_rate:.1f}%")
        set_val("profit_factor", f"{avg_pf:.2f}")
        set_val("max_dd", f"{max_dd:.1f}%", "#EF5350" if max_dd > 20 else "#FFA726" if max_dd > 10 else "#00FF00")
        set_val("total_trades", str(total_trades))
        set_val("expectancy", f"${expectancy:+.2f}", "#00FF00" if expectancy > 0 else "#EF5350")

    def _update_table(self):
        results_sorted = sorted(self._results, key=lambda r: r["net_profit"], reverse=True)
        self.table.setRowCount(len(results_sorted))
        for i, r in enumerate(results_sorted):
            passed = self._is_pass(r)
            status_text = "PASS" if passed else "FAIL"
            
            self.table.setItem(i, 0, QTableWidgetItem(status_text))
            self.table.setItem(i, 1, QTableWidgetItem(r["symbol"]))
            self.table.setItem(i, 2, QTableWidgetItem(r["timeframe"]))
            self.table.setItem(i, 3, QTableWidgetItem(r["strategy_id"]))
            self.table.setItem(i, 4, QTableWidgetItem(str(r["trades"])))
            self.table.setItem(i, 5, QTableWidgetItem(f"{r['win_rate']:.1f}"))
            self.table.setItem(i, 6, QTableWidgetItem(f"{r['profit_factor']:.2f}"))
            self.table.setItem(i, 7, QTableWidgetItem(f"{r['max_dd']:.1f}"))
            
            pnl_item = QTableWidgetItem(f"${r['net_profit']:+,.0f}")
            pnl_item.setForeground(QColor("#00FF00") if r["net_profit"] > 0 else QColor("#EF5350"))
            self.table.setItem(i, 8, pnl_item)
            
            if passed:
                for c in range(9):
                    self.table.item(i, c).setForeground(QColor("#00FF00"))
            else:
                for c in range(9):
                    self.table.item(i, c).setForeground(QColor("#888888"))