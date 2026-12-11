import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S47LondonKz(BaseStrategy):
    def __init__(self):
        super().__init__("S47_LONDON_KILLZONE")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 24: return signals
        
        df['hour'] = df.index.hour
        ema = df['close'].ewm(span=20).mean()
        for i in range(20, len(df)):
            if 7 <= df['hour'].iloc[i] <= 10 and df['close'].iloc[i] > ema.iloc[i] and df['close'].iloc[i-1] <= ema.iloc[i-1]:
                entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                risk = entry - sl
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("London KZ",)))
        
        return signals
