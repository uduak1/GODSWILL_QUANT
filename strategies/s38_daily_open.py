import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class DailyOpenSweep(BaseStrategy):
    def __init__(self):
        super().__init__("S38_DAILY_OPEN")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        df = df.copy()
        df['date'] = df.index.date
        df['hour'] = df.index.hour
        
        for i in range(2, len(df)):
            day_start = df[df['date'] == df['date'].iloc[i]].iloc[0]
            daily_open = day_start['open']
            
            if df['hour'].iloc[i] >= 2: # Give it time to move
                # Sweep High and close below
                if df['high'].iloc[i] > daily_open and df['close'].iloc[i] < daily_open:
                    entry, sl = df['close'].iloc[i], df['high'].iloc[i]
                    risk = sl - entry
                    if risk > 0:
                        signals.append(Signal(
                            strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                            direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl,
                            take_profit=entry - (risk*2), created_at=df.index[i].to_pydatetime(),
                            reasons=("Daily Open Sweep", "Bearish Rejection")
                        ))
        return signals