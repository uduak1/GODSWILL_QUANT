import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S58Vah(BaseStrategy):
    def __init__(self):
        super().__init__("S58_VAH")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        
        for i in range(50, len(df)):
            recent = df.iloc[i-50:i]
            vah = recent['high'].quantile(0.8)
            if df['high'].iloc[i] >= vah and df['close'].iloc[i] < vah:
                entry, sl = df['close'].iloc[i], df['high'].iloc[i]
                risk = sl - entry
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=entry-(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("VAH Reversal",)))
        
        return signals
