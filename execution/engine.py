"""MetaTrader 5 Execution Engine — places market orders with SL/TP."""
import logging
from core.types import Signal
from core.enums import SignalDirection
from market_data.mt5_gateway import MT5Gateway


def has_open_position(symbol, strategy_id=None, direction=None, timeframe=None):
    # Per-combo guard: block only same symbol + same strategy + same direction.
    # Different strategy or opposite direction is allowed (e.g. H1 LONG S13 + M5 SHORT S02).
    # If no strategy/direction passed, fall back to old per-symbol behaviour for safety.
    try:
        import MetaTrader5 as mt5
        pos = mt5.positions_get(symbol=symbol)
        if not pos:
            return False
        if strategy_id is None and direction is None:
            return len(pos) > 0
        # direction: signal.direction may be enum or string - normalise to BUY/SELL
        d = str(direction).upper() if direction is not None else ""
        want_buy = ("LONG" in d or d == "BUY" or d == "1" or "BUY" in d)
        want_sell = ("SHORT" in d or d == "SELL" or d == "0" or "SELL" in d)
        # strategy short id is stored in position comment (see _short_id)
        try:
            want_short = _short_id(strategy_id) if strategy_id else None
        except Exception:
            want_short = str(strategy_id) if strategy_id else None
        for pr in pos:
            # direction check: MT5 position.type 0=BUY/LONG, 1=SELL/SHORT
            try:
                ptype = int(getattr(pr, "type", -1))
            except Exception:
                ptype = -1
            if want_buy and ptype != 0:
                continue
            if want_sell and ptype != 1:
                continue
            # strategy check: comment must contain short id, if we have it
            if want_short:
                comment = str(getattr(pr, "comment", "") or "")
                # Old positions have comment == short id. New positions too.
                # If comment is empty, be safe and treat as same strategy (block)
                if comment and want_short not in comment and str(strategy_id) not in comment:
                    continue
            # Timeframe: new comment S13_H1 must match. Old comment S13 has no TF -> block for safety.
            if timeframe:
                _tf2 = str(getattr(timeframe, 'value', timeframe))
                _tf2 = _tf2.upper().replace('TIMEFRAME_', '')
                _cmt = str(getattr(pr, 'comment', '') or '')
                if '_' in _cmt and ('_' + _tf2) not in _cmt.upper():
                    continue
            # Same symbol + same strategy + same direction -> duplicate
            return True
        return False
    except Exception:
        return False

def resolve_pending_type(direction, entry_price, market_price):
    d = str(direction).upper()
    if 'LONG' in d or d == 'BUY' or d == '1':
        return 'LIMIT' if entry_price < market_price else ('STOP' if entry_price > market_price else 'MARKET')
    else:
        return 'LIMIT' if entry_price > market_price else ('STOP' if entry_price < market_price else 'MARKET')


logger = logging.getLogger("godswill.execution.engine")


def _short_id(strategy_id: str) -> str:
    """Extract the Sxx short id from a strategy id like 'S05_SUPPLY_DEMAND'.

    Returns strategy_id unchanged if there is no underscore. Callers that
    depend on this being a known Sxx code (e.g. LEGACY_COMBOS matching)
    should treat that as a signal that the strategy id is unconventional.
    """
    return strategy_id.split("_", 1)[0]


class ExecutionEngine:
    # Maximum allowed drift between signal entry and actual market price,
    # expressed as a multiple of the signal's R (|entry - SL|).
    # CHANGED: market orders only within 0.30R. 0.30R < drift <= 1.0R now
    # becomes a LIMIT order at the signal entry instead of a reject, so a
    # closed-candle signal that has run a bit is not chased with a market
    # order and is not thrown away either.
    MAX_ENTRY_DRIFT_R = 0.30
    MAX_LIMIT_DRIFT_R = 1.0

    def __init__(self, gateway: MT5Gateway):
        self.gateway = gateway

    def execute_signal(self, signal: Signal, volume: float) -> bool:
        if volume <= 0:
            return False

        mt5 = self.gateway._mt5
        if not mt5:
            logger.error("[EXEC] MT5 not connected")
            return False

        symbol = signal.symbol
        symbol_info = mt5.symbol_info(symbol)
        if symbol_info is None:
            logger.error(f"[EXEC] Symbol {symbol} not found.")
            return False

        # 1. Determine Order Type and Current Market Price
        # FIX: correct pending type by entry vs market, not drift size
        order_type = (
            mt5.ORDER_TYPE_BUY
            if signal.direction == SignalDirection.LONG
            else mt5.ORDER_TYPE_SELL
        )
        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            logger.error(f"[EXEC] Failed to get tick data for {symbol}")
            return False

        current_price = (
            tick.ask if order_type == mt5.ORDER_TYPE_BUY else tick.bid
        )

        # 2. Stale-signal guard.
        #
        # The strategy's signal price is a structural level, not a market
        # price. Reject if:
        #   a) price has crossed SL   -> thesis invalidated
        #   b) price has crossed TP   -> move already happened, no edge left
        #   c) drift from signal entry exceeds MAX_LIMIT_DRIFT_R
        sl = signal.stop_loss
        tp = signal.take_profit
        original_risk = abs(signal.entry_price - sl)
        original_reward = abs(tp - signal.entry_price)

        if original_risk <= 0:
            logger.warning(
                f"[EXEC] Rejected: signal has zero risk "
                f"(entry={signal.entry_price} SL={sl}) for {symbol}"
            )
            return False

        rr_ratio = original_reward / original_risk

        if order_type == mt5.ORDER_TYPE_BUY:
            if current_price <= sl:
                logger.warning(
                    f"[EXEC] Rejected: price {current_price} at/below SL {sl} "
                    f"for LONG {symbol}"
                )
                return False
            if current_price >= tp:
                logger.warning(
                    f"[EXEC] Rejected: price {current_price} at/above TP {tp} "
                    f"for LONG {symbol} — signal already played out"
                )
                return False
        else:
            if current_price >= sl:
                logger.warning(
                    f"[EXEC] Rejected: price {current_price} at/above SL {sl} "
                    f"for SHORT {symbol}"
                )
                return False
            if current_price <= tp:
                logger.warning(
                    f"[EXEC] Rejected: price {current_price} at/below TP {tp} "
                    f"for SHORT {symbol} — signal already played out"
                )
                return False

        # DOUBLE-ENTRY GUARD
        if has_open_position(symbol, getattr(signal, 'strategy_id', None), getattr(signal, 'direction', None), getattr(signal, 'timeframe', None)):
            logger.info(f"[EXEC] Skipped {symbol} - already have open position, no double-entry")
            return None
        drift = abs(current_price - signal.entry_price)
        # CHANGED: 0.30R = market, 0.30R-1.0R = limit at signal entry, >1.0R = reject
        use_limit = False
        use_stop = False
        use_plain_stop = False
        _drift_over1 = False  # DRIFT_PENDING
        if drift > self.MAX_ENTRY_DRIFT_R * original_risk:
            if drift > self.MAX_LIMIT_DRIFT_R * original_risk:
                logger.info(
                    f"[DRIFT_PENDING] entry drift {drift:.5f} > "
                    f"{self.MAX_LIMIT_DRIFT_R:.2f}R ({original_risk:.5f}) for "
                    f"{symbol} {signal.direction.value} "
                    f"(signal {signal.entry_price} vs market {current_price}) - placing LIMIT at signal entry, not rejecting."
                )
                _drift_over1 = True  # DRIFT_PENDING: fall through, force LIMIT after block
            # Price ran away but thesis still valid (has not hit SL/TP):
            # do NOT chase it with a market order. Queue a limit at the
            # structural entry and let price come back.
            use_limit = True
            # NEW: STOPLIMIT vs LIMIT by side
            if order_type == mt5.ORDER_TYPE_BUY:
                _is_breakout = current_price > signal.entry_price
                use_limit = current_price <= signal.entry_price
                # NEW: close breakout -> STOPLIMIT, far breakout -> plain STOP
                if _is_breakout:
                    if drift <= 0.65 * original_risk:
                        use_stop = True
                        use_plain_stop = False
                    else:
                        use_stop = False
                        use_plain_stop = True
                else:
                    use_stop = False
                    use_plain_stop = False
            else:
                _is_breakout = current_price < signal.entry_price
                use_limit = current_price >= signal.entry_price
                if _is_breakout:
                    if drift <= 0.65 * original_risk:
                        use_stop = True
                        use_plain_stop = False
                    else:
                        use_stop = False
                        use_plain_stop = True
                else:
                    use_stop = False
                    use_plain_stop = False
            logger.info(
                f"[EXEC] Drift {drift:.5f} ({drift/original_risk:.2f}R) > 0.30R — "
                f"placing LIMIT at signal entry {signal.entry_price} instead of chasing market {current_price} for {symbol}"
            )

        # DRIFT_PENDING: added only - over 1R drift forces LIMIT at signal entry
        if _drift_over1:
            use_limit = True
            use_stop = False
            use_plain_stop = False
            logger.info(f"[DRIFT_PENDING] Forced LIMIT at {signal.entry_price} for {symbol} - price ran {drift:.5f}, waiting for pullback.")
        # 3. Recalculate TP to maintain the original R:R from the actual entry.
        # CHANGED: only for market orders. Limit orders keep the ORIGINAL
        # SL/TP — the entry is the signal price, so R:R is already correct.
        if use_limit:
            # entry = signal entry, sl/tp already correct, do not recalc
            entry_price = signal.entry_price
            pass
        else:
            entry_price = current_price
            if order_type == mt5.ORDER_TYPE_BUY:
                tp = current_price + (abs(current_price - sl) * rr_ratio)
            else:
                tp = current_price - (abs(sl - current_price) * rr_ratio)

        # Sanity: TP must be on the correct side of the fill.
        # CHANGED: check against entry_price (market=current, limit=signal)
        if order_type == mt5.ORDER_TYPE_BUY and tp <= entry_price:
            logger.error(
                f"[EXEC] Rejected: recomputed TP {tp} <= entry {entry_price} "
                f"for LONG {symbol} (rr_ratio={rr_ratio})"
            )
            return False
        if order_type == mt5.ORDER_TYPE_SELL and tp >= entry_price:
            logger.error(
                f"[EXEC] Rejected: recomputed TP {tp} >= entry {entry_price} "
                f"for SHORT {symbol} (rr_ratio={rr_ratio})"
            )
            return False

        # NEW: BROKER DISTANCE CHECK FIRST - before drift / Market / Limit / StopLimit
        # HFM rejects with [10016] if price / SL / TP too close to market.
        # Do NOT send order if it violates broker min distance.
        try:
            _info = mt5.symbol_info(symbol) if hasattr(mt5, "symbol_info") else None
            _point = getattr(_info, "point", 0) or 0
            _stops = getattr(_info, "trade_stops_level", 0) or 0
            _freeze = getattr(_info, "trade_freeze_level", 0) or 0
            _min_dist = (max(_stops, _freeze) + 2) * _point if _point else 0
            _cur = current_price
            # 1) Entry vs current price must be >= min_dist for pending (Limit / StopLimit)
            # 2) SL vs Entry must be >= min_dist
            # 3) TP vs Entry must be >= min_dist
            if _min_dist > 0:
                if abs(signal.entry_price - _cur) < _min_dist and (use_limit or use_stop or use_plain_stop):
                    logger.warning(f"[EXEC] REJECT {symbol}: entry {signal.entry_price} too close to market {_cur} - min_dist {_min_dist:.5f} (stops={_stops} freeze={_freeze})")
                    return False
                if abs(signal.entry_price - sl) < _min_dist:
                    logger.warning(f"[EXEC] REJECT {symbol}: SL {sl} too close to entry {signal.entry_price} - min_dist {_min_dist:.5f}")
                    return False
                if abs(tp - signal.entry_price) < _min_dist:
                    logger.warning(f"[EXEC] REJECT {symbol}: TP {tp} too close to entry {signal.entry_price} - min_dist {_min_dist:.5f}")
                    return False
        except Exception as _e:
            logger.warning(f"[EXEC] Broker distance check failed for {symbol}: {_e} - continuing without check")

        # 4. Enforce Broker Minimum Stop Level (Fixes Error 10016)
        stops_level = getattr(symbol_info, "trade_stops_level", 0)
        point = symbol_info.point
        min_dist = (stops_level + 2) * point  # +2 points buffer for spread

        # CHANGED: min_dist is measured from the order price (entry_price),
        # not always from current_price — a limit order sits away from market.
        if order_type == mt5.ORDER_TYPE_BUY:
            if (entry_price - sl) < min_dist:
                sl = entry_price - min_dist
            if (tp - entry_price) < min_dist:
                tp = entry_price + min_dist
        else:
            if (sl - entry_price) < min_dist:
                sl = entry_price + min_dist
            if (entry_price - tp) < min_dist:
                tp = entry_price - min_dist

        # 5. Normalize Prices
        digits = symbol_info.digits
        price = round(entry_price, digits)
        sl = round(sl, digits)
        tp = round(tp, digits)

        # 6. Determine filling mode
        filling_type = mt5.ORDER_FILLING_IOC
        if hasattr(symbol_info, "filling_mode"):
            if (symbol_info.filling_mode & 1) == 1:
                filling_type = mt5.ORDER_FILLING_FOK

        # 7. Comment (used by TrailingLockManager for LEGACY_COMBOS matching)
        short = _short_id(signal.strategy_id)
        # NEW: comment S13 -> S13_H1 for per-combo guard
        try:
            _tf = getattr(signal, 'timeframe', '')
            _tf = getattr(_tf, 'value', _tf)
            _tf = getattr(_tf, 'name', _tf)
            _tf = str(_tf).upper().replace('TIMEFRAME_', '')
            short = short + '_' + _tf if _tf else short
        except Exception:
            pass
        if short == signal.strategy_id:
            logger.debug(
                f"[EXEC] signal.strategy_id={signal.strategy_id!r} has no "
                f"underscore — order comment will be the full id, which may "
                f"not match LEGACY_COMBOS"
            )

        # FIX: correct pending type by entry vs market, only if drift made it pending
        # MARKET stays MARKET - do not convert it to LIMIT/STOP
        if use_plain_stop or use_stop or use_limit:
            _pending = resolve_pending_type(signal.direction, signal.entry_price, current_price)
            use_limit = (_pending == 'LIMIT')
            use_stop = False  # never use STOPLIMIT - it caused IWB wrong price
            use_plain_stop = (_pending == 'STOP')
            logger.info(f"[EXEC] Pending-type fix: {_pending} entry={signal.entry_price} market={current_price}")
            # LIMIT_PRICE_FIX: added only - pending-type fix can flip use_limit AFTER price/TP were computed from market.
            # If final type is LIMIT, price + TP must come from signal entry, not market.
            if use_limit:
                entry_price = signal.entry_price
                tp = signal.take_profit
                price = round(entry_price, digits)
                tp = round(tp, digits)
                sl = round(sl, digits)
                logger.info(f"[LIMIT_PRICE_FIX] LIMIT price corrected to signal entry {price} TP {tp} for {symbol} (was market {current_price})")
        # 8. Build Request
        # CHANGED: limit orders use TRADE_ACTION_PENDING + BUY_LIMIT/SELL_LIMIT.
        # Market orders unchanged (TRADE_ACTION_DEAL + BUY/SELL).
        # NEW: stoplimit orders use TRADE_ACTION_PENDING + BUY_STOP_LIMIT/SELL_STOP_LIMIT.
        # Broker distance already checked FIRST at section 4 (lines ~161-185) - do not send if too close.
        if use_plain_stop:
            request = {
                "action": mt5.TRADE_ACTION_PENDING,
                "symbol": symbol,
                "volume": float(volume),
                "type": mt5.ORDER_TYPE_BUY_STOP if order_type == mt5.ORDER_TYPE_BUY else mt5.ORDER_TYPE_SELL_STOP,
                "price": price,
                "sl": sl,
                "tp": tp,
                "deviation": 20,
                "magic": 999999,
                "comment": short,
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling_type,
            }
        elif use_stop:
            request = {
                "action": mt5.TRADE_ACTION_PENDING,
                "symbol": symbol,
                "volume": float(volume),
                "type": mt5.ORDER_TYPE_BUY_STOP_LIMIT if order_type == mt5.ORDER_TYPE_BUY else mt5.ORDER_TYPE_SELL_STOP_LIMIT,
                "price": price,
                "stoplimit": price,
                "sl": sl,
                "tp": tp,
                "deviation": 20,
                "magic": 999999,
                "comment": short,
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling_type,
            }
        elif use_limit:
            request = {
                "action": mt5.TRADE_ACTION_PENDING,
                "symbol": symbol,
                "volume": float(volume),
                "type": mt5.ORDER_TYPE_BUY_LIMIT if order_type == mt5.ORDER_TYPE_BUY else mt5.ORDER_TYPE_SELL_LIMIT,
                "price": price,
                "sl": sl,
                "tp": tp,
                "deviation": 20,
                "magic": 999999,
                "comment": short,
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling_type,
            }
        else:
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": symbol,
                "volume": float(volume),
                "type": order_type,
                "price": price,
                "sl": sl,
                "tp": tp,
                "deviation": 20,
                "magic": 999999,
                "comment": short,
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling_type,
            }

        # 9. Send Order
        logger.info(
            f"[EXEC] Sending {'STOP' if use_plain_stop else 'STOPLIMIT' if use_stop else 'LIMIT' if use_limit else 'MARKET'} order: {symbol} {signal.direction.value} "
            f"{volume} lots | Entry: {price} | SL: {sl} | TP: {tp} | "
            f"R:R: {rr_ratio:.2f}"
        )
        result = mt5.order_send(request)

        if result.retcode != mt5.TRADE_RETCODE_DONE:
            logger.error(
                f"[EXEC] Order failed: [{result.retcode}] {result.comment}"
            )
            return False

        # PENDING orders: DONE = placed, NOT filled. No deal exists yet.
        # Do NOT log as executed, do NOT return True - caller must not
        # save to DB as a position or trail it.
        if request.get("action") == mt5.TRADE_ACTION_PENDING:
            logger.info(
                f"[EXEC] ⏳ PENDING Order {result.order} placed on {symbol}, NOT filled - awaiting fill at {price}. No position yet."
            )
            return True  # PENDING placed in MT5 = success, not failure - live_engine must save to DB
        logger.info(
            f"[EXEC] ✅ FILLED Order {result.order} deal {result.deal} executed on {symbol} at {result.price}"
        )
        return True
