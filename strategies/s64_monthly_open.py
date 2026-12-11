import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S64MonthlyOpen(BaseStrategy):
    def __init__(self):
        super().__init__("S64_MONTHLY_OPEN")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        
        df['month'] = df.index.month
        for i in range(1, len(df)):
            month_df = df[df['month'] == df['month'].iloc[i]]
            if len(month_df) < 2: continue
            m_open = month_df['open'].iloc[0]
            if df['low'].iloc[i] < m_open and df['close'].iloc[i] > m_open:
                entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                risk = entry - sl
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("Monthly Open Sweep",)))
        
        return signals
