import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S49MidnightBias(BaseStrategy):
    def __init__(self):
        super().__init__("S49_MIDNIGHT_BIAS")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        
        df['date'] = df.index.date
        for i in range(1, len(df)):
            today = df[df['date'] == df['date'].iloc[i]]
            if len(today) < 2: continue
            open_price = today['open'].iloc[0]
            if df['close'].iloc[i] > open_price and df['close'].iloc[i-1] <= open_price:
                entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                risk = entry - sl
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("Midnight Bias",)))
        
        return signals
