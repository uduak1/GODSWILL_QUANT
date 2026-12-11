import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class SessionExtremePurge(BaseStrategy):
    def __init__(self):
        super().__init__("S22_SESSION_PURGE")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        df = df.copy()
        df['hour'] = df.index.hour
        
        for i in range(24, len(df)):
            current = df.iloc[i]
            # Trade during NY session (13:00 - 16:00 UTC)
            if not (13 <= current['hour'] <= 16): continue
            
            # Asian session range
            asian_candles = df[(df.index.normalize() == pd.Timestamp(current.name.date())) & (df['hour'] < 7)]
            if len(asian_candles) < 3: continue
            
            asian_high = asian_candles['high'].max()
            asian_low = asian_candles['low'].min()
            avg_range = (df['high'] - df['low']).iloc[i-10:i].mean()
            
            if current['high'] > asian_high and current['close'] < asian_high:
                entry = current['close']
                sl = current['high'] + (avg_range * 0.2)
                risk = sl - entry
                if risk > 0:
                    tp = entry - (risk * 2.0)
                    signals.append(Signal(
                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                        direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=tp,
                        created_at=df.index[i].to_pydatetime(), reasons=("Session Purge Short", "Asian High Swept")
                    ))
            
            elif current['low'] < asian_low and current['close'] > asian_low:
                entry = current['close']
                sl = current['low'] - (avg_range * 0.2)
                risk = entry - sl
                if risk > 0:
                    tp = entry + (risk * 2.0)
                    signals.append(Signal(
                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                        direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=tp,
                        created_at=df.index[i].to_pydatetime(), reasons=("Session Purge Long", "Asian Low Swept")
                    ))
        return signals
