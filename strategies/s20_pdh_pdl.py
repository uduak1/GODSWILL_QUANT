import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class PDH_PDL_Sweep(BaseStrategy):
    def __init__(self):
        super().__init__("S20_PDH_PDL_SWEEP")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 100: return signals
        
        # Resample to Daily to get PDH/PDL
        daily = df.resample('D').agg({'high': 'max', 'low': 'min'}).shift(1)
        
        for i in range(1, len(df)):
            current = df.iloc[i]
            prev_day = daily.loc[daily.index < pd.Timestamp(current.name.date())]
            if prev_day.empty: continue
            
            pdh = prev_day['high'].iloc[-1]
            pdl = prev_day['low'].iloc[-1]
            avg_range = (df['high'] - df['low']).iloc[i-10:i].mean()
            
            # PDH Sweep (Short)
            if current['high'] > pdh and current['close'] < pdh:
                entry = current['close']
                sl = current['high'] + (avg_range * 0.2)
                risk = sl - entry
                if risk > 0:
                    tp = entry - (risk * 2.0)
                    signals.append(Signal(
                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                        direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=tp,
                        created_at=df.index[i].to_pydatetime(), reasons=("PDH Sweep Short", "Failed Breakout")
                    ))
            
            # PDL Sweep (Long)
            elif current['low'] < pdl and current['close'] > pdl:
                entry = current['close']
                sl = current['low'] - (avg_range * 0.2)
                risk = entry - sl
                if risk > 0:
                    tp = entry + (risk * 2.0)
                    signals.append(Signal(
                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                        direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=tp,
                        created_at=df.index[i].to_pydatetime(), reasons=("PDL Sweep Long", "Failed Breakout")
                    ))
        return signals
