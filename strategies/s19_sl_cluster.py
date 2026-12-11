import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from market_structure.swings import SwingDetector
from strategies.base import BaseStrategy

class SLClusterHunt(BaseStrategy):
    def __init__(self):
        super().__init__("S19_SL_CLUSTER")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        swings = SwingDetector(2, 2).find_swings(df)
        if len(swings) < 3: return signals
        avg_range = (df['high'] - df['low']).mean()
        
        for i in range(15, len(df)):
            current = df.iloc[i]
            
            # Find recent 3 swings of the same type
            prior_highs = [s for s in swings if s.is_high and s.confirmed_at_index < i]
            prior_lows = [s for s in swings if not s.is_high and s.confirmed_at_index < i]
            
            # Triple Top Sweep (Short)
            if len(prior_highs) >= 3:
                h1, h2, h3 = prior_highs[-3].price, prior_highs[-2].price, prior_highs[-1].price
                # If they are tightly clustered
                if abs(h1-h2) < (avg_range*0.2) and abs(h2-h3) < (avg_range*0.2):
                    if current['high'] > max(h1,h2,h3) and current['close'] < min(h1,h2,h3):
                        entry = current['close']
                        sl = current['high'] + (avg_range * 0.2)
                        risk = sl - entry
                        if risk > 0:
                            tp = entry - (risk * 2.0)
                            signals.append(Signal(
                                strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                                direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=tp,
                                created_at=df.index[i].to_pydatetime(), reasons=("SL Cluster Short", "Triple Top Swept")
                            ))
            
            # Triple Bottom Sweep (Long)
            if len(prior_lows) >= 3:
                l1, l2, l3 = prior_lows[-3].price, prior_lows[-2].price, prior_lows[-1].price
                if abs(l1-l2) < (avg_range*0.2) and abs(l2-l3) < (avg_range*0.2):
                    if current['low'] < min(l1,l2,l3) and current['close'] > max(l1,l2,l3):
                        entry = current['close']
                        sl = current['low'] - (avg_range * 0.2)
                        risk = entry - sl
                        if risk > 0:
                            tp = entry + (risk * 2.0)
                            signals.append(Signal(
                                strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                                direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=tp,
                                created_at=df.index[i].to_pydatetime(), reasons=("SL Cluster Long", "Triple Bottom Swept")
                            ))
        return signals