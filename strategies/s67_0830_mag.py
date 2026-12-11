import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S670830Mag(BaseStrategy):
    def __init__(self):
        super().__init__("S67_0830_MAG")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 24: return signals
        
        df['hour'] = df.index.hour; df['minute'] = df.index.minute
        for i in range(1, len(df)):
            if df['hour'].iloc[i] == 8 and df['minute'].iloc[i] == 30:
                o = df['open'].iloc[i]
                if abs(df['low'].iloc[i] - o) < o * 0.0005 and df['close'].iloc[i] > o:
                    entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                    risk = entry - sl
                    if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("08:30 Mag",)))
        
        return signals
