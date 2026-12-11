import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S59Val(BaseStrategy):
    def __init__(self):
        super().__init__("S59_VAL")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        
        for i in range(50, len(df)):
            recent = df.iloc[i-50:i]
            val = recent['low'].quantile(0.2)
            if df['low'].iloc[i] <= val and df['close'].iloc[i] > val:
                entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                risk = entry - sl
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("VAL Bounce",)))
        
        return signals
