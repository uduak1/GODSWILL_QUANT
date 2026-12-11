import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S500830Candle(BaseStrategy):
    def __init__(self):
        super().__init__("S50_0830_CANDLE")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 24: return signals
        
        df['hour'] = df.index.hour; df['minute'] = df.index.minute
        for i in range(1, len(df)):
            if df['hour'].iloc[i] == 8 and df['minute'].iloc[i] == 30:
                if df['close'].iloc[i] > df['open'].iloc[i]:
                    entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                    risk = entry - sl
                    if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*1.5), created_at=df.index[i].to_pydatetime(), reasons=("08:30 Candle",)))
        
        return signals
