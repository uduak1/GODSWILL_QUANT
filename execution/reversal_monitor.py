# execution/reversal_monitor.py
# ALL 54 strategies: own monitor, SAME rule
# Profit > 0 -> CLOSE old + OPEN reverse
# Loss <= 0 -> CLOSE old + OPEN reverse (no hedge)

import re
import MetaTrader5 as mt5
from strategies.reversal_map import get_monitor

class ReversalMonitor:
    def __init__(self, get_candles_fn, get_strategy_signal_fn, close_fn, open_fn):
        self.get_candles = get_candles_fn
        self.get_signal = get_strategy_signal_fn
        self.close_trade = close_fn
        self.open_trade = open_fn
        self.reversed_tickets = set()

    def check_all(self, open_positions):
        for pos in open_positions:
            if pos.ticket in self.reversed_tickets:
                continue
            if pos.comment and pos.comment.startswith("REV_"):
                continue
            strategy, tf = self._parse_comment(pos.comment or "")
            if not strategy or get_monitor(strategy) is None:
                continue
            candles = self.get_candles(pos.symbol, tf)
            if not candles or len(candles) < 5:
                continue
            now_signal = self.get_signal(strategy, pos.symbol, tf, candles)
            if now_signal is None:
                continue
            is_long = (pos.type == 0)
            is_reversal = (is_long and now_signal == "SHORT") or ((not is_long) and now_signal == "LONG")
            if not is_reversal:
                continue
            # V10 REVERSAL: only reverse WINNING trades. Never reverse a loss.
            # Loss -> SKIP, do NOT close, do NOT reverse. Let SL hit. Do NOT add to reversed_tickets,
            # so if it later turns profitable it can still reverse.
            if pos.profit <= 0:
                continue
            # Max 1 reverse per symbol per 15 min
            import time as _time
            _now = _time.time()
            _last = getattr(self, 'last_reverse_time', {}).get(pos.symbol, 0)
            if _now - _last < 900:
                continue
            # Max 3 reversal positions open globally
            _rev_open = sum(1 for _p in open_positions if getattr(_p, 'comment', '') and str(_p.comment).startswith('REV_'))
            if _rev_open >= 3:
                print(f"[REVERSAL] SKIP {pos.symbol} - already {_rev_open} reversal positions open (max 3)", flush=True)
                continue
            # MIN PROFIT FLOOR: $1.04 reversal pays more in spread/swap than it makes. Skip dust.
            if pos.profit < 5.0:
                continue
            # COOLDOWN ON ATTEMPT: even if close fails, do not retry same symbol for 15 min.
            # Otherwise a failing close prints [REVERSAL] every 1s poll forever.
            if not hasattr(self, 'last_reverse_time'):
                self.last_reverse_time = {}
            self.last_reverse_time[pos.symbol] = _now
            _closed = self.close_trade(pos.ticket)
            if not _closed:
                print(f"[REVERSAL] FAIL close {pos.symbol} ticket={pos.ticket} profit=${pos.profit:.2f} - close returned False, cooldown set, will retry after 15 min", flush=True)
                continue
            _opened = self._open_reversal(pos, now_signal, candles)
            if not _opened:
                print(f"[REVERSAL] FAIL open {pos.symbol} ticket={pos.ticket} - closed OK but reverse open failed, NOT re-adding", flush=True)
                continue
            # Only print SUCCESS after close AND open both succeeded.
            print(f"[REVERSAL] {pos.symbol} {pos.comment} {now_signal} PROFIT ${pos.profit:.2f} -> CLOSE + REVERSE OK", flush=True)
            self.reversed_tickets.add(pos.ticket)

    def _open_reversal(self, pos, new_dir, candles):
        last_close = candles[-1].close
        sl_dist = abs(pos.sl - pos.price_open) if pos.sl else 0
        sl = last_close + sl_dist if new_dir == "SHORT" else last_close - sl_dist
        tp = last_close - 2*sl_dist if new_dir == "SHORT" else last_close + 2*sl_dist
        self.open_trade(pos.symbol, new_dir, last_close, sl, tp, f"REV_{pos.comment}", volume=pos.volume)

    def _parse_comment(self, comment):
        # Comment is like S06_BREAKOUT_RETEST_TUNED..._M30 or S13_MOMENTUM..._H8
        # TF is NOT p[1] - scan for a real TF token anywhere in the comment
        if not comment:
            return None, None
        parts = comment.split("_")
        strategy = None
        if parts and parts[0].startswith("S"):
            strategy = parts[0]
        tf = None
        for tok in parts:
            if re.fullmatch(r"(M1|M2|M3|M4|M5|M6|M10|M12|M15|M20|M30|H1|H2|H3|H4|H6|H8|H12|D1|W1|MN1)", tok):
                tf = tok
                break
        if not strategy or not tf:
            return None, None
        return strategy, tf
