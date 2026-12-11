import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S65StdDev(BaseStrategy):
    def __init__(self):
        super().__init__("S65_STD_DEV")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        
        std = df['close'].rolling(20).std()
        mean = df['close'].rolling(20).mean()
        for i in range(20, len(df)):
            if df['close'].iloc[i] < mean.iloc[i] - (std.iloc[i] * 3):
                entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                risk = entry - sl
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=mean.iloc[i], created_at=df.index[i].to_pydatetime(), reasons=("Std Dev Fade",)))
        
        return signals
