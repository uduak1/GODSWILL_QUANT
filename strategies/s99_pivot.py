import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S99Pivot(BaseStrategy):
    def __init__(self):
        super().__init__("S99_PIVOT")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        
        daily = df.resample('D').agg({'high': 'max', 'low': 'min', 'close': 'last'}).shift(1)
        for i in range(1, len(df)):
            day = daily.loc[daily.index < pd.Timestamp(df.index.date[i])]
            if day.empty: continue
            pivot = (day['high'].iloc[-1] + day['low'].iloc[-1] + day['close'].iloc[-1]) / 3
            if df['low'].iloc[i] <= pivot and df['close'].iloc[i] > pivot:
                entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                risk = entry - sl
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("Pivot Rev",)))
        
        return signals

