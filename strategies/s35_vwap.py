import pandas as pd
import numpy as np
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class VWAPReversion(BaseStrategy):
    def __init__(self):
        super().__init__("S35_VWAP_REVERSION")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        
        # Calculate rolling 20-period VWAP
        typical = (df['high'] + df['low'] + df['close']) / 3
        vwap = (typical * df['tick_volume']).rolling(20).sum() / df['tick_volume'].rolling(20).sum()
        std = df['close'].rolling(20).std()
        
        for i in range(20, len(df)):
            # Price is 2 Std Devs below VWAP
            if df['close'].iloc[i] < vwap.iloc[i] - (std.iloc[i] * 2):
                entry = df['close'].iloc[i]
                sl = entry - (std.iloc[i] * 0.5)
                risk = entry - sl
                if risk > 0:
                    signals.append(Signal(
                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                        direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl,
                        take_profit=vwap.iloc[i], created_at=df.index[i].to_pydatetime(),
                        reasons=("VWAP Reversion", "2 Std Dev Below")
                    ))
        return signals