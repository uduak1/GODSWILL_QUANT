import pandas as pd
import logging
from core.enums import SignalDirection
from strategies.base import BaseStrategy
from risk_management.engine import RiskManager
from backtesting.types import CompletedTrade, BacktestResult, ActiveTrade

logger = logging.getLogger("godswill.backtesting")


class Backtester:
    def __init__(
        self,
        strategy: BaseStrategy,
        risk_manager: RiskManager,
        initial_balance: float = 10000.0,
        spread_pips: float = 0.0,
        commission_per_lot_roundtrip: float = 2.0,
        slippage_ticks: float = 0.5,
        swap_per_lot_per_night: float = 0.0,
        max_gap_pct: float = 0.005,
        tier_multiplier: float = 1.0,
        use_trailing_lock: bool = False,
        legacy_combos: set = None,
    ):
        self.strategy = strategy
        self.risk_manager = risk_manager
        self.initial_balance = initial_balance
        self.spread = spread_pips
        self.commission = commission_per_lot_roundtrip
        self.slippage_ticks = slippage_ticks
        self.swap_per_lot_per_night = swap_per_lot_per_night
        self.max_gap_pct = max_gap_pct
        self.tier_multiplier = tier_multiplier
        self.use_trailing_lock = use_trailing_lock
        
        # Store the legacy combos list
        self.legacy_combos = legacy_combos if legacy_combos is not None else set()

        from execution.trailing_lock import (
            SYMBOL_PROFILES, DEFAULT_PROFILE, is_market_tradeable
        )
        self._trail_profiles = SYMBOL_PROFILES
        self._trail_default = DEFAULT_PROFILE
        self._is_market_tradeable = is_market_tradeable

        if use_trailing_lock:
            from execution.trailing_lock import (
                compute_state, compute_lock_distance_price, compute_new_tp_price,
            )
            self._trail_compute_state = compute_state
            self._trail_compute_lock = compute_lock_distance_price
            self._trail_compute_tp = compute_new_tp_price

    def run(self, df, symbol, symbol_specs, timeframe="H1"):
        all_signals = self.strategy.generate_signals(df, symbol, timeframe)
        signal_map = {sig.created_at: sig for sig in all_signals}

        balance = self.initial_balance
        equity_curve = [balance]
        completed_trades = []
        active_trade = None
        pending_order = None

        tick_size = symbol_specs.get("tick_size", 0.01)
        tick_value = symbol_specs.get("tick_value", 1.0)

        for i in range(10, len(df)):
            current_candle = df.iloc[i]
            current_time = df.index[i].to_pydatetime()

            if pending_order is not None and active_trade is None:
                sig, placed_at = pending_order
                filled, fill_price = self._try_limit_fill(sig, current_candle)

                if filled:
                    volume = self.risk_manager.calculate_volume(
                        balance, sig, symbol_specs,
                        tier_multiplier=self.tier_multiplier
                    )
                    if volume > 0:
                        shift = fill_price - sig.entry_price
                        active_trade = ActiveTrade(
                            signal=sig, volume=volume, entry_time=current_time,
                            entry_price=fill_price, stop_loss=sig.stop_loss + shift,
                            take_profit=sig.take_profit + shift, direction=sig.direction,
                        )
                        if self.use_trailing_lock:
                            active_trade._original_sl = active_trade.stop_loss
                    pending_order = None
                elif i - placed_at > self._bars_for_24h(timeframe):
                    pending_order = None

            if active_trade is not None:
                hit_sl, hit_tp = self._check_sl_tp_hit(active_trade, current_candle)
                if hit_sl or hit_tp:
                    exit_price = (active_trade.stop_loss if hit_sl else active_trade.take_profit)
                    reason = "STOP_LOSS" if hit_sl else "TAKE_PROFIT"
                    price_diff = abs(exit_price - active_trade.entry_price)
                    money_pnl = (price_diff / tick_size) * tick_value * active_trade.volume
                    if reason == "STOP_LOSS":
                        money_pnl = -money_pnl

                    spread_cost = (self.spread / tick_size) * tick_value * active_trade.volume
                    commission_cost = self.commission * active_trade.volume
                    slippage_cost = (2 * self.slippage_ticks * tick_value * active_trade.volume)
                    # SWAP - was $0 before, now real $10/lot/night from MT5
                    nights = (current_time.date() - active_trade.entry_time.date()).days
                    if nights < 0:
                        nights = 0
                    swap_cost = self.swap_per_lot_per_night * active_trade.volume * nights
                    money_pnl -= (spread_cost + commission_cost + slippage_cost + swap_cost)
                    balance += money_pnl

                    completed_trades.append(CompletedTrade(
                        symbol=symbol, direction=active_trade.direction,
                        entry_time=active_trade.entry_time, exit_time=current_time,
                        entry_price=active_trade.entry_price, exit_price=exit_price,
                        volume=active_trade.volume, pnl=money_pnl, reason=reason,
                    ))
                    active_trade = None
                    equity_curve.append(balance)

            # === TRAILING LOCK ===
            if active_trade is not None and self.use_trailing_lock:
                # Split the strategy ID to get just "S05" instead of "S05_SUPPLY_DEMAND"
                short_id = active_trade.signal.strategy_id.split("_")[0]
                combo_key = (symbol, timeframe, short_id)
                if combo_key not in self.legacy_combos:
                    try:
                        self._apply_trailing_lock(active_trade, df, i, symbol_specs, symbol)
                    except Exception as exc:
                        logger.error(f"[BACKTEST-TRAIL] {symbol} bar {i}: {exc}")

            if active_trade is None and pending_order is None and current_time in signal_map:
                latest_signal = signal_map[current_time]
                approved, _reason = self.risk_manager.approve_trade(
                    latest_signal, current_open_positions=0, daily_pnl_pct=0.0)
                if approved:
                    # Split the strategy ID to get just "S05"
                    short_id = latest_signal.strategy_id.split("_")[0]
                    combo_key = (symbol, timeframe, short_id)
                    
                    # === REGIME FILTER ===
                    if combo_key not in self.legacy_combos:
                        profile = self._trail_profiles.get(symbol, self._trail_default)
                        df_slice = df.iloc[:i + 1]
                        if not self._is_market_tradeable(df_slice, profile, latest_signal.direction):
                            continue  
                        
                    pending_order = (latest_signal, i)

        winning = [t for t in completed_trades if t.pnl > 0]
        losing = [t for t in completed_trades if t.pnl <= 0]
        gross_profit = sum(t.pnl for t in winning)
        gross_loss = abs(sum(t.pnl for t in losing))
        profit_factor = (gross_profit / gross_loss if gross_loss > 0 else float("inf") if gross_profit > 0 else 0.0)

        peak = equity_curve[0]
        max_dd = 0.0
        for value in equity_curve:
            if value > peak: peak = value
            dd = (peak - value) / peak * 100
            if dd > max_dd: max_dd = dd

        return BacktestResult(
            strategy_id=self.strategy.strategy_id, initial_balance=self.initial_balance,
            final_balance=balance, total_trades=len(completed_trades),
            winning_trades=len(winning), losing_trades=len(losing),
            profit_factor=profit_factor, max_drawdown_pct=max_dd,
            equity_curve=equity_curve, trades=completed_trades,
        )

    def _apply_trailing_lock(self, trade, df, i, specs, symbol):
        profile = self._trail_profiles.get(symbol, self._trail_default)
        min_bars = max(profile.atr_period, profile.momentum_lookback) + 5
        if i + 1 < min_bars:
            return

        df_slice = df.iloc[:i + 1]
        state = self._trail_compute_state(df_slice, profile, trade.direction)
        if state is None:
            return

        entry = float(trade.entry_price)
        original_sl = getattr(trade, "_original_sl", float(trade.stop_loss))
        risk = abs(entry - original_sl)
        if risk <= 0:
            return

        current_price = float(df.iloc[i]["close"])
        direction = trade.direction
        unreal = ((current_price - entry) if direction == SignalDirection.LONG
                  else (entry - current_price))
        unrealized_R = unreal / risk
        if unrealized_R < 0:
            return

        point = specs.get("point", specs.get("tick_size", 0.0001))
        stops_level = specs.get("stops_level", 0)
        min_dist = (stops_level + 3) * point
        if min_dist <= 0:
            min_dist = point

        current_sl = float(trade.stop_loss)
        current_tp = float(trade.take_profit)

        if unrealized_R >= profile.breakeven_R:
            be_sl = (entry + min_dist if direction == SignalDirection.LONG
                     else entry - min_dist)
            if direction == SignalDirection.LONG and (current_sl == 0 or current_sl < be_sl):
                current_sl = be_sl
            elif direction == SignalDirection.SHORT and (current_sl == 0 or current_sl > be_sl):
                current_sl = be_sl

        if unrealized_R >= profile.profit_trigger_R:
            lock = self._trail_compute_lock(state, profile)
            if direction == SignalDirection.LONG:
                candidate = current_price - lock
                if current_sl == 0 or candidate > current_sl + profile.min_sl_move_points * point:
                    current_sl = candidate
            else:
                candidate = current_price + lock
                if current_sl == 0 or candidate < current_sl - profile.min_sl_move_points * point:
                    current_sl = candidate

        new_tp = current_tp
        if current_tp > 0:
            cand = self._trail_compute_tp(
                current_tp=current_tp, entry=entry, original_sl=original_sl,
                current_price=current_price, direction=direction,
                state=state, profile=profile,
            )
            if cand is not None:
                if direction == SignalDirection.LONG and cand > current_tp + profile.min_tp_move_points * point:
                    new_tp = cand
                elif direction == SignalDirection.SHORT and cand < current_tp - profile.min_tp_move_points * point:
                    new_tp = cand

        if direction == SignalDirection.LONG:
            if current_sl > 0 and current_price - current_sl < min_dist:
                current_sl = current_price - min_dist
            if new_tp > 0 and new_tp - current_price < min_dist:
                new_tp = current_price + min_dist
        else:
            if current_sl > 0 and current_sl - current_price < min_dist:
                current_sl = current_price + min_dist
            if new_tp > 0 and current_price - new_tp < min_dist:
                new_tp = current_price - min_dist

        if direction == SignalDirection.LONG:
            if current_sl > 0 and current_sl > trade.stop_loss:
                trade.stop_loss = current_sl
        else:
            if current_sl > 0 and current_sl < trade.stop_loss:
                trade.stop_loss = current_sl

        if direction == SignalDirection.LONG:
            if new_tp > 0 and new_tp > trade.take_profit:
                trade.take_profit = new_tp
        else:
            if new_tp > 0 and new_tp < trade.take_profit:
                trade.take_profit = new_tp

    def _try_limit_fill(self, signal, candle):
        L = signal.entry_price
        if signal.direction == SignalDirection.SHORT:
            if candle["high"] >= L:
                fill = max(L, candle["open"])
                if abs(fill - L) / L > self.max_gap_pct: return False, 0.0
                if signal.stop_loss <= fill: return False, 0.0
                return True, fill
        else:
            if candle["low"] <= L:
                fill = min(L, candle["open"])
                if abs(fill - L) / L > self.max_gap_pct: return False, 0.0
                if signal.stop_loss >= fill: return False, 0.0
                return True, fill
        return False, 0.0

    @staticmethod
    def _check_sl_tp_hit(active_trade, candle):
        if active_trade.direction == SignalDirection.LONG:
            sl_hit = candle["low"] <= active_trade.stop_loss
            tp_hit = candle["high"] >= active_trade.take_profit
        else:
            sl_hit = candle["high"] >= active_trade.stop_loss
            tp_hit = candle["low"] <= active_trade.take_profit
        if sl_hit: return True, False
        return False, tp_hit

    @staticmethod
    def _bars_for_24h(timeframe):
        bars_per_day = {"M1": 1440, "M5": 288, "M15": 96, "M30": 48, "H1": 24, "H4": 6, "D1": 1, "W1": 1}
        return bars_per_day.get(timeframe, 24)
