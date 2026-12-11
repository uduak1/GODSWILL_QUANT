import threading, time, collections

class SpikeMonitor:
    def __init__(self, get_price_fn, get_atr_fn, open_fn, close_fn, modify_sl_fn, combos):
        self.get_price = get_price_fn
        self.get_atr = get_atr_fn
        self.open_trade = open_fn
        self.close_trade = close_fn
        self.modify_sl = modify_sl_fn
        self.pairs = sorted({(str(c[0]), "M5") for c in combos})
        self.history = {(s, tf): collections.deque(maxlen=300) for (s, tf) in self.pairs}
        self.atr_cache = {}
        self.spike_open = set()
        self.failed_at = {}
        self.cooldown_until = {}
        self._selected = set()
        self.pending = {}  # (sym, tf) -> {direction, base, extreme, atr, time} - waiting for pullback
        self.running = False
        self.thread = None
        self.SPIKE_ATR_MULT = 1.2  # V9: 1.2 ATR in 5s, catch start not end  # V5: big spike only, not drift
        self.SPIKE_WINDOW_S = 5  # V9: 5s window  # V7: 2.5 ATR in 1s live tick
        self.SL_ATR_MULT = 1.0
        self.SPIKE_WINDOW_S = 5  # V9: 5s window  # V7: 2.5 ATR in 1s live tick  # V5: live tick window, 60s not 280s
        self.MIN_BODY_PCT = 0.70  # V5: candle body >=70% of range
        self.MIN_MOM_TICKS = 8  # V5: 8/10 last ticks same direction
        self.TP_R = 1.0
        self.LOCK_ENTRY_R = 0.40  # V5 aggressive: lock entry + 0.40R
        self.TRAIL_ATR_MULT = 0.10  # V5 aggressive: trail 0.10 ATR behind price, not tiny
        self.COOLDOWN_SEC = 900
        self.PULLBACK_PCT = 0.0
        self.TICK_CONFIRM_NUM = 8  # V9: 8/10 last ticks same direction
        self.TICK_CONFIRM_DEN = 10  # V6: NO pullback, enter immediately  # enter after 50% pullback of spike move

    def start(self):
        print('[SPIKE] REMOVED - spike monitor disabled, not starting', flush=True)
        return
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        tf_label = self.pairs[0][1] if self.pairs else '?'
        print(f"[SPIKE] Spike monitor started - {len(self.pairs)} Market Watch symbols, {tf_label} only", flush=True)

    def stop(self):
        self.running = False

    def _loop(self):
        while self.running:
            try:
                for (sym, tf) in self.pairs:
                    self._check_pair(sym, tf)
            except Exception as e:
                print(f"[SPIKE] loop error: {e}", flush=True)
            time.sleep(1)

    def _has_live_position(self, sym):
        # DUPLICATE GUARD: check real MT5 positions, not just memory
        try:
            import MetaTrader5 as _mt5
            poss = _mt5.positions_get(symbol=sym)
            return bool(poss)
        except Exception:
            return False

    def _valid_sl_tp(self, sym, direction, price, sl, tp):
        # Enforce HFM min stop distance + spread, else 10016
        try:
            import MetaTrader5 as _mt5v
            info = _mt5v.symbol_info(sym)
            if info is None:
                return sl, tp
            point = info.point if info.point else 0.00001
            min_dist = (info.trade_stops_level or 0) * point
            # spread
            tick = _mt5v.symbol_info_tick(sym)
            spread = 0
            if tick is not None and tick.ask and tick.bid:
                spread = abs(tick.ask - tick.bid)
            need = min_dist + spread + point
            if direction == "LONG":
                if price - sl < need:
                    sl = price - need
                if tp - price < need:
                    tp = price + need
            else:
                if sl - price < need:
                    sl = price + need
                if price - tp < need:
                    tp = price - need
            # round to digits
            sl = round(sl, info.digits)
            tp = round(tp, info.digits)
        except Exception:
            pass
        return sl, tp

    def has_blocking_spike(self, sym, direction):
        # True if spike is WAITING in OPPOSITE direction on same symbol
        # Portfolio LONG blocked by spike SHORT pending, and vice versa
        # Same direction = allow. Normalize enum "SignalDirection.LONG" -> "LONG"
        try:
            def _norm(d):
                _u = str(d).upper()
                if "LONG" in _u or "BUY" in _u: return "LONG"
                if "SHORT" in _u or "SELL" in _u: return "SHORT"
                return _u
            _want = _norm(direction)
            for (s, tf), pend in list(getattr(self, "pending", {}).items()):
                if s != sym:
                    continue
                _pend = _norm(pend.get("direction", "") if isinstance(pend, dict) else getattr(pend, "direction", ""))
                if _pend and _pend != _want:
                    return True
            return False
        except Exception:
            return False

    def _check_pair(self, sym, tf):
        if sym not in self._selected:
            try:
                import MetaTrader5 as _mt5sel
                _mt5sel.symbol_select(sym, True)
            except Exception:
                pass
            self._selected.add(sym)
        price = self.get_price(sym)
        if price is None or price <= 0:
            return
        now = time.time()
        hist = self.history.get((sym, tf))
        if hist is None:
            return
        hist.append((now, price))
        # V9 FIX: prune to sliding 5s window - hist[0] must be price 5s ago, not session start
        while len(hist) > 2 and now - hist[0][0] > self.SPIKE_WINDOW_S:
            hist.popleft()  # deque: popleft, not pop(0)
        if len(hist) < 2:
            return
        old_t, old_p = hist[0]
        if now - old_t < self.SPIKE_WINDOW_S:
            return
        _now2 = time.time()
        _cached = self.atr_cache.get((sym, tf))
        if _cached and _now2 - _cached[1] < 60:
            atr = _cached[0]
        else:
            atr = self.get_atr(sym, tf)
            if atr and atr > 0:
                self.atr_cache[(sym, tf)] = (atr, _now2)
        if not atr or atr <= 0:
            return
        if atr < price * 0.000001:
            return

        # --- PULLBACK ENTRY: if we have a pending spike, wait for 50% pullback ---
        pend = self.pending.get((sym, tf))
        if pend:
            # expire pending after 15 min if no pullback
            if now - pend["time"] > 900:
                del self.pending[(sym, tf)]
                return
            direction = pend["direction"]
            base = pend["base"]
            extreme = pend["extreme"]
            move = extreme - base
            if direction == "LONG":
                pullback_price = extreme - self.PULLBACK_PCT * move
                if price <= pullback_price:
                    # pullback hit - now enter, with duplicate guard
                    if (sym, tf) in self.spike_open:
                        del self.pending[(sym, tf)]
                        return
                    if self._has_live_position(sym):
                        print(f"[SPIKE] {sym} {tf} pullback hit but live position exists - SKIP duplicate", flush=True)
                        del self.pending[(sym, tf)]
                        return
                    sl_dist = self.SL_ATR_MULT * atr
                    sl = price - sl_dist
                    tp = price + self.TP_R * sl_dist
                    sl, tp = self._valid_sl_tp(sym, direction, price, sl, tp)
                    print(f"[SPIKE] {sym} {tf} PULLBACK entry {direction} @ {price} (spike was {base} -> {extreme}) SL={sl} TP={tp}", flush=True)
                    del self.pending[(sym, tf)]
                    self.spike_open.add((sym, tf))
                    ok = self.open_trade(sym, direction, price, sl, tp, f"SPIKE_{sym}_{tf}", volume=None)
                    if not ok:
                        self.spike_open.discard((sym, tf))
                        self.failed_at[(sym, tf)] = time.time()
            else:  # SHORT
                pullback_price = extreme + self.PULLBACK_PCT * abs(move)
                if price >= pullback_price:
                    if (sym, tf) in self.spike_open:
                        del self.pending[(sym, tf)]
                        return
                    if self._has_live_position(sym):
                        print(f"[SPIKE] {sym} {tf} pullback hit but live position exists - SKIP duplicate", flush=True)
                        del self.pending[(sym, tf)]
                        return
                    sl_dist = self.SL_ATR_MULT * atr
                    sl = price + sl_dist
                    tp = price - self.TP_R * sl_dist
                    sl, tp = self._valid_sl_tp(sym, direction, price, sl, tp)
                    print(f"[SPIKE] {sym} {tf} PULLBACK entry {direction} @ {price} (spike was {base} -> {extreme}) SL={sl} TP={tp}", flush=True)
                    del self.pending[(sym, tf)]
                    self.spike_open.add((sym, tf))
                    ok = self.open_trade(sym, direction, price, sl, tp, f"SPIKE_{sym}_{tf}", volume=None)
                    if not ok:
                        self.spike_open.discard((sym, tf))
                        self.failed_at[(sym, tf)] = time.time()
            return

        # --- NEW SPIKE DETECTION: do NOT enter yet, store for pullback ---
        move = price - old_p
        # V5: live tick spike - move in last 60s must be >=2.5 ATR
        # hist is tick history with timestamps, not M5 closes
        _now = time.time()
        _recent = [pp for ts, pp in hist if _now - ts <= self.SPIKE_WINDOW_S]
        if len(_recent) >= 2:
            _tick_move = price - _recent[0]
            if abs(_tick_move) < self.SPIKE_ATR_MULT * atr:
                return
            move = _tick_move
        # V5: big candle + strong momentum - body >=70%, close in 20% edge, 8/10 ticks same way
        _cand_range = max(_recent) - min(_recent) if _recent else 0
        if _cand_range < self.SPIKE_ATR_MULT * atr:
            return
        _body = abs(price - _recent[0]) if _recent else 0
        if _body < self.MIN_BODY_PCT * _cand_range:
            return
        _up_ticks = sum(1 for i in range(1, min(10, len(_recent))) if _recent[-i] > _recent[-i-1])
        _dn_ticks = sum(1 for i in range(1, min(10, len(_recent))) if _recent[-i] < _recent[-i-1])
        if move > 0 and _up_ticks < self.MIN_MOM_TICKS:
            return
        if move < 0 and _dn_ticks < self.MIN_MOM_TICKS:
            return
        if abs(move) < self.SPIKE_ATR_MULT * atr:
            return
        direction = "LONG" if move > 0 else "SHORT"
        if (sym, tf) in self.spike_open:
            return
        _cd = self.cooldown_until.get((sym, direction), 0)
        if now < _cd:
            return
        # V8 REFIRE: do NOT block on failed_at - fail must refire next tick until accepted.
        # failed_at is kept for logging only, never blocks.
        _fa = self.failed_at.get((sym, tf))
        if self._has_live_position(sym):
            return
        # store spike, wait for pullback - do NOT market in now
        _all = [pp for _, pp in hist]
        _true_base = min(_all) if direction == "LONG" else max(_all)
        self.pending[(sym, tf)] = {"direction": direction, "base": _true_base, "extreme": price, "atr": atr, "time": now}
        print(f"[SPIKE] {sym} {tf} spike {move:+.5f} = {abs(move)/atr:.2f} ATR({tf}) in {now-old_t:.0f}s -> {direction} - ENTER IMMEDIATELY - NO PULLBACK, NOT entering yet", flush=True)

    def on_profit(self, sym, tf, pos, current_price):
        if (sym, tf) not in self.spike_open:
            return None
        atr = self.get_atr(sym, tf)
        if not atr:
            return None
        entry = pos.price_open
        is_long = (pos.type == 0)
        risk = abs(entry - pos.sl) if pos.sl else self.SL_ATR_MULT * atr
        if risk <= 0 or pos.profit <= 0:
            return None
        # V5 AGGRESSIVE LOCK: only activate after +0.5R in price, not on +$1
        _move = (current_price - entry) if is_long else (entry - current_price)
        _move_r = _move / risk if risk > 0 else 0
        if _move_r < 0.5:
            return None
        if is_long:
            trail_sl = current_price - self.TRAIL_ATR_MULT * atr  # 0.10 ATR
            min_lock = entry + self.LOCK_ENTRY_R * risk  # entry + 0.40R
            new_sl = max(trail_sl, min_lock)
            if new_sl > pos.sl:
                return new_sl
        else:
            trail_sl = current_price + self.TRAIL_ATR_MULT * atr  # 0.10 ATR
            min_lock = entry - self.LOCK_ENTRY_R * risk  # entry - 0.40R
            new_sl = min(trail_sl, min_lock)
            if new_sl < pos.sl:
                return new_sl
        return None

    def on_close(self, sym, tf):
        now = time.time()
        self.spike_open.discard((sym, tf))
        self.pending.pop((sym, tf), None)
        self.cooldown_until[(sym, "LONG")] = now + self.COOLDOWN_SEC
        self.cooldown_until[(sym, "SHORT")] = now + self.COOLDOWN_SEC
