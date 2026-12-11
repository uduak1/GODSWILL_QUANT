import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from market_structure.swings import SwingDetector
from market_structure.liquidity import LiquidityAnalyzer
from market_structure.fvg import FVGAnalyzer
from market_structure.order_block import OrderBlockAnalyzer
from market_structure.structure import StructureAnalyzer
from strategies.base import BaseStrategy


class MultiStructureConfluence(BaseStrategy):
    def __init__(self):
        super().__init__("S10_MULTI_STRUCTURE")

    def generate_signals(
        self, df: pd.DataFrame, symbol: str, timeframe: str
    ) -> list[Signal]:
        signals = []
        swings = SwingDetector(2, 2).find_swings(df)

        sweeps = LiquidityAnalyzer(swings).find_sweeps(df)
        structures = StructureAnalyzer(swings).find_events(df)
        obs = OrderBlockAnalyzer(structures).find_order_blocks(df)
        fvgs = FVGAnalyzer().find_fvgs(df)

        # Find a sweep, followed by a CHOCH, followed by an OB and FVG in the
        # same direction.
        # PERF FIX 2026-12-06: index OB/FVG by bar - old code scanned all OB/FVG
        # for every sweep x struct pair (O(N*M*(K+L)), hung on 3000 bars).
        # Same logic, only checks bars within +/-5 of the CHOCH.
        from collections import defaultdict as _dd
        _obs_by_bar = _dd(list)
        for _ob in obs:
            _obs_by_bar[int(_ob.index)].append(_ob)
        _fvg_by_bar = _dd(list)
        for _f in fvgs:
            _fvg_by_bar[int(_f.index)].append(_f)
        _choch = [s for s in structures if "CHOCH" in s.event_type]
        for sweep in sweeps:
            for struct in _choch:
                if struct.index <= sweep.index:
                    continue

                is_bullish = "BULLISH" in struct.event_type

                # OB and FVG must agree with the CHOCH direction.
                # Only bars struct.index-4 .. struct.index+4 can satisfy abs() < 5
                _window = range(int(struct.index) - 4, int(struct.index) + 5)
                has_ob = any(
                    ob.is_bullish == is_bullish
                    for _b in _window
                    for ob in _obs_by_bar.get(_b, ())
                )
                has_fvg = any(
                    fvg.is_bullish == is_bullish
                    for _b in _window
                    for fvg in _fvg_by_bar.get(_b, ())
                )
                if not (has_ob and has_fvg):
                    continue

                entry = struct.price
                sl = sweep.swept_level

                # Direction sanity: the sweep must be on the opposite side of
                # the CHOCH.
                #
                #   Bullish CHOCH -> the preceding sweep must have taken out a
                #                    low (liquidity grab below), so SL sits
                #                    BELOW entry.
                #   Bearish CHOCH -> the preceding sweep must have taken out a
                #                    high (liquidity grab above), so SL sits
                #                    ABOVE entry.
                #
                # Without this check, an unrelated same-side sweep could be
                # used as the stop, producing SL/TP on the wrong side of
                # entry. Observed in live runs:
                #   #BTCUSD H1 LONG  entry 59412.62  SL 60058.25  (SL above)
                #   UKOIL   M15 SHORT entry 91.71    SL 90.81     (SL below)
                if is_bullish and not (sl < entry):
                    continue
                if not is_bullish and not (sl > entry):
                    continue

                risk = abs(entry - sl)
                if risk <= 0:
                    continue

                # 3R target, direction-aware.
                tp = entry + risk * 3.0 if is_bullish else entry - risk * 3.0
                direction = (
                    SignalDirection.LONG if is_bullish
                    else SignalDirection.SHORT
                )

                signals.append(Signal(
                    strategy_id=self.strategy_id,
                    symbol=symbol,
                    timeframe=Timeframe(timeframe),
                    direction=direction,
                    entry_price=entry,
                    stop_loss=sl,
                    take_profit=tp,
                    created_at=df.index[struct.index].to_pydatetime(),
                    reasons=("Sweep", "CHOCH", "OB", "FVG"),
                ))
                break

        return signals