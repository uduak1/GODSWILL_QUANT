import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class AMDSweep(BaseStrategy):
    def __init__(self):
        super().__init__("S31_AMD_SWEEP")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        highs, lows, closes, opens = df['high'].values, df['low'].values, df['close'].values, df['open'].values
        avg_body = (df['close'] - df['open']).abs().mean()
        
        for i in range(10, len(df) - 1):
            # Manipulation: Sweep of 5-bar high, close lower (Bearish)
            recent_high = highs[i-5:i].max()
            if highs[i] > recent_high and closes[i] < recent_high:
                if (opens[i] - closes[i]) > avg_body * 1.2: # Strong displacement
                    entry = closes[i]
                    sl = highs[i]
                    risk = sl - entry
                    if risk > 0:
                        signals.append(Signal(
                            strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                            direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl,
                            take_profit=entry - (risk*2), created_at=df.index[i].to_pydatetime(),
                            reasons=("AMD Sweep", "Manipulation Rejection")
                        ))
        return signals