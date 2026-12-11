import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S52LondonClose(BaseStrategy):
    def __init__(self):
        super().__init__("S52_LONDON_CLOSE")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 24: return signals
        
        df['hour'] = df.index.hour
        for i in range(5, len(df)):
            if df['hour'].iloc[i] == 16:
                if df['low'].iloc[i] < df['low'].iloc[i-3:i].min() and df['close'].iloc[i] > df['open'].iloc[i]:
                    entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                    risk = entry - sl
                    if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("London Close",)))
        
        return signals
