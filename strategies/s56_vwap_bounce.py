import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class S56VwapBounce(BaseStrategy):
    def __init__(self):
        super().__init__("S56_VWAP_BOUNCE")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        
        vwap = (df['close'] * df['tick_volume']).rolling(20).sum() / df['tick_volume'].rolling(20).sum()
        for i in range(20, len(df)):
            if df['low'].iloc[i] <= vwap.iloc[i] and df['close'].iloc[i] > vwap.iloc[i] and df['close'].iloc[i] > df['open'].iloc[i]:
                entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                risk = entry - sl
                if risk > 0: signals.append(Signal(strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe), direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=entry+(risk*2), created_at=df.index[i].to_pydatetime(), reasons=("VWAP Bounce",)))
        
        return signals
