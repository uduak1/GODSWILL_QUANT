import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S85Wedge(BaseStrategy):
    def __init__(self):
        super().__init__("S85_WEDGE")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 30: return signals
        
        for i in range(30, len(df)):
            if df['high'].iloc[i] > df['high'].iloc[i-10] and df['high'].iloc[i-10] < df['high'].iloc[i-20] and df['close'].iloc[i] > df['open'].iloc[i]:
                entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                risk = entry - sl
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("Wedge Break",)))
        
        return signals
