import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class FVGOverlap(BaseStrategy):
    def __init__(self):
        super().__init__("S44_FVG_OVERLAP")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        highs, lows, closes = df['high'].values, df['low'].values, df['close'].values
        
        for i in range(10, len(df) - 1):
            # Find LTF Bullish FVG
            if highs[i-2] < lows[i]:
                ltf_bot, ltf_top = highs[i-2], lows[i]
                
                # Check if this FVG is inside a massive HTF FVG (simulated by looking back 30 bars)
                for j in range(i-30, i-5):
                    if j > 0 and highs[j-2] < lows[j]:
                        htf_bot, htf_top = highs[j-2], lows[j]
                        # If LTF FVG is inside HTF FVG
                        if ltf_bot >= htf_bot and ltf_top <= htf_top:
                            entry = (ltf_bot + ltf_top) / 2
                            sl = htf_bot - (htf_top - htf_bot) * 0.1
                            risk = entry - sl
                            if risk > 0:
                                signals.append(Signal(
                                    strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                                    direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl,
                                    take_profit=entry + (risk*3), created_at=df.index[i].to_pydatetime(),
                                    reasons=("HTF/LTF FVG", "Overlap")
                                ))
                            break
        return signals