import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class OutsideBar(BaseStrategy):
    def __init__(self):
        super().__init__("S42_OUTSIDE_BAR")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        
        for i in range(3, len(df) - 1):
            # Engulfing previous 2 candles
            if df['close'].iloc[i] > df['open'].iloc[i]: # Bullish
                if df['close'].iloc[i] > df['high'].iloc[i-2] and df['low'].iloc[i] < df['low'].iloc[i-2]:
                    entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                    risk = entry - sl
                    if risk > 0:
                        signals.append(Signal(
                            strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                            direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl,
                            take_profit=entry + (risk*2), created_at=df.index[i].to_pydatetime(),
                            reasons=("Outside Bar", "Bullish Engulfing")
                        ))
        return signals