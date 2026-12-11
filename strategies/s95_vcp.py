import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S95Vcp(BaseStrategy):
    def __init__(self):
        super().__init__("S95_VCP")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        
        rng = df['high'] - df['low']
        for i in range(20, len(df)):
            if rng.iloc[i] < rng.iloc[i-5] < rng.iloc[i-10] and df['close'].iloc[i] > df['open'].iloc[i]:
                entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                risk = entry - sl
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("VCP",)))
        
        return signals
