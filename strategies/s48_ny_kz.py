import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S48NyKz(BaseStrategy):
    def __init__(self):
        super().__init__("S48_NY_KILLZONE")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 24: return signals
        
        df['hour'] = df.index.hour
        ema = df['close'].ewm(span=20).mean()
        for i in range(20, len(df)):
            if 13 <= df['hour'].iloc[i] <= 16 and df['close'].iloc[i] < ema.iloc[i] and df['close'].iloc[i-1] >= ema.iloc[i-1]:
                entry, sl = df['close'].iloc[i], df['high'].iloc[i]
                risk = sl - entry
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=entry-(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("NY KZ",)))
        
        return signals
