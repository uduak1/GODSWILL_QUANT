import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class AsianRangeBreakout(BaseStrategy):
    def __init__(self):
        super().__init__("S29_ASIAN_BREAKOUT")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        df = df.copy()
        df['hour'] = df.index.hour
        
        for i in range(24, len(df) - 1):
            current = df.iloc[i]
            # London Open (07:00 UTC)
            if current['hour'] == 7:
                asian = df[(df.index.normalize() == pd.Timestamp(current.name.date())) & (df['hour'] < 7)]
                if len(asian) < 3: continue
                
                a_high, a_low = asian['high'].max(), asian['low'].min()
                
                if current['close'] > a_high:
                    entry = current['close']
                    sl = a_low
                    risk = entry - sl
                    if risk > 0:
                        signals.append(Signal(
                            strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                            direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl,
                            take_profit=entry + (risk*1.5), created_at=df.index[i].to_pydatetime(),
                            reasons=("Asian Breakout", "London Open Bullish")
                        ))
                elif current['close'] < a_low:
                    entry = current['close']
                    sl = a_high
                    risk = sl - entry
                    if risk > 0:
                        signals.append(Signal(
                            strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                            direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl,
                            take_profit=entry - (risk*1.5), created_at=df.index[i].to_pydatetime(),
                            reasons=("Asian Breakout", "London Open Bearish")
                        ))
        return signals
