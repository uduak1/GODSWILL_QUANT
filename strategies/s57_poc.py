import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S57Poc(BaseStrategy):
    def __init__(self):
        super().__init__("S57_POC")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        
        for i in range(50, len(df)):
            recent = df.iloc[i-50:i]
            poc = recent.loc[recent['tick_volume'].idxmax(), 'close']
            if df['low'].iloc[i] <= poc and df['close'].iloc[i] > poc:
                entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                risk = entry - sl
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("POC Bounce",)))
        
        return signals
