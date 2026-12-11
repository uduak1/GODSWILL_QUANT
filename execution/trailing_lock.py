"""Adaptive dynamic trailing profit lock with Market Regime Filter.

Per-symbol behavioral profiles + real-time market state (speed, volatility,
momentum) drive the lock distance. Also provides a regime filter to prevent
trading in quiet, choppy markets.

Set dry_run=True to log what WOULD happen without sending orders to broker.

CHANGELOG
---------
v3 (this file)
  * NEW: Exhaustion filter, applied in BOTH engines:
      - Entry (evaluate_market): rejects CONTINUATION signals when the move
        looks exhausted (ATR spike / near-pure trend / excessive speed).
        Reversals are unaffected — they WANT the prior move to be strong.
      - Trailing lock (_update_one): when exhaustion is detected, pull
        breakeven in (breakeven_R_exhausted), start trailing earlier
        (profit_trigger_R_exhausted), tighten the lock distance
        (exhausted_lock_factor), and skip TP extension so profits are
        protected before a likely reversal.
  * evaluate_market() now returns reason="exhausted" for rejected continuations.
  * RegimeVerdict carries an optional ExhaustionVerdict.
  * New helpers: evaluate_exhaustion(), ExhaustionVerdict, _clamp01().

v2
  * Fixed SL-walk-backwards bug: step 4 "broker stops_level safety" previously
    REWROTE the stop to `price ± min_dist`, which for a SHORT is *looser* than
    the current stop and made winning trades slide from +R to −R. Step 4 now
    only validates — if the stop violates min_dist it is skipped, never
    loosened.
  * Added `trade_freeze_level` to min_dist (some brokers reject inside it too).
  * Conservative rounding: SL rounds down for longs / up for shorts; TP rounds
    up for longs / down for shorts, so post-round values stay legal.
  * Post-round re-validation prevents residual `[10016] Invalid stops`.
  * TP extension no longer pushes TP further just to satisfy min_dist — it
    only applies if the candidate is on the correct side of price.
"""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass
from typing import Optional

import pandas as pd

from core.enums import Timeframe, SignalDirection
from market_data.mt5_gateway import MT5Gateway

logger = logging.getLogger("godswill.execution.trailing_lock")

MAGIC = 999999


# ===========================================================================
# Per-symbol behavioral profile
# ===========================================================================
@dataclass
class SymbolProfile:
    # ATR period (bars)
    atr_period: int = 14
    # Base lock distance as multiple of ATR (WIDENED)
    base_lock_atr: float = 1.0
    # Hard clamps on lock distance (multiples of ATR) (WIDENED)
    min_lock_atr: float = 0.5
    max_lock_atr: float = 6.0
    # How many bars to look back for speed / momentum
    speed_lookback: int = 5
    momentum_lookback: int = 20
    # R-multiple thresholds (WIDENED)
    breakeven_R: float = 0.5
    profit_trigger_R: float = 1.0
    tp_trigger_R: float = 1.5
    # TP extension
    momentum_extend_threshold: float = 0.45
    momentum_extension_atr: float = 1.5
    tp_proximity_atr: float = 2.0
    max_extension_R: float = 10.0
    # Anti-whipsaw throttles (WIDENED)
    min_sl_move_points: int = 20
    min_tp_move_points: int = 20
    update_cooldown_s: int = 15

    # --- Regime Filter Thresholds ---
    min_atr_ratio: float = 0.85      # ATR must be at least 85% of 100-bar average
    min_momentum_ker: float = 0.20   # Market must be trending (Kaufman Efficiency > 0.20)
    # Directional thresholds (positive magnitudes, compared against direction_aligned).
    # If None, falls back to min_momentum_ker. Set from config.yaml regime.* via apply_regime_config().
    min_momentum_long: float | None = None
    min_momentum_short: float | None = None

    # --- Exhaustion filter (continuations + trailing lock) ---
    # Each component normalized 0..1; weighted sum >= threshold => exhausted.
    max_atr_ratio: float = 2.5           # ATR/baseline above which volatility is exhausted
    max_momentum_ker: float = 0.85       # |KER| above which the trend is "too pure" / late
    max_speed_norm: float = 2.5          # speed_norm (ATR/bar) above which move is exhausted
    exhaustion_score_threshold: float = 0.75
    # When exhausted, protect profits sooner and trail tighter:
    breakeven_R_exhausted: float = 0.8       # BE kicks in earlier when exhausted
    profit_trigger_R_exhausted: float = 1.5  # start trailing earlier when exhausted
    exhausted_lock_factor: float = 0.6       # multiply lock distance by this (< 1 = tighter)


SYMBOL_PROFILES: dict[str, SymbolProfile] = {
    "XAUUSD":  SymbolProfile(speed_lookback=5, momentum_lookback=20,
                             momentum_extension_atr=2.0, max_extension_R=10.0,
                             min_sl_move_points=20, min_tp_move_points=20,
                             # Gold spikes ATR frequently — raise the bar so
                             # news-driven spikes don't false-positive as exhaustion.
                             max_atr_ratio=3.0, max_speed_norm=3.0),
    "XAGUSD":  SymbolProfile(min_sl_move_points=200, min_tp_move_points=200),
    "USOIL":   SymbolProfile(),
    "UKOIL":   SymbolProfile(),
    "EURUSD":  SymbolProfile(),
    "GBPUSD":  SymbolProfile(min_sl_move_points=80, min_tp_move_points=80),
    "USDJPY":  SymbolProfile(),
    "USDCHF":  SymbolProfile(),
    "NZDUSD":  SymbolProfile(min_sl_move_points=80, min_tp_move_points=80),
    "EURGBP":  SymbolProfile(),
    "GER40":   SymbolProfile(momentum_extension_atr=2.0, max_extension_R=10.0,
                             min_sl_move_points=200, min_tp_move_points=200,
                             max_speed_norm=3.0),
    "#BTCUSD": SymbolProfile(speed_lookback=6, momentum_lookback=24,
                             momentum_extension_atr=2.5, max_extension_R=10.0,
                             min_sl_move_points=300, min_tp_move_points=300,
                             max_atr_ratio=3.5, max_speed_norm=3.5),
}

DEFAULT_PROFILE = SymbolProfile()


def apply_regime_config(regime: dict | None) -> None:
    """Overlay config.yaml regime.* onto DEFAULT_PROFILE and every SYMBOL_PROFILES entry.

    Mutates the module-level globals in place so already-constructed
    TrailingLockManager instances (which hold a reference to SYMBOL_PROFILES)
    see the updated values without needing a restart.

    Called once at startup, right after Settings.load() in main.py::_load().
    Safe to call multiple times — always re-applies the same values.

    Currently no symbol in SYMBOL_PROFILES overrides min_atr_ratio /
    min_momentum_ker, so a flat overlay is safe. If you later add per-symbol
    regime overrides to SYMBOL_PROFILES, revisit this function — it will
    overwrite them.
    """
    if not regime:
        return

    atr = float(regime.get("min_atr_ratio", 0.85))
    ker = float(regime.get("min_momentum_ker", 0.20))
    # New directional keys - fall back to ker so old config.yaml still works
    ker_long = float(regime.get("min_momentum_long", ker))
    ker_short = float(regime.get("min_momentum_short", ker))

    for p in [DEFAULT_PROFILE, *SYMBOL_PROFILES.values()]:
        p.min_atr_ratio = atr
        p.min_momentum_ker = ker
        p.min_momentum_long = ker_long
        p.min_momentum_short = ker_short

    logger.info(
        "[REGIME] config applied: min_atr_ratio=%.2f min_momentum_ker=%.2f "
        "min_momentum_long=%.2f min_momentum_short=%.2f",
        atr, ker, ker_long, ker_short,
    )


# ===========================================================================
# Market-state analysis
# ===========================================================================
@dataclass
class MarketState:
    atr: float
    atr_ratio: float
    speed_norm: float
    momentum_ker: float
    direction_aligned: float


@dataclass
class ExhaustionVerdict:
    """Score of how exhausted the current move looks.

    Component scores are normalized 0..1; the combined score is a weighted
    average. `exhausted` is True when combined >= profile.exhaustion_score_threshold.
    """
    exhausted: bool
    score: float
    atr_score: float
    momentum_score: float
    speed_score: float

    def describe(self, profile: SymbolProfile) -> str:
        return (
            f"exh={self.score:.2f} (thr {profile.exhaustion_score_threshold:.2f}) "
            f"[atr={self.atr_score:.2f} mom={self.momentum_score:.2f} "
            f"speed={self.speed_score:.2f}]"
        )


@dataclass
class RegimeVerdict:
    """Outcome of the market-regime check, with the metrics that produced it.

    Returned by evaluate_market(). is_market_tradeable() is a thin wrapper
    for backward compatibility with older call sites.
    """
    tradeable: bool
    reason: str                    # "ok" | "insufficient_data" | "low_atr" | "low_momentum" | "exhausted"
    state: Optional[MarketState] = None
    exhaustion: Optional[ExhaustionVerdict] = None

    def describe(self, profile: SymbolProfile) -> str:
        if self.state is None:
            return f"reason={self.reason}"
        s = self.state
        out = (
            f"reason={self.reason} "
            f"atr_ratio={s.atr_ratio:.2f} (min {profile.min_atr_ratio:.2f}) "
            f"mom={s.direction_aligned:+.3f} (min {profile.min_momentum_ker:.2f}) "
            f"speed={s.speed_norm:.2f}"
        )
        if self.exhaustion is not None and self.reason == "exhausted":
            out += f" | {self.exhaustion.describe(profile)}"
        return out


def _atr(df: pd.DataFrame, period: int) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev_close).abs(),
        (df["low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def _round_down(price: float, digits: int) -> float:
    """Floor toward zero — used to keep SL legal for LONG (stay below price)."""
    f = 10 ** digits
    return math.floor(price * f) / f


def _round_up(price: float, digits: int) -> float:
    """Ceil toward zero — used to keep SL legal for SHORT (stay above price)."""
    f = 10 ** digits
    return math.ceil(price * f) / f


def _clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def compute_state(df: pd.DataFrame, profile: SymbolProfile,
                  direction: SignalDirection) -> Optional[MarketState]:
    min_bars = max(profile.atr_period, profile.momentum_lookback) + 5
    if df is None or len(df) < min_bars:
        return None

    atr_series = _atr(df, profile.atr_period)
    atr_now = float(atr_series.iloc[-1])
    if not math.isfinite(atr_now) or atr_now <= 0:
        return None
    atr_baseline = float(atr_series.tail(100).mean())
    atr_ratio = atr_now / atr_baseline if atr_baseline > 0 else 1.0

    n = profile.speed_lookback
    net = float(df["close"].iloc[-1] - df["close"].iloc[-1 - n])
    speed_norm = abs(net) / n / atr_now

    m = profile.momentum_lookback
    net_m = float(df["close"].iloc[-1] - df["close"].iloc[-1 - m])
    path = float(df["close"].diff().abs().iloc[-m:].sum())
    ker = (net_m / path) if path > 0 else 0.0
    signed = ker if direction == SignalDirection.LONG else -ker

    return MarketState(
        atr=atr_now,
        atr_ratio=atr_ratio,
        speed_norm=speed_norm,
        momentum_ker=ker,
        direction_aligned=signed,
    )


def evaluate_exhaustion(state: MarketState, profile: SymbolProfile) -> ExhaustionVerdict:
    """Score how exhausted the current move looks.

    Three independent components, each normalized 0..1:
      * atr_score      — ATR ratio climbing toward profile.max_atr_ratio
                         (volatility blow-off / news spike)
      * momentum_score — |direction_aligned| climbing toward max_momentum_ker
                         (trend nearly pure → late in the move)
      * speed_score    — speed_norm climbing toward max_speed_norm
                         (velocity / acceleration extreme)

    Weighted average above profile.exhaustion_score_threshold ⇒ exhausted.
    """
    atr_span = max(0.1, profile.max_atr_ratio - 1.0)
    atr_score = _clamp01((state.atr_ratio - 1.0) / atr_span)

    mom_span = max(0.05, profile.max_momentum_ker - 0.5)
    mom_score = _clamp01((abs(state.direction_aligned) - 0.5) / mom_span)

    speed_span = max(0.1, profile.max_speed_norm)
    speed_score = _clamp01(state.speed_norm / speed_span)

    combined = 0.40 * atr_score + 0.35 * mom_score + 0.25 * speed_score
    return ExhaustionVerdict(
        exhausted=combined >= profile.exhaustion_score_threshold,
        score=combined,
        atr_score=atr_score,
        momentum_score=mom_score,
        speed_score=speed_score,
    )


def evaluate_market(df: pd.DataFrame, profile: SymbolProfile,
                    direction: SignalDirection, is_reversal: bool = False) -> RegimeVerdict:
    """Regime filter: returns a verdict with the metrics used to reach it.

    Order of checks:
      1. Volatility (low_atr)
      2. Momentum alignment (low_momentum)
      3. Exhaustion (exhausted) — CONTINUATIONS ONLY.
         Reversal signals are *supposed* to fire on exhausted prior trends,
         so we don't reject them for it.
    """
    state = compute_state(df, profile, direction)
    if state is None:
        return RegimeVerdict(False, "insufficient_data", None)

    exh = evaluate_exhaustion(state, profile)

    # 1. Volatility check: Skip if ATR is too low (market is dead)
    if state.atr_ratio < profile.min_atr_ratio:
        return RegimeVerdict(False, "low_atr", state, exh)

    # 2. Momentum check (context-aware, directional thresholds)
    # direction_aligned is already signed to the signal direction in compute_state(),
    # so both thresholds are positive magnitudes.
    _ker_long = getattr(profile, "min_momentum_long", None)
    _ker_short = getattr(profile, "min_momentum_short", None)
    if _ker_long is None:
        _ker_long = profile.min_momentum_ker
    if _ker_short is None:
        _ker_short = profile.min_momentum_ker
    _ker_needed = _ker_long if direction == SignalDirection.LONG else _ker_short
    if is_reversal:
        # REVERSALS: only need the prior move to be strong (exhaustion proxy).
        if abs(state.direction_aligned) < _ker_needed:
            return RegimeVerdict(False, "low_momentum", state, exh)
    else:
        # CONTINUATIONS: the trend MUST align with our signal direction.
        if state.direction_aligned < _ker_needed:
            return RegimeVerdict(False, "low_momentum", state, exh)

    # 3. Exhaustion (CONTINUATIONS only — do not chase over-extended moves)
    if not is_reversal and exh.exhausted:
        return RegimeVerdict(False, "exhausted", state, exh)

    return RegimeVerdict(True, "ok", state, exh)


def is_market_tradeable(df: pd.DataFrame, profile: SymbolProfile,
                        direction: SignalDirection, is_reversal: bool = False) -> bool:
    """Backward-compatible boolean wrapper. Prefer evaluate_market()."""
    return evaluate_market(df, profile, direction, is_reversal=is_reversal).tradeable


# ===========================================================================
# Lock / TP formulas
# ===========================================================================
def compute_lock_distance_price(state: MarketState, profile: SymbolProfile) -> float:
    speed_factor = 0.7 + 0.6 * min(1.5, state.speed_norm)
    vol_factor = 0.8 + 0.4 * min(2.0, state.atr_ratio)
    if state.direction_aligned > 0.5:
        mom_factor = 1.25
    elif state.direction_aligned > 0.2:
        mom_factor = 1.00
    elif state.direction_aligned > -0.1:
        mom_factor = 0.80
    else:
        mom_factor = 0.60

    raw = profile.base_lock_atr * speed_factor * vol_factor * mom_factor
    clamped = max(profile.min_lock_atr, min(profile.max_lock_atr, raw))
    return clamped * state.atr


def compute_new_tp_price(
    current_tp: float, entry: float, original_sl: float,
    current_price: float, direction: SignalDirection,
    state: MarketState, profile: SymbolProfile,
) -> Optional[float]:
    if abs(entry - original_sl) <= 0:
        return None

    risk = abs(entry - original_sl)
    unreal = ((current_price - entry) if direction == SignalDirection.LONG
              else (entry - current_price))
    unrealized_R = unreal / risk

    if unrealized_R < profile.tp_trigger_R:
        return None
    if state.direction_aligned < profile.momentum_extend_threshold:
        return None
    if abs(current_price - current_tp) > profile.tp_proximity_atr * state.atr:
        return None

    extension = state.atr * profile.momentum_extension_atr
    if direction == SignalDirection.LONG:
        max_tp = entry + profile.max_extension_R * risk
        candidate = min(current_price + extension, max_tp)
        if candidate > current_tp:
            return candidate
    else:
        max_tp = entry - profile.max_extension_R * risk
        candidate = max(current_price - extension, max_tp)
        if candidate < current_tp:
            return candidate
    return None


# ===========================================================================
# Manager
# ===========================================================================
class TrailingLockManager:
    def __init__(self, gateway: MT5Gateway,
                 profiles: dict[str, SymbolProfile] | None = None,
                 magic: int = MAGIC,
                 dry_run: bool = True):
        self.gateway = gateway
        self.profiles = profiles or SYMBOL_PROFILES
        self.magic = magic
        self.dry_run = dry_run
        self._last_update: dict[int, float] = {}
        self._original_sl: dict[int, float] = {}

    def update_all(self) -> int:
        mt5 = self.gateway._mt5
        if mt5 is None:
            return 0
        positions = mt5.positions_get()
        if not positions:
            return 0

        live_tickets = {p.ticket for p in positions if p.magic == self.magic}
        for t in list(self._original_sl.keys()):
            if t not in live_tickets:
                self._original_sl.pop(t, None)
                self._last_update.pop(t, None)

        updated = 0
        for pos in positions:
            if pos.magic != self.magic:
                continue

            # Skip Trailing Lock for LEGACY combos
            from research.validation import LEGACY_COMBOS
            is_legacy = any(combo[0] == pos.symbol and (pos.comment == combo[2] or str(pos.comment).startswith(str(combo[2]) + '_'))
                            for combo in LEGACY_COMBOS)
            if is_legacy:
                continue

            try:
                if self._update_one(pos):
                    updated += 1
            except Exception as exc:
                logger.error(f"[TRAIL] {pos.symbol} #{pos.ticket}: {exc}")
        return updated

    def _update_one(self, pos) -> bool:
        mt5 = self.gateway._mt5
        symbol = pos.symbol
        profile = self.profiles.get(symbol, DEFAULT_PROFILE)

        now = time.time()
        last = self._last_update.get(pos.ticket, 0)
        if now - last < profile.update_cooldown_s:
            return False

        if pos.ticket not in self._original_sl and pos.sl > 0:
            self._original_sl[pos.ticket] = float(pos.sl)
        original_sl = self._original_sl.get(pos.ticket, float(pos.sl))
        if original_sl <= 0:
            return False

        direction = (SignalDirection.LONG if pos.type == mt5.POSITION_TYPE_BUY
                     else SignalDirection.SHORT)
        is_long = direction == SignalDirection.LONG

        tf = self._default_timeframe(symbol)

        df = self.gateway.get_rates(symbol, tf, count=300)
        if df is None or len(df) < 50:
            return False
        df = df.iloc[:-1]

        state = compute_state(df, profile, direction)
        if state is None:
            return False

        # --- Exhaustion overlay (tighten-only when True) ---
        exh = evaluate_exhaustion(state, profile)

        tick = mt5.symbol_info_tick(symbol)
        info = mt5.symbol_info(symbol)
        if tick is None or info is None:
            return False
        current_price = tick.bid if is_long else tick.ask
        digits = info.digits
        point = info.point
        stops_level = getattr(info, "trade_stops_level", 0)
        freeze_level = getattr(info, "trade_freeze_level", 0)
        min_dist = (max(stops_level, freeze_level) + 3) * point

        entry = float(pos.price_open)
        risk = abs(entry - original_sl)
        if risk <= 0:
            return False
        unreal = ((current_price - entry) if is_long
                  else (entry - current_price))
        unrealized_R = unreal / risk

        current_sl = float(pos.sl)
        current_tp = float(pos.tp)

        # --- 1. Breakeven (tighten-only) ---
        # Exhaustion pulls the BE threshold in — protect profits before a reversal.
        be_threshold = profile.breakeven_R
        if exh.exhausted:
            be_threshold = min(be_threshold, profile.breakeven_R_exhausted)
        if unrealized_R >= be_threshold:
            # LOCK-FIX: BE now locks 0.25R profit, not \. For XAUUSD R=7.51, that is 1.88 + min_dist.
            lock_r = 0.25 * risk
            be_sl = entry + lock_r + min_dist if is_long else entry - lock_r - min_dist
            if is_long and (current_sl == 0 or current_sl < be_sl):
                current_sl = be_sl
            elif not is_long and (current_sl == 0 or current_sl > be_sl):
                current_sl = be_sl

        # --- 2. Trail lock (tighten-only) ---
        # Exhaustion starts the trail earlier and tightens the lock distance.
        trail_trigger = profile.profit_trigger_R
        if exh.exhausted:
            trail_trigger = min(trail_trigger, profile.profit_trigger_R_exhausted)
        if unrealized_R >= trail_trigger:
            lock_price = compute_lock_distance_price(state, profile)
            if exh.exhausted:
                lock_price *= profile.exhausted_lock_factor
            if is_long:
                cand = current_price - lock_price
                if current_sl == 0 or cand > current_sl + profile.min_sl_move_points * point:
                    current_sl = cand
            else:
                cand = current_price + lock_price
                if current_sl == 0 or cand < current_sl - profile.min_sl_move_points * point:
                    current_sl = cand

        # --- 3. TP extension (SKIP when exhausted — do not extend into a reversal) ---
        new_tp = current_tp
        if current_tp > 0 and not exh.exhausted:
            candidate = compute_new_tp_price(
                current_tp=current_tp, entry=entry, original_sl=original_sl,
                current_price=current_price, direction=direction,
                state=state, profile=profile,
            )
            if candidate is not None:
                if (is_long
                        and candidate > current_tp + profile.min_tp_move_points * point):
                    new_tp = candidate
                elif (not is_long
                        and candidate < current_tp - profile.min_tp_move_points * point):
                    new_tp = candidate

        # --- 4. Validate (NEVER LOOSEN, never inside min_dist) ---
        sl_to_send = pos.sl
        if current_sl > 0:
            if is_long:
                tighter = (pos.sl <= 0) or (current_sl > pos.sl)
                legal = current_sl <= current_price - min_dist
            else:
                tighter = (pos.sl <= 0) or (current_sl < pos.sl)
                legal = current_sl >= current_price + min_dist
            if tighter and legal:
                sl_to_send = current_sl

        tp_to_send = pos.tp
        if new_tp > 0:
            if is_long and new_tp >= current_price + min_dist:
                tp_to_send = new_tp
            elif not is_long and new_tp <= current_price - min_dist:
                tp_to_send = new_tp

        # --- 5. Conservative rounding ---
        if sl_to_send > 0:
            sl_to_send = (_round_down(sl_to_send, digits) if is_long
                          else _round_up(sl_to_send, digits))
        if tp_to_send > 0:
            tp_to_send = (_round_up(tp_to_send, digits) if is_long
                          else _round_down(tp_to_send, digits))

        # --- 6. Post-round re-validation (prevents [10016] Invalid stops) ---
        if sl_to_send > 0:
            if is_long and sl_to_send > current_price - min_dist:
                return False
            if not is_long and sl_to_send < current_price + min_dist:
                return False
            if pos.sl > 0:
                if is_long and sl_to_send < pos.sl:
                    return False
                if not is_long and sl_to_send > pos.sl:
                    return False
        if tp_to_send > 0:
            if is_long and tp_to_send < current_price + min_dist:
                return False
            if not is_long and tp_to_send > current_price - min_dist:
                return False

        # --- 7. SL/TP must not cross ---
        if sl_to_send > 0 and tp_to_send > 0:
            if is_long and tp_to_send <= sl_to_send + min_dist:
                return False
            if not is_long and sl_to_send <= tp_to_send + min_dist:
                return False

        # --- 8. Meaningful change? ---
        sl_change = abs(sl_to_send - pos.sl)
        tp_change = abs(tp_to_send - pos.tp)
        if (sl_change < profile.min_sl_move_points * point and
                tp_change < profile.min_tp_move_points * point):
            return False

        # --- 9. Send (or log-only in dry run) ---
        exh_tag = f" exh={exh.score:.2f}" if exh.exhausted else ""
        if self.dry_run:
            logger.info(
                f"[TRAIL-DRY] {symbol} #{pos.ticket} "
                f"SL {pos.sl:.{digits}f}→{sl_to_send:.{digits}f} "
                f"TP {pos.tp:.{digits}f}→{tp_to_send:.{digits}f}  "
                f"| ATR×{state.atr_ratio:.2f} speed {state.speed_norm:.2f} "
                f"mom {state.direction_aligned:+.2f} R {unrealized_R:.2f}{exh_tag}"
            )
            self._last_update[pos.ticket] = now
            return True

        request = {
            "action": mt5.TRADE_ACTION_SLTP,
            "position": pos.ticket,
            "symbol": symbol,
            "sl": round(sl_to_send, digits) if sl_to_send > 0 else 0.0,
            "tp": round(tp_to_send, digits) if tp_to_send > 0 else 0.0,
            "magic": self.magic,
        }
        result = mt5.order_send(request)
        if result is None:
            logger.error(f"[TRAIL] order_send None for {symbol} #{pos.ticket}")
            return False
        if result.retcode == mt5.TRADE_RETCODE_DONE:
            logger.info(
                f"[TRAIL] {symbol} #{pos.ticket} "
                f"SL {pos.sl:.{digits}f}→{sl_to_send:.{digits}f} "
                f"TP {pos.tp:.{digits}f}→{tp_to_send:.{digits}f}  "
                f"| ATR×{state.atr_ratio:.2f} speed {state.speed_norm:.2f} "
                f"mom {state.direction_aligned:+.2f} R {unrealized_R:.2f}{exh_tag}"
            )
            self._last_update[pos.ticket] = now
            return True
        if result.retcode == mt5.TRADE_RETCODE_NO_CHANGES:
            self._last_update[pos.ticket] = now
            return False
        logger.warning(
            f"[TRAIL] {symbol} #{pos.ticket} modify failed: "
            f"[{result.retcode}] {result.comment}"
        )
        return False

    @staticmethod
    def _default_timeframe(symbol: str) -> Timeframe:
        s = symbol.upper()
        if "BTC" in s or "ETH" in s:
            return Timeframe.M30
        if "GER" in s or "US30" in s or "NAS" in s:
            return Timeframe.M30
        if "XAU" in s or "XAG" in s:
            return Timeframe.M15
        if "OIL" in s:
            return Timeframe.H1
        return Timeframe.H1