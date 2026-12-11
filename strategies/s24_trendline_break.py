import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from market_structure.swings import SwingDetector
from strategies.base import BaseStrategy

class RetailTrendlineBreak(BaseStrategy):
    def __init__(self):
        super().__init__("S24_TRENDLINE_BREAK")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        swings = SwingDetector(2, 2).find_swings(df)
        if len(swings) < 3: return signals
        avg_range = (df['high'] - df['low']).mean()
        
        for i in range(20, len(df)):
            current = df.iloc[i]
            
            prior_highs = [s for s in swings if s.is_high and s.confirmed_at_index < i]
            prior_lows = [s for s in swings if not s.is_high and s.confirmed_at_index < i]
            
            # Bearish Trendline (3 lower highs)
            if len(prior_highs) >= 3:
                h1, h2, h3 = prior_highs[-3], prior_highs[-2], prior_highs[-1]
                # If it's a downward sloping trendline
                if h1.price > h2.price > h3.price:
                    # Calculate where the trendline is exactly at the current bar
                    slope = (h3.price - h1.price) / (h3.index - h1.index)
                    expected_high = h1.price + slope * (i - h1.index)
                    
                    # Sweep the trendline and close below
                    if current['high'] > expected_high and current['close'] < expected_high:
                        entry = current['close']
                        sl = current['high'] + (avg_range * 0.2)
                        risk = sl - entry
                        if risk > 0:
                            tp = entry - (risk * 2.0)
                            signals.append(Signal(
                                strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                                direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=tp,
                                created_at=df.index[i].to_pydatetime(), reasons=("Trendline Sweep Short", "Lower Highs")
                            ))
            
            # Bullish Trendline (3 higher lows)
            if len(prior_lows) >= 3:
                l1, l2, l3 = prior_lows[-3], prior_lows[-2], prior_lows[-1]
                if l1.price < l2.price < l3.price:
                    slope = (l3.price - l1.price) / (l3.index - l1.index)
                    expected_low = l1.price + slope * (i - l1.index)
                    
                    if current['low'] < expected_low and current['close'] > expected_low:
                        entry = current['close']
                        sl = current['low'] - (avg_range * 0.2)
                        risk = entry - sl
                        if risk > 0:
                            tp = entry + (risk * 2.0)
                            signals.append(Signal(
                                strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                                direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=tp,
                                created_at=df.index[i].to_pydatetime(), reasons=("Trendline Sweep Long", "Higher Lows")
                            ))
        return signals