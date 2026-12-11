import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from market_structure.swings import SwingDetector
from strategies.base import BaseStrategy

class InducementSweep(BaseStrategy):
    def __init__(self):
        super().__init__("S17_INDUCEMENT_SWEEP")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        # Use a very tight swing detector to find minor "inducement" swings
        swings = SwingDetector(left_bars=1, right_bars=1).find_swings(df)
        if len(swings) < 2: return signals
        
        avg_body = (df['close'] - df['open']).abs().mean()
        
        for i in range(10, len(df)):
            current = df.iloc[i]
            
            # Find the most recent confirmed minor swing
            prior_swings = [s for s in swings if s.confirmed_at_index < i]
            if not prior_swings: continue
            recent_swing = prior_swings[-1]
            
            # Bullish Inducement (Sweep minor low, then massive bullish engulfing)
            if not recent_swing.is_high and current['low'] < recent_swing.price:
                body = current['close'] - current['open']
                if body > (avg_body * 1.5) and current['close'] > recent_swing.price:
                    entry = current['close']
                    sl = current['low']
                    risk = entry - sl
                    if risk > 0:
                        tp = entry + (risk * 2.5)
                        signals.append(Signal(
                            strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                            direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=tp,
                            created_at=df.index[i].to_pydatetime(), reasons=("Inducement Sweep Long", "Minor Low Swept")
                        ))
            
            # Bearish Inducement (Sweep minor high, then massive bearish engulfing)
            elif recent_swing.is_high and current['high'] > recent_swing.price:
                body = current['open'] - current['close']
                if body > (avg_body * 1.5) and current['close'] < recent_swing.price:
                    entry = current['close']
                    sl = current['high']
                    risk = sl - entry
                    if risk > 0:
                        tp = entry - (risk * 2.5)
                        signals.append(Signal(
                            strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                            direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=tp,
                            created_at=df.index[i].to_pydatetime(), reasons=("Inducement Sweep Short", "Minor High Swept")
                        ))
        return signals