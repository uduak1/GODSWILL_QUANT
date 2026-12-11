import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S80HsFvg(BaseStrategy):
    def __init__(self):
        super().__init__("S80_HS_FVG")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 30: return signals
        
        for i in range(30, len(df)):
            if df['low'].iloc[i-10] < df['low'].iloc[i-20] and df['low'].iloc[i-20] < df['low'].iloc[i-30]:
                if df['close'].iloc[i] > df['high'].iloc[i-10]:
                    entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                    risk = entry - sl
                    if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("H&S Inverse",)))
        
        return signals
