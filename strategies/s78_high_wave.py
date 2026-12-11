import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S78HighWave(BaseStrategy):
    def __init__(self):
        super().__init__("S78_HIGH_WAVE")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        
        for i in range(20, len(df)):
            rng = df['high'].iloc[i] - df['low'].iloc[i]
            body = abs(df['close'].iloc[i] - df['open'].iloc[i])
            if rng > (df['high'].iloc[i-20:i] - df['low'].iloc[i-20:i]).mean() * 2 and body < rng * 0.2:
                entry, sl = df['close'].iloc[i], df['high'].iloc[i]
                risk = sl - entry
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=entry-(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("High Wave",)))
        
        return signals
