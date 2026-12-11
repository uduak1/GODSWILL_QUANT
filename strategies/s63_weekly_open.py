import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S63WeeklyOpen(BaseStrategy):
    def __init__(self):
        super().__init__("S63_WEEKLY_OPEN")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        
        df['week'] = df.index.isocalendar().week
        for i in range(1, len(df)):
            week_df = df[df['week'] == df['week'].iloc[i]]
            if len(week_df) < 2: continue
            w_open = week_df['open'].iloc[0]
            if df['high'].iloc[i] > w_open and df['close'].iloc[i] < w_open:
                entry, sl = df['close'].iloc[i], df['high'].iloc[i]
                risk = sl - entry
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=entry-(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("Weekly Open Sweep",)))
        
        return signals
