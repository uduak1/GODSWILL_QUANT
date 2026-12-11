import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class BreakerBlock(BaseStrategy):
    def __init__(self):
        super().__init__("S32_BREAKER_BLOCK")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        highs, lows, closes, opens = df['high'].values, df['low'].values, df['close'].values, df['open'].values
        
        for i in range(5, len(df) - 1):
            # Find a massive bearish candle that engulfs the previous bullish candle
            if closes[i] < opens[i] and closes[i-1] > opens[i-1]:
                if closes[i] < lows[i-1] and (opens[i] - closes[i]) > (closes[i-1] - opens[i-1]) * 1.5:
                    # The previous bullish candle is now a Breaker Block
                    breaker_top, breaker_bottom = highs[i-1], lows[i-1]
                    # Wait for a retest
                    for j in range(i+1, min(i+10, len(df))):
                        if highs[j] >= breaker_bottom:
                            entry = breaker_bottom
                            sl = breaker_top
                            risk = sl - entry
                            if risk > 0:
                                signals.append(Signal(
                                    strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                                    direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl,
                                    take_profit=entry - (risk*2), created_at=df.index[j].to_pydatetime(),
                                    reasons=("Breaker Block", "Failed Bullish OB")
                                ))
                            break
        return signals