import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class ORB(BaseStrategy):
    def __init__(self):
        super().__init__("S30_ORB")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        df = df.copy()
        df['hour'] = df.index.hour
        df['minute'] = df.index.minute
        
        for i in range(24, len(df) - 1):
            current = df.iloc[i]
            # 13:45 UTC (08:45 EST) - End of ORB
            if current['hour'] == 13 and current['minute'] == 45:
                orb = df[(df['hour'] == 13) & (df['minute'] < 45)]
                if len(orb) < 2: continue
                
                orb_high, orb_low = orb['high'].max(), orb['low'].min()
                
                if current['close'] > orb_high:
                    entry = current['close']
                    sl = orb_low
                    risk = entry - sl
                    if risk > 0:
                        signals.append(Signal(
                            strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                            direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl,
                            take_profit=entry + (risk*2), created_at=df.index[i].to_pydatetime(),
                            reasons=("ORB", "NY Open Long")
                        ))
        return signals