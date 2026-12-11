import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S511000Reversal(BaseStrategy):
    def __init__(self):
        super().__init__("S51_1000_REVERSAL")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 24: return signals
        
        df['hour'] = df.index.hour; df['minute'] = df.index.minute
        for i in range(5, len(df)):
            if df['hour'].iloc[i] == 10 and df['minute'].iloc[i] == 0:
                if df['high'].iloc[i] > df['high'].iloc[i-3:i].max() and df['close'].iloc[i] < df['open'].iloc[i]:
                    entry, sl = df['close'].iloc[i], df['high'].iloc[i]
                    risk = sl - entry
                    if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=entry-(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("10AM Reversal",)))
        
        return signals
