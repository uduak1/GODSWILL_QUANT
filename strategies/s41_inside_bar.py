import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class InsideBarFalse(BaseStrategy):
    def __init__(self):
        super().__init__("S41_INSIDE_BAR_FALSE")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        
        for i in range(2, len(df) - 1):
            # Inside Bar at i-1
            if df['high'].iloc[i-1] < df['high'].iloc[i-2] and df['low'].iloc[i-1] > df['low'].iloc[i-2]:
                # Breakout above inside bar, but close below
                if df['high'].iloc[i] > df['high'].iloc[i-1] and df['close'].iloc[i] < df['low'].iloc[i-1]:
                    entry, sl = df['close'].iloc[i], df['high'].iloc[i]
                    risk = sl - entry
                    if risk > 0:
                        signals.append(Signal(
                            strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                            direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl,
                            take_profit=entry - (risk*2), created_at=df.index[i].to_pydatetime(),
                            reasons=("Inside Bar False", "Bearish Rejection")
                        ))
        return signals