import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class SilverBullet(BaseStrategy):
    def __init__(self):
        super().__init__("S28_SILVER_BULLET")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        df = df.copy()
        df['hour'] = df.index.hour
        df['minute'] = df.index.minute
        highs, lows = df['high'].values, df['low'].values
        
        for i in range(2, len(df) - 1):
            # 10:00 to 11:00 EST (assuming df is UTC, 10 EST = 15 UTC)
            if df['hour'].iloc[i] == 15:
                if highs[i-2] < lows[i]: # Bullish FVG
                    entry = (highs[i-2] + lows[i]) / 2
                    sl = highs[i-2] - (lows[i] - highs[i-2]) * 0.2
                    risk = entry - sl
                    if risk > 0:
                        signals.append(Signal(
                            strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                            direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl,
                            take_profit=entry + (risk*2), created_at=df.index[i].to_pydatetime(),
                            reasons=("Silver Bullet", "10AM FVG")
                        ))
        return signals