import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S69Asian50(BaseStrategy):
    def __init__(self):
        super().__init__("S69_ASIAN_50")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 24: return signals
        
        df['hour'] = df.index.hour
        for i in range(24, len(df)):
            if df['hour'].iloc[i] == 13:
                asian = df[(df.index.normalize() == pd.Timestamp(df.index.date[i])) & (df['hour'] < 7)]
                if len(asian) < 3: continue
                mid = (asian['high'].max() + asian['low'].min()) / 2
                if df['low'].iloc[i] <= mid and df['close'].iloc[i] > mid:
                    entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                    risk = entry - sl
                    if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("Asian 50%",)))
        
        return signals

