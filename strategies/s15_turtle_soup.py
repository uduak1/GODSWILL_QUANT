import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class TurtleSoup(BaseStrategy):
    def __init__(self):
        super().__init__("S15_TURTLE_SOUP")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 25: return signals
        
        # 20-period high/low
        high_20 = df['high'].rolling(20).max().shift(1)
        low_20 = df['low'].rolling(20).min().shift(1)
        
        for i in range(20, len(df)):
            current = df.iloc[i]
            avg_range = (df['high'] - df['low']).iloc[i-20:i].mean()
            
            # Short: Sweep high but close back below
            if current['high'] > high_20.iloc[i] and current['close'] < high_20.iloc[i]:
                entry = current['close']
                sl = current['high'] + (avg_range * 0.5)
                risk = sl - entry
                if risk > 0:
                    tp = entry - (risk * 2.0)
                    signals.append(Signal(
                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                        direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=tp,
                        created_at=df.index[i].to_pydatetime(), reasons=("Turtle Soup Short", "20-Bar Sweep")
                    ))
            
            # Long: Sweep low but close back above
            elif current['low'] < low_20.iloc[i] and current['close'] > low_20.iloc[i]:
                entry = current['close']
                sl = current['low'] - (avg_range * 0.5)
                risk = entry - sl
                if risk > 0:
                    tp = entry + (risk * 2.0)
                    signals.append(Signal(
                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                        direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=tp,
                        created_at=df.index[i].to_pydatetime(), reasons=("Turtle Soup Long", "20-Bar Sweep")
                    ))
        return signals