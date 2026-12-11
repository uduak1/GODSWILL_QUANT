import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S70SmtDiv(BaseStrategy):
    def __init__(self):
        super().__init__("S70_SMT_DIV")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        
        ema_f = df['close'].ewm(span=10).mean()
        ema_s = df['close'].ewm(span=30).mean()
        for i in range(30, len(df)):
            if df['high'].iloc[i] > df['high'].iloc[i-10:i].max() and ema_f.iloc[i] < ema_s.iloc[i]:
                entry, sl = df['close'].iloc[i], df['high'].iloc[i]
                risk = sl - entry
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=entry-(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("SMT Div Proxy",)))
        
        return signals
