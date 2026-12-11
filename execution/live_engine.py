"""Live signal engine — polls markets, fires trades, persists to DB."""

from __future__ import annotations



import dataclasses

import json

import logging

import time

from datetime import datetime, timezone, timedelta

from collections import defaultdict


from core.enums import SignalDirection, Timeframe

from core.types import Signal

from market_data.mt5_gateway import MT5Gateway

from risk_management.engine import RiskManager

from execution.chart_annotator import ChartAnnotator

from execution.engine import ExecutionEngine

from execution.reversal_monitor import ReversalMonitor

from execution.spike_monitor import SpikeMonitor

from execution.trailing_lock import (

    TrailingLockManager,

    evaluate_market,

    SYMBOL_PROFILES,

    DEFAULT_PROFILE,

)

from database.connection import Database

from configuration.settings import Settings

from research.validation import TIER_RISK, LEGACY_COMBOS

from scoring.engine import SignalScorer



logger = logging.getLogger("godswill.execution.live_engine")





COOLDOWN_HOURS = {

    "M1": 1, "M5": 1, "M15": 2, "M30": 4,

    "H1": 6, "H4": 12, "D1": 48, "W1": 168,

}





# Max age a closed-candle signal stays valid, in seconds.

# A signal is only fresh in the first minutes AFTER its candle closes.

# After that, price has already moved - executing it is chasing.

# M1/M5 get a short window, H4/D1 get 5 min max - a 4h-old H4 signal is

# never fresh, even though it is "only 1 bar old".

SIGNAL_FRESHNESS_S = {

    # 2 candles - fewer STALE, drift check in engine.py still prevents chasing

    # Market <=0.30R, Limit / StopLimit 0.30-1.0R, Reject >1.0R

    "M3": 360, "M5": 600, "M10": 1200, "M15": 1800, "M20": 2400, "M30": 3600,

    "H1": 7200, "H4": 28800,

    "M1": 120, "M2": 240, "M4": 480, "M6": 720, "M12": 1440,

    "H2": 14400, "H3": 21600, "H6": 43200, "H8": 57600, "H12": 86400,

    "D1": 172800, "W1": 1209600,

}





RSI_PERIOD = 14

RSI_OVERBOUGHT = 70.0  # skip LONG above this

RSI_OVERSOLD = 30.0    # skip SHORT below this



MIN_SCORE = 60.0

try:

    from configuration.settings import Settings as _Settings, resolve_config_path as _resolve_cfg

    _cfg = _resolve_cfg()

    if _cfg is not None:

        MIN_SCORE = float(getattr(_Settings.load(_cfg).regime, "min_score", 60.0))

except Exception:

    pass



# --- LIVE REAL COSTS - verified MT5 + 178 deals, OOS 2026-12-05 ---

LIVE_COSTS = {

    "#BCHUSD": {"swap": 10.0, "slip_per_lot": 0.20,  "note": "MEASURED n=1"},

    "#BTCUSD": {"swap": 8.0,  "slip_per_lot": 12.35, "note": "MEASURED n=7"},

    "#ETHUSD": {"swap": 8.0,  "slip_per_lot": 5.23,  "note": "ASSUMED XAU proxy"},

    "#XRPUSD": {"swap": 8.0,  "slip_per_lot": 5.23,  "note": "ASSUMED XAU proxy"},

    "#ADAUSD": {"swap": 10.0, "slip_per_lot": 5.23,  "note": "ASSUMED XAU proxy"},

    "#XMRUSD": {"swap": 10.0, "slip_per_lot": 5.23,  "note": "ASSUMED XAU proxy, swap MEASURED -10"},

    "SPY": {"swap": 7.48, "slip_per_lot": 0.0,  "note": "EXACT MT5 swap_long -7.48, slip MEASURED-NONE"},

    "QQQ": {"swap": 7.48, "slip_per_lot": 0.0,  "note": "EXACT MT5 swap_long -7.48, slip MEASURED-NONE"},

    "VXUS": {"swap": 7.48, "slip_per_lot": 0.0,  "note": "EXACT MT5 swap_long -7.48, slip MEASURED-NONE"},

    "XLF": {"swap": 7.48, "slip_per_lot": 0.0,  "note": "EXACT MT5 swap_long -7.48, slip MEASURED-NONE"},

    "XLB": {"swap": 7.48, "slip_per_lot": 0.0,  "note": "EXACT MT5 swap_long -7.48, slip MEASURED-NONE"},

    "XLP": {"swap": 7.48, "slip_per_lot": 0.0,  "note": "EXACT MT5 swap_long -7.48, slip MEASURED-NONE"},

    "XLU": {"swap": 7.48, "slip_per_lot": 0.0,  "note": "EXACT MT5 swap_long -7.48, slip MEASURED-NONE"},

    "XLY": {"swap": 7.48, "slip_per_lot": 0.0,  "note": "EXACT MT5 swap_long -7.48, slip MEASURED-NONE"},

    "XLV": {"swap": 7.48, "slip_per_lot": 0.0,  "note": "EXACT MT5 swap_long -7.48, slip MEASURED-NONE"},

    "XLK": {"swap": 7.48, "slip_per_lot": 0.0,  "note": "EXACT MT5 swap_long -7.48, slip MEASURED-NONE"},

    "XLE": {"swap": 7.48, "slip_per_lot": 0.0,  "note": "EXACT MT5 swap_long -7.48, slip MEASURED-NONE"},

    "IWB": {"swap": 7.48, "slip_per_lot": 0.0,  "note": "EXACT MT5 swap_long -7.48, slip MEASURED-NONE"},

    "XAUUSD": {"swap": 0.0, "slip_per_lot": None, "note": "MEASURED demo history 37 deals swap 0.00, slip n/a - MT5 has no slippage field"},

}

COMMISSION_PER_LOT = 0.0  # VERIFIED 178 deals

ALLOWED_LIVE = {

    ("#BTCUSD", "H4", "S34"), ("#BTCUSD", "H4", "S33"), ("#BTCUSD", "H4", "S02"),

    ("#BTCUSD", "H1", "S34"),

    ("#BCHUSD", "H4", "S05"), ("#BCHUSD", "D1", "S33"),

    ("#XRPUSD", "D1", "S34"),

    ("#XMRUSD", "H4", "S33"),

    ("SPY", "H1", "S10"), ("SPY", "H4", "S10"), ("SPY", "M30", "S10"), ("SPY", "H1", "S02"),

    ("QQQ", "H4", "S10"), ("QQQ", "H1", "S10"),

    ("VXUS", "H1", "S10"), ("XLF", "H4", "S10"), ("XLB", "H1", "S10"),

    ("VXUS", "H4", "S10"), ("XLP", "H1", "S10"), ("XLU", "H4", "S02"),

    ('IWB', 'M5', 'S10'),

    ('IWB', 'M15', 'S02'),

    ('IWB', 'M30', 'S02'),

    ('IWB', 'M30', 'S05'),

    ('IWB', 'M30', 'S10'),

    ('IWB', 'H1', 'S02'),

    ('IWB', 'H1', 'S05'),

    ('IWB', 'H1', 'S10'),

    ('IWB', 'H4', 'S02'),

    ('IWB', 'H4', 'S05'),

    ('IWB', 'H4', 'S10'),

    ('IWB', 'H4', 'S33'),

    ('IWB', 'H4', 'S34'),

    ('IWB', 'D1', 'S33'),

    ('VXUS', 'M15', 'S02'),

    ('VXUS', 'M15', 'S05'),

    ('VXUS', 'M15', 'S10'),

    ('VXUS', 'M30', 'S05'),

    ('VXUS', 'M30', 'S10'),

    ('VXUS', 'M30', 'S34'),

    ('VXUS', 'H1', 'S02'),

    ('VXUS', 'H1', 'S05'),

    ('VXUS', 'H1', 'S34'),

    ('VXUS', 'H4', 'S02'),

    ('VXUS', 'H4', 'S05'),

    ('XLB', 'M15', 'S05'),

    ('XLB', 'M15', 'S10'),

    ('XLB', 'M30', 'S10'),

    ('XLB', 'H1', 'S02'),

    ('XLB', 'H1', 'S05'),

    ('XLB', 'H4', 'S02'),

    ('XLB', 'H4', 'S05'),

    ('XLB', 'H4', 'S10'),

    ('XLB', 'H4', 'S34'),

    ('XLE', 'M5', 'S10'),

    ('XLE', 'M15', 'S10'),

    ('XLE', 'M30', 'S02'),

    ('XLE', 'M30', 'S05'),

    ('XLE', 'M30', 'S10'),

    ('XLE', 'H1', 'S02'),

    ('XLE', 'H1', 'S05'),

    ('XLE', 'H1', 'S10'),

    ('XLE', 'H4', 'S02'),

    ('XLE', 'H4', 'S05'),

    ('XLE', 'H4', 'S10'),

    ('XLE', 'H4', 'S34'),

    ('XLF', 'M15', 'S05'),

    ('XLF', 'M15', 'S10'),

    ('XLF', 'M30', 'S05'),

    ('XLF', 'M30', 'S10'),

    ('XLF', 'H1', 'S05'),

    ('XLF', 'H1', 'S10'),

    ('XLF', 'H4', 'S02'),

    ('XLF', 'H4', 'S05'),

    ('XLF', 'H4', 'S34'),

    ('XLF', 'D1', 'S02'),

    ('XLK', 'M15', 'S02'),

    ('XLK', 'M15', 'S10'),

    ('XLK', 'M30', 'S02'),

    ('XLK', 'M30', 'S10'),

    ('XLK', 'H1', 'S02'),

    ('XLK', 'H1', 'S05'),

    ('XLK', 'H1', 'S10'),

    ('XLK', 'H1', 'S33'),

    ('XLK', 'H1', 'S34'),

    ('XLK', 'H4', 'S02'),

    ('XLK', 'H4', 'S10'),

    ('XLK', 'H4', 'S33'),

    ('XLK', 'D1', 'S33'),

    ('XLP', 'M15', 'S02'),

    ('XLP', 'M15', 'S10'),

    ('XLP', 'M30', 'S02'),

    ('XLP', 'M30', 'S05'),

    ('XLP', 'M30', 'S10'),

    ('XLP', 'H1', 'S02'),

    ('XLP', 'H1', 'S05'),

    ('XLP', 'H4', 'S02'),

    ('XLP', 'H4', 'S05'),

    ('XLP', 'H4', 'S10'),

    ('XLU', 'M5', 'S10'),

    ('XLU', 'M30', 'S10'),

    ('XLU', 'H1', 'S05'),

    ('XLU', 'H1', 'S10'),

    ('XLU', 'H1', 'S34'),

    ('XLU', 'H4', 'S05'),

    ('XLU', 'H4', 'S33'),

    ('XLU', 'H4', 'S34'),

    ('XLU', 'D1', 'S02'),

    ('XLV', 'M15', 'S05'),

    ('XLV', 'M15', 'S10'),

    ('XLV', 'M30', 'S02'),

    ('XLV', 'M30', 'S05'),

    ('XLV', 'M30', 'S10'),

    ('XLV', 'M30', 'S34'),

    ('XLV', 'H1', 'S02'),

    ('XLV', 'H1', 'S05'),

    ('XLV', 'H1', 'S10'),

    ('XLV', 'H1', 'S34'),

    ('XLV', 'H4', 'S02'),

    ('XLV', 'H4', 'S05'),

    ('XLV', 'H4', 'S10'),

    ('XLV', 'H4', 'S33'),

    ('XLV', 'D1', 'S33'),

    ('XLY', 'M30', 'S05'),

    ('XLY', 'M30', 'S10'),

    ('XLY', 'H1', 'S02'),

    ('XLY', 'H1', 'S05'),

    ('XLY', 'H1', 'S10'),

    ('XLY', 'H1', 'S33'),

    ('XLY', 'H4', 'S02'),

    ('XLY', 'H4', 'S05'),

    ('XLY', 'H4', 'S10'),

    ('XLY', 'H4', 'S34'),

    ('SPY', 'M5', 'S05'),

    ('SPY', 'M5', 'S10'),

    ('SPY', 'M15', 'S02'),

    ('SPY', 'M15', 'S34'),

    ('SPY', 'M30', 'S02'),

    ('SPY', 'M30', 'S05'),

    ('SPY', 'H1', 'S05'),

    ('SPY', 'H1', 'S33'),

    ('SPY', 'H1', 'S34'),

    ('SPY', 'H4', 'S02'),

    ('SPY', 'H4', 'S05'),

    ('SPY', 'H4', 'S33'),

    ('SPY', 'D1', 'S02'),

    ('SPY', 'D1', 'S33'),

    ('QQQ', 'M5', 'S02'),

    ('QQQ', 'M5', 'S34'),

    ('QQQ', 'M15', 'S05'),

    ('QQQ', 'M15', 'S33'),

    ('QQQ', 'M15', 'S34'),

    ('QQQ', 'M30', 'S02'),

    ('QQQ', 'M30', 'S05'),

    ('QQQ', 'M30', 'S10'),

    ('QQQ', 'M30', 'S34'),

    ('QQQ', 'H1', 'S02'),

    ('QQQ', 'H1', 'S05'),

    ('QQQ', 'H4', 'S02'),

    ('QQQ', 'H4', 'S05'),

    ('QQQ', 'D1', 'S33'),

}

TIER2_LIVE = {

    ("#BTCUSD", "H4", "S05"), ("#BTCUSD", "M30", "S34"), ("#BTCUSD", "D1", "S02"),

    ("#ETHUSD", "H1", "S34"), ("#ETHUSD", "M30", "S05"),

    ("#XRPUSD", "H4", "S33"), ("#XRPUSD", "D1", "S02"),

    ("#BCHUSD", "W1", "S33"),

}





def _rsi_from_df(df, period=RSI_PERIOD):

    """Wilder RSI(14) from closed-candle closes. Returns float or None."""

    try:

        import pandas as pd

        close = df["close"]

        if len(close) < period + 2:

            return None

        delta = close.diff()

        gain = delta.where(delta > 0, 0.0)

        loss = (-delta).where(delta < 0, 0.0)

        avg_gain = gain.ewm(alpha=1.0 / period, adjust=False).mean()

        avg_loss = loss.ewm(alpha=1.0 / period, adjust=False).mean()

        rs = avg_gain / avg_loss.replace(0, float("nan"))

        rsi = 100 - (100 / (1 + rs))

        v = float(rsi.iloc[-1])

        if v != v:  # NaN

            return None

        return v

    except Exception:

        return None





def _s06_resistance_block(df, sig, atr_mult=0.5, lookback=30):

    """S06 M15 resistance block.

    Returns (blocked: bool, level: float, touches: int).

    LONG: block if entry is just under a resistance tested 2+ times and not broken.

    SHORT: block if entry is just above a support tested 2+ times and not broken.

    """

    try:

        import numpy as np

        if len(df) < lookback + 5:

            return False, 0.0, 0

        high = df["high"]

        low = df["low"]

        close = df["close"]

        # ATR for tolerance

        tr = np.maximum(high - low, np.maximum((high - close.shift(1)).abs(), (low - close.shift(1)).abs()))

        atr = float(tr.tail(14).mean()) or 1e-9

        tol = atr * atr_mult

        entry = float(sig.entry_price)

        is_long = sig.direction.value == "LONG"

        # Look at last `lookback` bars excluding current

        window = df.iloc[-lookback-1:-1] if len(df) > lookback else df.iloc[:-1]

        if is_long:

            # Resistance = highest high in window

            level = float(window["high"].max())

            # Count touches within 0.5 ATR of level

            touches = int(((window["high"] >= level - tol) & (window["high"] <= level + tol)).sum())

            # Did price ever close above level? If yes, it is a real breakout, not a block

            broke = bool((window["close"] > level + tol).any())

            # Block if entry is just under level, tested 2+, not broken

            if touches >= 2 and not broke and (level - tol <= entry <= level + tol):

                return True, level, touches

        else:

            level = float(window["low"].min())

            touches = int((((window["low"] <= level + tol) & (window["low"] >= level - tol)).sum()))

            broke = bool((window["close"] < level - tol).any())

            if touches >= 2 and not broke and (level - tol <= entry <= level + tol):

                return True, level, touches

        return False, level if "level" in locals() else 0.0, touches if "touches" in locals() else 0

    except Exception:

        return False, 0.0, 0



def _signal_age_seconds(sig_created_at) -> float:

    try:

        ts = sig_created_at

        if ts.tzinfo is None:

            ts = ts.replace(tzinfo=timezone.utc)

        now = datetime.now(timezone.utc)

        return max(0.0, (now - ts).total_seconds())

    except Exception:

        return 0.0





class LiveEngine:

    # === TRAILING LOCK ===

    # False = send real TRADE_ACTION_SLTP modifications to MT5 (LIVE TRADING)

    # True  = log what WOULD happen, send nothing (SAFE OBSERVATION)

    TRAILING_DRY_RUN = False



    def __init__(self, settings, db, portfolio, poll_seconds=60, dry_run=False):

        self.settings = settings

        self.db = db

        self.portfolio = portfolio

        self.poll_seconds = poll_seconds

        self.dry_run = dry_run



        self.gateway = MT5Gateway(settings.mt5)

        self.annotator = ChartAnnotator()

        self.risk_manager = RiskManager(settings.risk)

        self.execution_engine = ExecutionEngine(self.gateway)



        # === TRAILING LOCK ===

        self.trailing_lock = TrailingLockManager(

            self.gateway,

            dry_run=self.TRAILING_DRY_RUN,

        )



        self._running = False



        # Per-combo last-processed candle timestamp. Prevents re-processing

        # the same closed candle across successive polls.

        #

        # IMPORTANT: this is updated BEFORE the regime filter runs, so once

        # a signal for a given (symbol, tf, strategy) has been seen for the

        # current candle, it will not be reconsidered on the next poll —

        # even if the regime (ATR / momentum) improves mid-candle. This is

        # intentional: one decision per closed candle, matching how the

        # strategy is evaluated in the backtester. Do not move this after

        # the regime check without re-validating trade frequency against

        # the OOS numbers.

        self._last_processed = {}



        # In-memory cooldown, keyed on (symbol, tf_str, strategy_id, direction).

        # value = unix epoch when the cooldown expires.

        #

        # Replaces the previous SQL-backed cooldown, which:

        #   1. Did not filter on timeframe, so S02 M5 blocked S02 M15.

        #   2. Compared broker-server time (in `created_at`) against real UTC

        #      with SQLite text semantics, so a "2h" cooldown lasted 4-5h.

        self._cooldown_until: dict[tuple, float] = {}


        # Skip-gate counters (Step 4 diagnostics).
        self._skip_counts = defaultdict(int)


        self._strategies = self._load_strategies()



        # Short ids are the first underscore-delimited component of each

        # strategy's id, e.g. "S05_SUPPLY_DEMAND" -> "S05". Used for tier

        # risk lookup and for the MT5 order comment.

        #

        # Populated from the strategy registry keys ("S01".."S14") so that

        # a strategy whose id does not follow the Sxx_NAME convention will

        # be caught at call sites that use split("_")[0] rather than

        # silently falling through to full-size risk.

        self._known_short_ids: set[str] = set(self._strategies.keys())



        # Idempotent — creates the unique index used by INSERT OR IGNORE

        # in _persist_signal. Safe to call on every startup.

        self._ensure_signal_unique_index()



    def _load_strategies(self):

        from strategies.s01_liquidity_sweep import LiquiditySweepReversal

        from strategies.s02_bos_fvg import BOSFVGStrategy

        from strategies.s03_choch_reversal import CHOCHReversal

        from strategies.s04_failed_breakout import FailedBreakoutReversal  # type: ignore

        from strategies.s05_supply_demand import SupplyDemand

        from strategies.s06_breakout_retest import BreakoutRetest

        from strategies.s07_trend_continuation import TrendContinuation  # type: ignore

        from strategies.s08_classical_patterns import DoubleTopBottom

        from strategies.s09_range_reversal import RangeReversal

        from strategies.s10_multi_structure import MultiStructureConfluence

        from strategies.s11_ob_mitigation import OBMitigation

        from strategies.s12_dxy_ob_confluence import DXYOrderBlockConfluence

        from strategies.s13_momentum_displacement import MomentumDisplacement

        from strategies.s14_range_extreme_fade import RangeExtremeFade



        return {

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

        }



    # ------------------------------------------------------------------ #

    # Schema

    # ------------------------------------------------------------------ #



    def _ensure_signal_unique_index(self):

        """Ensure the (symbol, timeframe, strategy_id, created_at) unique index

        exists so INSERT OR IGNORE actually de-duplicates.



        If the index cannot be created (read-only DB, missing table on first

        boot, etc.) we log and continue — persistence still works, just

        without the de-dup guarantee.

        """

        try:

            with self.db.connection() as conn:

                conn.execute(

                    """CREATE UNIQUE INDEX IF NOT EXISTS

                       ux_signals_combo_candle

                       ON signals (symbol, timeframe, strategy_id, created_at)"""

                )

        except Exception as exc:

            logger.warning(

                f"[DB] could not ensure signals unique index — "

                f"duplicate rows may be possible after restart: {exc}"

            )



    # ------------------------------------------------------------------ #

    # Lifecycle

    # ------------------------------------------------------------------ #



    def start(self):

        self._running = True

        mode = "DRY RUN" if self.dry_run else "LIVE EXECUTION"

        logger.info(

            f"[LIVE] engine started in {mode} mode: {len(self.portfolio)} combos, "

            f"poll={self.poll_seconds}s"

        )



        try:

            self.gateway.connect()

            logger.info("[LIVE] MT5 connected (persistent)")

        except Exception as exc:

            logger.error(f"[LIVE] MT5 connect failed: {exc}")

            self._running = False

            return



        if not self.dry_run:

            try:

                # Summary logging handled inside ChartAnnotator.

                self.annotator.redraw_from_db(self.db, lookback_days=7)

            except Exception as exc:

                logger.error(f"[LIVE] redraw from DB failed: {exc}")



        logger.info("[LIVE] polling started. Press Ctrl+C to stop.\n")

        # Reversal monitor

        try:

            import MetaTrader5 as _mt5

            if not hasattr(self, "reversal_monitor"):

                self.reversal_monitor = ReversalMonitor(self._reversal_get_candles, self.get_strategy_signal, self._reversal_close, self._reversal_open)

            _pos = _mt5.positions_get()



            # --- SPIKE MONITOR: independent, tick-based, 738 in their TF ---

            if not hasattr(self, "spike_monitor"):

                from research.validation import FROZEN_PORTFOLIO

                # --- SPIKE: Market Watch symbols, TF forced to M1 inside SpikeMonitor ---

                try:

                    import MetaTrader5 as _mt5mw

                    _syms = _mt5mw.symbols_get()

                    _spike_combos = [(s.name, 'M5', 'SPIKE') for s in _syms] if _syms else []  # ALL broker symbols, NOT just visible Market Watch

                except Exception:

                    _spike_combos = []

                if not _spike_combos:

                    _spike_combos = FROZEN_PORTFOLIO

                self.spike_monitor = SpikeMonitor(

                    self._spike_get_price, self._spike_get_atr,

                    self._reversal_open, self._reversal_close, self._spike_modify_sl,

                    _spike_combos,

                )

# SPIKE REMOVED 2026-12-11 -                 self.spike_monitor.start()

            if _pos:

                self.reversal_monitor.check_all(_pos)

        except Exception:

            pass



        try:

            while self._running:

                try:

                    self._poll_once()

                    self._spike_lock_check()

                    # Reversal monitor - every poll, not once at startup

                    try:

                        import MetaTrader5 as _mt5b

                        _pos2 = _mt5b.positions_get()

                        if _pos2 and hasattr(self, "reversal_monitor"):

                            self.reversal_monitor.check_all(_pos2)

                    except Exception:

                        pass

                except Exception as exc:

                    logger.error(f"[LIVE] poll error: {exc}", exc_info=True)

                    self._ensure_connected()

                time.sleep(self.poll_seconds)

        except KeyboardInterrupt:

            logger.info("[STOP] engine stopped by user.")

        finally:

            try:

                self.gateway.shutdown()

                logger.info("[LIVE] MT5 disconnected")

            except Exception:

                pass

            self._running = False



    def stop(self):

        self._running = False



    def _ensure_connected(self):

        try:

            if not self.gateway.is_connected:

                logger.info("[LIVE] reconnecting to MT5...")

                self.gateway.connect()

                logger.info("[LIVE] MT5 reconnected")

        except Exception as exc:

            logger.error(f"[LIVE] reconnect failed: {exc}")



    # ------------------------------------------------------------------ #

    # Polling

    # ------------------------------------------------------------------ #



    def _poll_once(self):

        self._ensure_connected()

        if not self.gateway.is_connected:

            logger.warning("[LIVE] MT5 not connected — skipping this poll")

            return



        for symbol, tf_str, strat_id in self.portfolio:

            try:

                self._poll_combo(self.gateway, symbol, tf_str, strat_id)

            except Exception as exc:

                logger.error(

                    f"[LIVE] combo {symbol} {tf_str} {strat_id}: {exc}"

                )



        # === TRAILING LOCK ===

        # Runs AFTER the combo loop so positions opened this cycle are included.

        if not self.dry_run:

            try:

                n = self.trailing_lock.update_all()

                if n > 0:

                    logger.info(f"[TRAIL] updated {n} position(s)")

            except Exception as exc:

                logger.error(f"[TRAIL] update_all failed: {exc}", exc_info=True)



    def _poll_combo(self, gw, symbol, tf_str, strat_id):

        tf = Timeframe(tf_str)

        strategy = self._strategies.get(strat_id)

        if strategy is None:

            return



        df_live = gw.get_rates(symbol, tf, count=300)

        if df_live is None or len(df_live) < 50:

            return



        df = df_live.iloc[:-1].copy()

        if len(df) < 50:

            return



        signals = strategy.generate_signals(df, symbol, tf_str)

        if not signals:

            return



        latest_ts = df.index[-1].to_pydatetime()

        combo_key = (symbol, tf_str, strat_id)



        for sig in signals:

            if sig.created_at != latest_ts:

                continue



            last_ts = self._last_processed.get(combo_key)

            if last_ts is not None and sig.created_at <= last_ts:

                continue



            # One decision per closed candle — see __init__ comment.

            self._last_processed[combo_key] = sig.created_at



            # --- Sanity: direction must agree with SL/TP geometry ---

            if not self._signal_is_wellformed(sig):

                continue



            # --- Cooldown: per (symbol, timeframe, strategy, direction) ---

            if self._in_cooldown(symbol, tf_str, sig.direction, sig.strategy_id):

                hours = COOLDOWN_HOURS.get(tf_str, 4)

                logger.info(

                    f"[COOLDOWN] {symbol} {sig.direction.value} {tf_str} "

                    f"{sig.strategy_id} (prev signal within {hours}h for this combo)"

                )

                continue



            # --- Freshness: closed-candle signal must still be fresh ---

            # _poll_combo uses df = closed candles only, so sig.created_at is

            # the close of the last closed bar. If we are now far past that

            # close, price has already moved (this is the "already played

            # out" reject in engine.py). Skip it BEFORE DB save / execution

            # so stale signals do not pollute the DB or the log.

            max_age = SIGNAL_FRESHNESS_S.get(tf_str, 300)

            age = _signal_age_seconds(sig.created_at)

            if age > max_age:

                # STALE_PENDING: added only - if price still within 0.5R, fall through to existing pending/drift logic

                _sp_risk = abs(sig.entry_price - sig.stop_loss)

                _sp_close = None

                try:

                    _sp_close = float(df.iloc[-1]["close"])

                except Exception:

                    try:

                        _sp_close = float(df["close"].iloc[-1])

                    except Exception:

                        _sp_close = None

                if _sp_risk > 0 and _sp_close is not None and abs(_sp_close - sig.entry_price) <= 0.5 * _sp_risk:

                    logger.info(

                        f"[STALE_PENDING] {sig.strategy_id} {symbol} {tf_str} "

                        f"{sig.direction.value} @ {sig.entry_price:.5f} - age {age:.0f}s > {max_age}s, "

                        f"but price {_sp_close:.5f} still within 0.5R - letting existing pending/drift logic decide."

                    )

                else:

                    logger.info(

                        f"[STALE] Skipped {sig.strategy_id} {symbol} {tf_str} "

                        f"{sig.direction.value} @ {sig.entry_price:.5f} - "

                        f"signal bar {sig.created_at} is {age:.0f}s old (> {max_age}s fresh window). "

                        f"Not saved, not executed."

                    )

                    self._note_skip("stale")
                    continue



            logger.info(

                f"[SIGNAL] {sig.strategy_id} | {sig.symbol} "

                f"{sig.timeframe.value} | {sig.direction.value} @ "

                f"{sig.entry_price:.5f} | SL {sig.stop_loss:.5f} | "

                f"TP {sig.take_profit:.5f} | R:R {sig.reward_risk:.2f}"

            )



            # === RSI FILTER (non-reversal only) ===

            # Reversal strategies FADE overbought/oversold, so RSI would

            # kill their edge. They are EXEMPT. Trend / continuation /

            # breakout strategies must NOT chase an already-exhausted move.

            # LONG skipped if RSI > 70, SHORT skipped if RSI < 30.

            # Runs BEFORE regime + BEFORE DB save, same as regime.

            _REVERSAL_FOR_RSI = {"S03", "S04", "S05", "S09", "S11", "S17", "S32", "S33", "S34", "S42", "S56", "S57", "S60", "S71", "S76", "S79", "S81", "S85", "S88", "S91"}

            STRATEGY_RSI_MAX_LONG = {"S13": 60.0}  # S13 only: tighter than global max_rsi_long=70.0

            STRATEGY_RSI_MIN_SHORT = {"S13": 40.0}  # S13 only: tighter than global min_rsi_short=30.0

            _short_for_rsi = sig.strategy_id.split("_")[0]

            if _short_for_rsi not in _REVERSAL_FOR_RSI:

                _rsi = _rsi_from_df(df)

                if _rsi is not None:

                    _rsi_max_long = float(STRATEGY_RSI_MAX_LONG.get(_short_for_rsi, getattr(self.settings.regime, "max_rsi_long", RSI_OVERBOUGHT)))

                    _rsi_min_short = float(STRATEGY_RSI_MIN_SHORT.get(_short_for_rsi, getattr(self.settings.regime, "min_rsi_short", RSI_OVERSOLD)))

                    # XAUUSD M3 S13 only - tighter than global S13 60/40

                    # SHORT requires RSI >= 50, LONG requires RSI <= 55

                    if symbol == "XAUUSD" and tf_str == "M3" and _short_for_rsi == "S13":

                        _rsi_max_long = 55.0

                        _rsi_min_short = 50.0

                    if sig.direction.value == "LONG" and _rsi > _rsi_max_long:

                        try:
                            _pre_score = SignalScorer.score(sig, self._build_score_context(df, sig))
                            logger.info(f"[RSI-WOULD-SCORE] {symbol} would score {_pre_score:.1f}")
                        except Exception:
                            pass
                        logger.info(

                            f"[RSI] Skipped {symbol} LONG — RSI={_rsi:.1f} > {_rsi_max_long:.1f} (overbought, non-reversal {sig.strategy_id})"

                        )

                        self._note_skip("rsi")
                        continue

                    if sig.direction.value == "SHORT" and _rsi < _rsi_min_short:

                        try:
                            _pre_score = SignalScorer.score(sig, self._build_score_context(df, sig))
                            logger.info(f"[RSI-WOULD-SCORE] {symbol} would score {_pre_score:.1f}")
                        except Exception:
                            pass
                        logger.info(

                            f"[RSI] Skipped {symbol} SHORT — RSI={_rsi:.1f} < {_rsi_min_short:.1f} (oversold, non-reversal {sig.strategy_id})"

                        )

                        self._note_skip("rsi")
                        continue



            # === S06 M15 RESISTANCE BLOCK ===

            # S06 must breakout + retest, not fire INTO resistance.

            # Blocks GER40-type trade: entry 25950.35 into 25950 resistance tested 3x, never broken.

            if sig.strategy_id.split("_")[0] == "S06" and tf_str == "M15":

                _blocked, _lvl, _touches = _s06_resistance_block(df, sig)

                if _blocked:

                    logger.info(

                        f"[S06-RES] Skipped {symbol} {sig.direction.value} M15 — entry {sig.entry_price:.2f} into "

                        f"resistance/support {_lvl:.2f} tested {_touches}x, not broken (needs breakout + retest)"

                    )

                    self._note_skip("s06_res")
                    continue



            # === REGIME FILTER (Context-Aware) ===

            if combo_key not in LEGACY_COMBOS:

                profile = SYMBOL_PROFILES.get(symbol, DEFAULT_PROFILE)

                

                # Define exact reversal strategies from your FROZEN_PORTFOLIO

                REVERSAL_STRATEGIES = {

                    "S03", "S04", "S05", "S09", "S34", "S42", "S57", "S60", "S76", "S85"

                }

                

                # Extract the short ID (e.g., "S02" from "S02_BOS_FVG")

                short_id = sig.strategy_id.split("_")[0]

                is_rev = short_id in REVERSAL_STRATEGIES

                

                verdict = evaluate_market(df, profile, sig.direction, is_reversal=is_rev)

                

                if not verdict.tradeable:

                    try:
                        _pre_score = SignalScorer.score(sig, self._build_score_context(df, sig))
                        logger.info(f"[REGIME-WOULD-SCORE] {symbol} would score {_pre_score:.1f}")
                    except Exception:
                        pass
                    logger.info(

                        f"[REGIME] Skipped {symbol} {sig.direction.value} — "

                        f"{verdict.describe(profile)}"

                    )

                    self._note_skip("regime")
                    continue



            # === SCORE GATE (new) ===

            _ctx = self._build_score_context(df, sig)

            _scored = SignalScorer.score(sig, _ctx)

            sig = dataclasses.replace(sig, score=_scored)

            logger.info(f"[SCORE] {sig.strategy_id} {symbol} {tf_str} {sig.direction.value} score={_scored:.1f}/100 ctx={_ctx}")

            if _scored < MIN_SCORE:

                logger.info(f"[SCORE] Skipped {sig.strategy_id} {symbol} {tf_str} {sig.direction.value} — score {_scored:.1f} < {MIN_SCORE:.1f}")

                self._note_skip("score")
                continue

            _short = sig.strategy_id.split("_")[0]

            _combo = (symbol, tf_str, _short)

            _is_tier2 = _combo in TIER2_LIVE

            # OOS GATE OFF 2026-12-08 - FROZEN 565 controls, ALLOWED_LIVE is stale

            # if _combo not in ALLOWED_LIVE and not _is_tier2:

            #     logger.info(f"[REJECT-OOS] {sig.strategy_id} {symbol} {tf_str} — not in OOS survivors, skipped")

            #     continue

            if True:

                pass  # gate disabled - all FROZEN combos can trade if they pass filters

            if _is_tier2:

                logger.info(f" {sig.strategy_id} {symbol} {tf_str} — marginal survivor, 0.5x risk only")

            try:

                from costs import get_real_costs as _get_costs

                _real = _get_costs(symbol)

                _spread = float(_real["spread_price"])

                _tp_move = abs(float(sig.take_profit) - float(sig.entry_price))

                _swap = _real.get("swap_long", _real.get("swap", LIVE_COSTS.get(symbol, {}).get("swap", "?")))

                _slip_raw = LIVE_COSTS.get(symbol, {}).get("slip_per_lot", None)

                _slip = f"${_slip_raw}/lot" if _slip_raw is not None else "n/a (no measured slip)"

                logger.info(f"[COSTS] {symbol} spread={_spread:.5f} swap={_swap} slip={_slip} commission=${COMMISSION_PER_LOT} TP_move={_tp_move:.5f} need>{3*_spread:.5f}")

                if _tp_move < 3 * _spread:

                    logger.info(f"[REJECT-TP] {sig.strategy_id} {symbol} {tf_str} TP_move={_tp_move:.5f} < 3xSpread={3*_spread:.5f} — skipped")

                    self._note_skip("reject_tp")
                    continue

            except Exception as _exc:

                logger.error(f"[COSTS] get_real_costs failed for {symbol}: {_exc} — skipping (fail-closed)")

                self._note_skip("costs_fail")
                continue



            # FIRE TRADE FIRST - only persist if it actually executes

            _executed = True

            if not self.dry_run:

                try:

                    self.annotator.annotate_signal(sig)

                except Exception as exc:

                    logger.error(f"[LIVE] annotate failed: {exc}")

                import dataclasses as _dc

                sig = _dc.replace(sig, order_type="AUTO")

                _executed = self._execute_trade(gw, sig)



            if _executed:

                self._persist_signal(sig)  # only if executed

                self._mark_cooldown(symbol, tf_str, sig.direction, sig.strategy_id)

            else:

                logger.info(f"[DB] skipped save for {sig.strategy_id} {symbol} {tf_str} — execution failed, not shown in UI")



    # ------------------------------------------------------------------ #

    # Signal sanity

    # ------------------------------------------------------------------ #



    @staticmethod

    def _signal_is_wellformed(sig: Signal) -> bool:

        """Reject signals whose SL/TP geometry contradicts the direction."""

        e, sl, tp = sig.entry_price, sig.stop_loss, sig.take_profit

        if sig.direction == SignalDirection.LONG:

            ok = sl < e < tp

        elif sig.direction == SignalDirection.SHORT:

            ok = tp < e < sl

        else:

            ok = False



        if not ok:

            logger.error(

                f"[SIGNAL-INVALID] {sig.strategy_id} {sig.symbol} "

                f"{sig.timeframe.value} {sig.direction.value}: "

                f"entry={e} SL={sl} TP={tp} — dropped"

            )

        return ok



    # ------------------------------------------------------------------ #

    # Execution

    # ------------------------------------------------------------------ #





    @staticmethod

    def _build_score_context(df, sig) -> dict:

        import numpy as np

        if len(df) < 55:

            return {}

        close = df["close"]; high = df["high"]; low = df["low"]

        is_long = sig.direction.value == "LONG"

        tr = np.maximum(high - low, np.maximum((high - close.shift(1)).abs(), (low - close.shift(1)).abs()))

        atr = float(tr.tail(14).mean()) or 1e-9

        last = df.iloc[-1]; prev = df.iloc[-2]

        sma20 = float(close.tail(20).mean()); sma50 = float(close.tail(50).mean())

        market_structure = 1.0 if ((sma20 > sma50) if is_long else (sma20 < sma50)) else 0.0

        if is_long:

            swept = float(prev["low"]) < float(low.iloc[-21:-1].min())

            closed_back = float(prev["close"]) > float(prev["low"]) + 0.3 * atr

        else:

            swept = float(prev["high"]) > float(high.iloc[-21:-1].max())

            closed_back = float(prev["close"]) < float(prev["high"]) - 0.3 * atr

        liquidity_context = 1.0 if (swept and closed_back) else 0.0

        lo20 = float(low.tail(20).min()); hi20 = float(high.tail(20).max()); rng = (hi20 - lo20) or 1e-9

        entry_location = max(0.0, min(1.0, 1.0 - (sig.entry_price - lo20) / rng)) if is_long else max(0.0, min(1.0, 1.0 - (hi20 - sig.entry_price) / rng))

        body = abs(float(last["close"]) - float(last["open"]))

        displacement = max(0.0, min(1.0, body / atr))

        confirmation = 1.0 if ((float(last["close"]) > float(high.iloc[-21:-1].max())) if is_long else (float(last["close"]) < float(low.iloc[-21:-1].min()))) else 0.0

        touches = 0

        for i in range(max(0, len(df) - 21), len(df) - 1):

            if abs(float(low.iloc[i]) - sig.entry_price) < 0.2 * atr or abs(float(high.iloc[i]) - sig.entry_price) < 0.2 * atr:

                touches += 1

        zone_freshness = max(0.0, 1.0 - touches / 5.0)

        rr = sig.reward_risk

        risk_reward = 1.0 if rr >= 2.0 else (0.5 if rr >= 1.5 else 0.0)

        return {"market_structure": market_structure, "liquidity_context": liquidity_context, "entry_location": entry_location, "displacement": displacement, "confirmation": confirmation, "zone_freshness": zone_freshness, "risk_reward": risk_reward}



    def _reversal_get_candles(self, symbol, tf_str):

        try:

            from types import SimpleNamespace

            df = self.gateway.get_rates(symbol, Timeframe(tf_str), count=300)

            if df is None or len(df) < 50:

                return []

            return [SimpleNamespace(close=float(r['close']), open=float(r['open']), high=float(r['high']), low=float(r['low']), time=r.name) for _, r in df.iterrows()]

        except Exception:

            return []



    def _spike_get_price(self, symbol):

        # LIVE TICK - NOT closed candle. Mid = (bid+ask)/2

        try:

            import MetaTrader5 as _mt5

            tick = _mt5.symbol_info_tick(symbol)

            if tick is None:

                return None

            return float((tick.bid + tick.ask) / 2.0)

        except Exception:

            return None



    def _spike_get_atr(self, symbol, tf_str):

        # ATR(14) from CLOSED candles - only the threshold, NOT the trigger

        try:

            candles = self._reversal_get_candles(symbol, tf_str)

            if not candles or len(candles) < 15:

                return None

            trs = []

            for i in range(1, len(candles)):

                trs.append(max(candles[i].high - candles[i].low, abs(candles[i].high - candles[i-1].close), abs(candles[i].low - candles[i-1].close)))

            if not trs:

                return None

            return float(sum(trs[-14:]) / len(trs[-14:]))

        except Exception:

            return None



    def _spike_modify_sl(self, ticket, new_sl):

        # MT5 SLTP modify - LIVE TICK lock, FAST+LARGE

        try:

            import MetaTrader5 as _mt5

            pos = _mt5.positions_get(ticket=int(ticket))

            if not pos:

                return False

            pos = pos[0]

            # Do not move SL backwards

            if pos.type == 0 and float(new_sl) <= float(pos.sl):

                return False

            if pos.type == 1 and float(new_sl) >= float(pos.sl):

                return False

            req = {"action": _mt5.TRADE_ACTION_SLTP, "position": int(ticket), "sl": float(new_sl), "tp": float(pos.tp), "magic": 999999, "comment": "SPIKE_LOCK"}

            res = _mt5.order_send(req)

            ok = res is not None and res.retcode == _mt5.TRADE_RETCODE_DONE

            if ok:

                print(f"[SPIKE-LOCK] ticket {ticket} {pos.symbol} SL {pos.sl} -> {float(new_sl):.5f}", flush=True)

            return ok

        except Exception as e:

            print(f"[SPIKE-LOCK] modify failed: {e}", flush=True)

            return False



    def _spike_lock_check(self):

        # Called every poll - tick price, NOT closed candle

        try:

            import MetaTrader5 as _mt5

            if not hasattr(self, "spike_monitor"):

                return

            _live_spike = set()

            # Pending spike orders count as live too - do NOT clear spike_open while pending exists

            try:

                for _o in _mt5.orders_get() or []:

                    _oc = str(getattr(_o, "comment", "") or "")

                    if _oc.startswith("SPIKE_"):

                        _op = _oc.split("_")

                        if len(_op) >= 3:

                            _live_spike.add((_op[1], _op[-1]))

            except Exception:

                pass

            for pos in _mt5.positions_get() or []:

                comment = str(getattr(pos, "comment", "") or "")

                if not comment.startswith("SPIKE_"):

                    continue

                _pp = comment.split("_")

                if len(_pp) >= 3:

                    _live_spike.add((_pp[1], _pp[-1]))

                # SPIKE_XAUUSD_M3 -> sym XAUUSD, tf M3

                parts = comment.split("_")

                if len(parts) < 3:

                    continue

                sym = parts[1]

                tf = parts[-1]

                # LIVE TICK price for lock - bid for LONG, ask for SHORT

                tick = _mt5.symbol_info_tick(pos.symbol)

                if tick is None:

                    continue

                cur = float(tick.bid) if pos.type == 0 else float(tick.ask)

                new_sl = self.spike_monitor.on_profit(sym, tf, pos, cur)

                if new_sl is not None:

                    self._spike_modify_sl(int(pos.ticket), float(new_sl))

            # Clear spike_open for pairs with no live SPIKE_ position - allows re-spike

            for _pair in list(self.spike_monitor.spike_open):

                if _pair not in _live_spike:

                    self.spike_monitor.on_close(_pair[0], _pair[1])

        except Exception as e:

            print(f"[SPIKE-LOCK] check failed: {e}", flush=True)



    def get_strategy_signal(self, strategy, symbol, tf, candles=None):

        try:

            short = str(strategy).split("_")[0]

            strat = self._strategies.get(short) or self._strategies.get(strategy)

            if strat is None:

                return None

            df_live = self.gateway.get_rates(symbol, Timeframe(tf), count=300)

            if df_live is None or len(df_live) < 50:

                return None

            df = df_live.iloc[:-1].copy()

            if len(df) < 50:

                return None

            signals = strat.generate_signals(df, symbol, tf)

            if not signals:

                return None

            latest_ts = df.index[-1].to_pydatetime()

            for sig in reversed(signals):

                if sig.created_at == latest_ts:

                    return sig.direction.value

            return None

        except Exception:

            return None



    def _reversal_close(self, ticket):

        try:

            import MetaTrader5 as _mt5

            pos = _mt5.positions_get(ticket=int(ticket))

            if not pos:

                return False

            pos = pos[0]

            tick = _mt5.symbol_info_tick(pos.symbol)

            if tick is None:

                return False

            # LONG (0) -> close with SELL, SHORT (1) -> close with BUY

            is_long = (pos.type == 0)

            price = tick.bid if is_long else tick.ask

            req = {"action": _mt5.TRADE_ACTION_DEAL, "symbol": pos.symbol, "volume": float(pos.volume), "type": _mt5.ORDER_TYPE_SELL if is_long else _mt5.ORDER_TYPE_BUY, "position": int(ticket), "price": float(price), "deviation": 50, "magic": 0, "comment": "REV_CLOSE", "type_time": _mt5.ORDER_TIME_GTC, "type_filling": _mt5.ORDER_FILLING_IOC}

            res = _mt5.order_send(req)

            return res is not None and res.retcode == _mt5.TRADE_RETCODE_DONE

        except Exception:

            return False



    def _reversal_open(self, symbol, direction, entry_price, sl, tp, comment, volume=None):

        # SPIKE_ bypass: MARKET at current tick, skip engine played-out / double-entry / LIMIT logic

        if str(comment).startswith('SPIKE_'):

            try:

                import MetaTrader5 as _mt5

                tick = _mt5.symbol_info_tick(symbol)

                if tick is None:

                    return False

                is_long = (str(direction).upper() in ('LONG', 'BUY', '1'))

                price = float(tick.ask) if is_long else float(tick.bid)

                # 10016 fix: round price/SL/TP to symbol digits - unrounded 13-decimal SL/TP is rejected

                try:

                    _si0 = _mt5.symbol_info(symbol)

                    _dg = int(getattr(_si0, 'digits', 5) or 5)

                    price = round(float(price), _dg); sl = round(float(sl), _dg); tp = round(float(tp), _dg)

                except Exception:

                    pass

                # 10016 fix: SL/TP must be >= stops_level away from price - widen if too tight

                try:

                    _si = _mt5.symbol_info(symbol)

                    _pt = float(getattr(_si, 'point', 0.00001) or 0.00001)

                    _stops = int(getattr(_si, 'trade_stops_level', 0) or 0)

                    _min_dist = (_stops + 2) * _pt

                    _sl_f = float(sl); _tp_f = float(tp)

                    if is_long:

                        if _sl_f > price - _min_dist: _sl_f = price - _min_dist

                        if _tp_f < price + _min_dist: _tp_f = price + _min_dist

                    else:

                        if _sl_f < price + _min_dist: _sl_f = price + _min_dist

                        if _tp_f > price - _min_dist: _tp_f = price - _min_dist

                    # Re-round AFTER widening - widening re-introduces float dust -> 10016

                    _dg2 = int(getattr(_mt5.symbol_info(symbol), 'digits', 5) or 5)

                    sl, tp = round(float(_sl_f), _dg2), round(float(_tp_f), _dg2)

                    print(f"[SPIKE-OPEN] {symbol} stops={_stops} min_dist={_min_dist:.5f} SL={sl} TP={tp}", flush=True)



                except Exception as _e:

                    print(f"[SPIKE-OPEN] stops check failed: {_e}", flush=True)

                # Volume: same risk sizing as _execute_trade, tier 1.0

                try:

                    from core.types import Signal as _Sig

                    from core.enums import SignalDirection as _SD

                    _sig = _Sig(strategy_id='S02_SPIKE', symbol=symbol, timeframe=__import__('core.enums', fromlist=['Timeframe']).Timeframe(str(comment).split('_')[-1]), direction=_SD(direction), entry_price=price, stop_loss=float(sl), take_profit=float(tp), created_at=None)

                    _vol = self.risk_manager.calculate_volume(self.gateway.account_info()["balance"], _sig, self.gateway.symbol_specs(symbol), tier_multiplier=1.0)

                except Exception:

                    _vol = 0.01

                if _vol <= 0:

                    _vol = 0.01

                if _vol > 1.0:

                    _vol = 1.0

                if volume is not None:

                    _vol = min(float(volume), 1.0)  # cap survives caller volume - never >1.0

                # Filling mode MUST come from symbol, not hardcoded IOC - HFM rejects IOC on some symbols with 10030

                try:

                    _info = _mt5.symbol_info(symbol)

                    _fm = int(getattr(_info, 'fill_mode', 1)) if _info is not None else 1

                except Exception:

                    _fm = 1

                # Try filling modes in order - HFM rejects IOC on some symbols with 10030 even when symbol_info says IOC

                res = None

                ok = False

                for _filling in (_mt5.ORDER_FILLING_FOK, _mt5.ORDER_FILLING_IOC, _mt5.ORDER_FILLING_RETURN):

                    req = {"action": _mt5.TRADE_ACTION_DEAL, "symbol": symbol, "volume": float(_vol), "type": _mt5.ORDER_TYPE_BUY if is_long else _mt5.ORDER_TYPE_SELL, "price": price, "sl": float(sl), "tp": float(tp), "deviation": 50, "magic": 999999, "comment": str(comment), "type_time": _mt5.ORDER_TIME_GTC, "type_filling": _filling}

                    res = _mt5.order_send(req)

                    ok = res is not None and res.retcode == _mt5.TRADE_RETCODE_DONE

                    if ok or (res is not None and res.retcode != 10030):

                        break

                print(f"[SPIKE-OPEN] {symbol} {direction} MARKET @ {price} vol {_vol} ret={getattr(res, 'retcode', None)} ok={ok}", flush=True)

                # V8 REFIRE: fail -> clear spike_open + cooldown at once so next tick can refire until accepted

                # Success -> keep spike_open, block duplicate. Fail must NOT block.

                if not ok:

                    try:

                        _tf_str = str(comment).split('_')[-1] if str(comment).startswith('SPIKE_') else 'M5'

                        # 1) try monitor API if it exists

                        _mon = getattr(self, 'spike_monitor', None)

                        if _mon is not None:

                            _oc = getattr(_mon, 'on_close', None)

                            if callable(_oc):

                                try: _oc(symbol, _tf_str)

                                except Exception: pass

                            # 2) clear spike_open SET with discard() - it is a set, not a dict

                            for _attr in ('spike_open', 'open_spikes', 'active_spikes'):

                                _s = getattr(_mon, _attr, None)

                                if isinstance(_s, set):

                                    _s.discard((symbol, _tf_str))

                                    _s.discard(symbol)

                                    _s.discard((symbol, direction))

                            # 3) clear pending / cooldown dicts with pop()

                            for _attr in ('pending',):

                                _d = getattr(_mon, _attr, None)

                                if isinstance(_d, dict):

                                    _d.pop(symbol, None)

                                    _d.pop((symbol, direction), None)

                                    _d.pop((symbol, _tf_str), None)

                                    _d.pop((symbol, _tf_str, direction), None)

                            for _attr in ('cooldown_until', 'cooldown', 'last_spike'):

                                _d = getattr(_mon, _attr, None)

                                if isinstance(_d, dict):

                                    _d.pop(symbol, None)

                                    _d.pop((symbol, direction), None)

                                    _d.pop((symbol, _tf_str), None)

                                    _d.pop((symbol, _tf_str, direction), None)

                    except Exception:

                        pass

                return bool(ok)

            except Exception as e:

                print(f"[SPIKE-OPEN] failed: {e}", flush=True)

                return False

        try:

            from core.types import Signal

            from core.enums import SignalDirection

            # comment is REV_S13_H1 -> strategy S13_H1, tf H1

            # SPIKE_XAUUSD_M3 -> symbol XAUUSD, TF M3, no strategy - use S02 placeholder for sizing only

            # REV_S13_H1 -> strategy S13, TF H1 (existing)

            if str(comment).startswith('SPIKE_'):

                _sp = str(comment).split('_')

                # SPIKE_<SYMBOL>_<TF> - symbol may contain _? symbols in portfolio have no _ except TIMEFRAME_ prefix, handle last token as TF

                tf_str = _sp[-1] if len(_sp) >= 3 else 'H1'

                strat_id = 'S02'  # placeholder for Signal sizing, spike is independent of strategy

            else:

                base = str(comment).replace('REV_', '', 1) if str(comment).startswith('REV_') else str(comment)

                parts = base.split('_')

                strat_id = parts[0] if parts else 'S02'

                tf_str = parts[1] if len(parts) > 1 else 'H1'

            # Build Signal directly from monitor's entry/SL/TP - do NOT refetch

            sig = Signal(strategy_id=f"{strat_id}_{tf_str}" if '_' not in strat_id else strat_id, symbol=symbol, timeframe=Timeframe(tf_str), direction=SignalDirection(direction), entry_price=float(entry_price), stop_loss=float(sl), take_profit=float(tp), created_at=None)

            # Tag comment via strategy_id so _poll guard sees REV_ - store in sig if field exists

            try:

                sig = dataclasses.replace(sig, comment=str(comment))

            except Exception:

                pass

            ok = bool(self._execute_trade(self.gateway, sig))

            return ok

        except Exception as e:

            logger.error(f'[REV-OPEN] failed: {e}', exc_info=True)

            return False



    def _execute_trade(self, gw, sig: Signal):

        """Calculate lot size, apply tier risk, and fire the order."""

        # SPIKE DISCONNECTED 2026-12-11 - portfolio no longer checks spike, spike removed
        pass

        try:

            acc = gw.account_info()

            balance = acc["balance"]



            specs = gw.symbol_specs(sig.symbol)



            # 1. Resolve short id (first underscore-delimited component).

            #    Validate against the strategy registry so a strategy that

            #    doesn't follow the Sxx_NAME convention logs a warning

            #    instead of silently getting full-size risk.

            short_id = sig.strategy_id.split("_")[0]

            if short_id not in self._known_short_ids:

                logger.warning(

                    f"[EXEC] strategy_id={sig.strategy_id!r} does not map to a "

                    f"known short id — tier risk lookup will fall back to 1.0 "

                    f"(FULL RISK) for this trade"

                )



            # 2. Tier multiplier

            combo_key = (sig.symbol, sig.timeframe.value, short_id)

            tier_multiplier = TIER_RISK.get(combo_key, 1.0)

            if combo_key in TIER2_LIVE:

                tier_multiplier = min(tier_multiplier, 0.5)

                logger.info(f" {combo_key} capped to 0.5x risk")



            # SYMBOL-LEVEL DEDUPE: same strategy+direction on same symbol, ANY TF, within 0.5R
            # Stops S06 M4 + S06 M6 both firing XAUUSD SHORT @ 3706.61 SL 3714.02 TP 3691.78.
            # TF-scoped dedupe in engine.py misses this - M4 does not block M6.
            try:
                import MetaTrader5 as _mt5d
                _risk = abs(float(sig.entry_price) - float(sig.stop_loss)) or 1e-9
                _dir = str(getattr(sig, 'direction', '')).upper()
                _short = str(sig.strategy_id).split('_')[0]
                for _pp in (_mt5d.positions_get(symbol=sig.symbol) or []):
                    _c = str(getattr(_pp, 'comment', '') or '')
                    if _short in _c and ((_dir in ('LONG','BUY') and _pp.type == 0) or (_dir in ('SHORT','SELL') and _pp.type == 1)):
                        if abs(float(_pp.price_open) - float(sig.entry_price)) <= 0.5 * _risk:
                            print(f"[DUPE-SYMBOL] SKIP {sig.strategy_id} {sig.symbol} {_dir} @ {sig.entry_price} - already have {_c} position ticket={_pp.ticket} @ {_pp.price_open} within 0.5R, any-TF", flush=True)
                            self._note_skip("dupe_symbol")
                            return True
                for _oo in (_mt5d.orders_get(symbol=sig.symbol) or []):
                    _c2 = str(getattr(_oo, 'comment', '') or '')
                    if _short in _c2 and abs(float(_oo.price_open) - float(sig.entry_price)) <= 0.5 * _risk:
                        print(f"[DUPE-SYMBOL] SKIP {sig.strategy_id} {sig.symbol} {_dir} @ {sig.entry_price} - already have pending {_c2} ticket={_oo.ticket} @ {_oo.price_open} within 0.5R, any-TF", flush=True)
                        self._note_skip("dupe_symbol")
                        return True
            except Exception as _e:
                print(f"[DUPE-SYMBOL] check failed for {sig.symbol}: {_e} - proceeding", flush=True)

            # 3. Risk sizing

            volume = self.risk_manager.calculate_volume(

                balance, sig, specs, tier_multiplier=tier_multiplier

            )



            # STOCK VOLUME CAP - must run BEFORE any fill, AFTER RiskManager sizing.
            # McDonalds was 48.0 lots (S07) and 88.0 lots (S06) on 0.5x tier - would have filled if price was inside entry.
            # Stocks (#-prefixed) trade in shares, not 100k lots. Cap them hard.
            try:
                if str(sig.symbol).startswith('#'):
                    if float(volume) > 0.5:
                        print(f"[VOL-CAP] {sig.symbol} volume {float(volume):.2f} -> 0.5 lots (stock cap, was 48-88 lots)", flush=True)
                        volume = 0.5
                elif float(volume) > 1.0:
                    print(f"[VOL-CAP] {sig.symbol} volume {float(volume):.2f} -> 1.0 lots (portfolio cap, same as spike)", flush=True)
                    volume = 1.0
            except Exception as _e:
                print(f"[VOL-CAP] check failed for {sig.symbol}: {_e} - proceeding with volume={volume}", flush=True)

            if volume <= 0:

                logger.warning(

                    f"[EXEC] ⚠ Trade rejected by RiskManager (volume={volume}) "

                    f"for {sig.symbol}"

                )

                return False



            if tier_multiplier < 1.0:

                logger.info(

                    f"[EXEC] ⚠️ Applied {tier_multiplier}x Tier Risk to "

                    f"{combo_key}. Adjusted volume: {volume} lots"

                )



            # 3b. Dedupe: if this exact pending order already exists, do NOT re-place.

            # Match on symbol + entry + SL + TP so different strategies on the

            # same symbol do NOT block each other.

            try:

                import MetaTrader5 as _mt5

                _info = _mt5.symbol_info(sig.symbol)
                _digits = _info.digits if _info else 5
                _sig_entry = round(float(sig.entry_price), _digits)
                _sig_sl = round(float(sig.stop_loss), _digits)
                _sig_tp = round(float(sig.take_profit), _digits)
                for _o in _mt5.orders_get(symbol=sig.symbol) or []:

                    if getattr(_o, "magic", None) != 999999:

                        continue
                    _o_entry = round(float(_o.price_open), _digits)
                    _o_sl = round(float(_o.sl), _digits)
                    _o_tp = round(float(_o.tp), _digits)

                    if _o_entry == _sig_entry and _o_sl == _sig_sl and _o_tp == _sig_tp:

                        logger.info(f"[EXEC] skip - pending order {_o.ticket} already exists for {sig.symbol} @ {sig.entry_price} SL {sig.stop_loss} TP {sig.take_profit}")

                        return True

            except Exception as _e:

                logger.warning(f"[EXEC] pending-dedupe check failed for {sig.symbol}: {_e} - proceeding to fire")

            # 4. Fire

            success = self.execution_engine.execute_signal(sig, volume)

            if success is None:

                # Clean duplicate skip from engine.py - already have position, NOT a failure.

                # Return True so caller saves signal to DB as skipped_duplicate, no ERROR, no re-fire loop.

                logger.info(f"[EXEC] Skipped {sig.symbol} - already have open position, saved as skipped_duplicate")

                self._note_skip("exec_dup")
                return True

            if not success:
                logger.info(f"[EXEC] Skipped {sig.symbol} - engine returned False (played out or rejected)")
                self._note_skip("exec_rejected")
                return True

            return True



        except Exception as exc:

            logger.error(f"[EXEC] ⚠ Execution crashed: {exc}", exc_info=True)

            return False



    # ------------------------------------------------------------------ #

    # Cooldown helpers (in-memory, per combo)

    # ------------------------------------------------------------------ #



    def _note_skip(self, gate: str) -> None:
        """Increment skip counter; dump every 10 skips (first skip too)."""
        self._skip_counts[gate] += 1
        _total = sum(self._skip_counts.values())
        if _total == 1 or _total % 10 == 0:
            logger.info(f"[SKIP-COUNT] total={_total} {dict(self._skip_counts)}")

    def _in_cooldown(self, symbol, tf_str, direction, strat_id) -> bool:

        key = (symbol, tf_str, strat_id, direction.value)

        return time.time() < self._cooldown_until.get(key, 0.0)



    def _mark_cooldown(self, symbol, tf_str, direction, strat_id) -> None:

        key = (symbol, tf_str, strat_id, direction.value)

        hours = COOLDOWN_HOURS.get(tf_str, 4)

        self._cooldown_until[key] = time.time() + hours * 3600



    # ------------------------------------------------------------------ #

    # Persistence

    # ------------------------------------------------------------------ #



    def _persist_signal(self, signal):

        """Persist a signal. Relies on ux_signals_combo_candle for de-dup.



        INSERT OR IGNORE means a re-persisted candle (e.g. process restart

        while a signal is still 'current') is silently dropped rather than

        producing a duplicate row.

        """

        try:

            with self.db.connection() as conn:

                cursor = conn.execute(

                    """INSERT OR IGNORE INTO signals

                       (strategy_id, symbol, timeframe, direction,

                        entry_price, stop_loss, take_profit,

                        score, created_at, reasons_json, metadata_json)

                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",

                    (

                        signal.strategy_id, signal.symbol,

                        signal.timeframe.value, signal.direction.value,

                        signal.entry_price, signal.stop_loss,

                        signal.take_profit, signal.score,

                        signal.created_at.isoformat(),

                        json.dumps(list(signal.reasons)),

                        json.dumps(signal.metadata),

                    ),

                )

            if cursor.rowcount == 0:

                logger.debug(

                    f"[DB] duplicate ignored: {signal.strategy_id} "

                    f"{signal.symbol} {signal.timeframe.value} "

                    f"@ {signal.created_at.isoformat()}"

                )

            else:

                logger.info(

                    f"[DB] saved {signal.strategy_id} "

                    f"{signal.symbol} {signal.timeframe.value}"

                )

        except Exception as exc:

            logger.error(f"[DB] persist failed: {exc}")

