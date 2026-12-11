import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class NestedFVG(BaseStrategy):
    def __init__(self):
        super().__init__("S26_NESTED_FVG")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        highs, lows, closes = df['high'].values, df['low'].values, df['close'].values
        
        for i in range(4, len(df) - 1):
            # Bullish Nested FVG
            if highs[i-4] < lows[i-2] and highs[i-2] < lows[i]:
                entry = highs[i-2] + (lows[i] - highs[i-2]) * 0.5
                sl = highs[i-4] - (lows[i] - highs[i-2]) * 0.2
                risk = entry - sl
                if risk > 0:
                    signals.append(Signal(
                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                        direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl,
                        take_profit=entry + (risk*2.5), created_at=df.index[i].to_pydatetime(),
                        reasons=("Nested FVG", "Deep Imbalance")
                    ))
        return signals