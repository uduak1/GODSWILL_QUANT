import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S45Propulsion(BaseStrategy):
    def __init__(self):
        super().__init__("S45_PROPULSION")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        
        highs, lows, closes, opens = df['high'].values, df['low'].values, df['close'].values, df['open'].values
        for i in range(5, len(df)):
            if highs[i-2] < lows[i] and closes[i-1] > opens[i-1] and lows[i] > closes[i-1]:
                entry, sl = closes[i], lows[i]
                risk = entry - sl
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("Propulsion Block",)))
        
        return signals
