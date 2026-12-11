import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class FibDaily(BaseStrategy):
    def __init__(self):
        super().__init__("S40_FIB_DAILY")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 100: return signals
        daily = df.resample('D').agg({'high': 'max', 'low': 'min'}).shift(1)
        
        for i in range(1, len(df)):
            current = df.iloc[i]
            prev = daily.loc[daily.index < pd.Timestamp(current.name.date())]
            if prev.empty: continue
            
            pdh, pdl = prev['high'].iloc[-1], prev['low'].iloc[-1]
            fib_618 = pdh - (pdh - pdl) * 0.618
            
            if current['high'] > fib_618 and current['close'] < fib_618:
                entry, sl = current['close'], current['high']
                risk = sl - entry
                if risk > 0:
                    signals.append(Signal(
                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                        direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl,
                        take_profit=entry - (risk*2), created_at=df.index[i].to_pydatetime(),
                        reasons=("Fib 0.618", "Bearish Rejection")
                    ))
        return signals
