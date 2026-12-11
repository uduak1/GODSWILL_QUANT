import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class PWH_PWL_Sweep(BaseStrategy):
    def __init__(self):
        super().__init__("S21_PWH_PWL_SWEEP")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 200: return signals
        
        weekly = df.resample('W').agg({'high': 'max', 'low': 'min'}).shift(1)
        
        for i in range(1, len(df)):
            current = df.iloc[i]
            prev_week = weekly.loc[weekly.index < pd.Timestamp(current.name.date())]
            if prev_week.empty: continue
            
            pwh = prev_week['high'].iloc[-1]
            pwl = prev_week['low'].iloc[-1]
            avg_range = (df['high'] - df['low']).iloc[i-10:i].mean()
            
            if current['high'] > pwh and current['close'] < pwh:
                entry = current['close']
                sl = current['high'] + (avg_range * 0.2)
                risk = sl - entry
                if risk > 0:
                    tp = entry - (risk * 2.5)
                    signals.append(Signal(
                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                        direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=tp,
                        created_at=df.index[i].to_pydatetime(), reasons=("PWH Sweep Short", "Weekly Liquidity")
                    ))
            
            elif current['low'] < pwl and current['close'] > pwl:
                entry = current['close']
                sl = current['low'] - (avg_range * 0.2)
                risk = entry - sl
                if risk > 0:
                    tp = entry + (risk * 2.5)
                    signals.append(Signal(
                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                        direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=tp,
                        created_at=df.index[i].to_pydatetime(), reasons=("PWL Sweep Long", "Weekly Liquidity")
                    ))
        return signals
