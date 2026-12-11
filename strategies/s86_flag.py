import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S86Flag(BaseStrategy):
    def __init__(self):
        super().__init__("S86_FLAG")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        
        for i in range(20, len(df)):
            if df['close'].iloc[i-10] > df['close'].iloc[i-20] * 1.02 and df['high'].iloc[i-5:i].max() - df['low'].iloc[i-5:i].min() < df['close'].iloc[i-10] * 0.005:
                if df['close'].iloc[i] > df['high'].iloc[i-5:i].max():
                    entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                    risk = entry - sl
                    if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("Bull Flag",)))
        
        return signals
