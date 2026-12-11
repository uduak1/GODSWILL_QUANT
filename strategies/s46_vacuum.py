import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S46Vacuum(BaseStrategy):
    def __init__(self):
        super().__init__("S46_VACUUM")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        
        highs, lows, closes, opens = df['high'].values, df['low'].values, df['close'].values, df['open'].values
        for i in range(2, len(df)):
            if opens[i] > highs[i-1] + (highs[i-1] - lows[i-1]) * 0.5:
                entry, sl = closes[i], lows[i]
                risk = entry - sl
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("Vacuum Block",)))
        
        return signals
