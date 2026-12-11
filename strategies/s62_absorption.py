import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S62Absorption(BaseStrategy):
    def __init__(self):
        super().__init__("S62_ABSORPTION")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        
        avg_vol = df['tick_volume'].rolling(20).mean()
        avg_body = (df['close'] - df['open']).abs().rolling(20).mean()
        for i in range(20, len(df)):
            if df['tick_volume'].iloc[i] > avg_vol.iloc[i] * 2 and abs(df['close'].iloc[i] - df['open'].iloc[i]) < avg_body.iloc[i] * 0.5:
                if df['close'].iloc[i] > df['open'].iloc[i]:
                    entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                    risk = entry - sl
                    if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("Absorption",)))
        
        return signals
