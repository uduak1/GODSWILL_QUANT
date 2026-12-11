import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class MitigationBlock(BaseStrategy):
    def __init__(self):
        super().__init__("S33_MITIGATION_BLOCK")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        highs, lows, closes, opens = df['high'].values, df['low'].values, df['close'].values, df['open'].values
        
        for i in range(5, len(df) - 1):
            # Bullish BOS (Close breaks a recent high)
            recent_high = highs[i-5:i].max()
            if closes[i] > recent_high:
                # Find the last bearish candle before the BOS
                for k in range(i-1, i-5, -1):
                    if closes[k] < opens[k]:
                        mit_top, mit_bot = highs[k], lows[k]
                        # Retest the 50% of this block
                        entry = mit_top - (mit_top - mit_bot) * 0.5
                        sl = mit_bot
                        risk = entry - sl
                        if risk > 0:
                            signals.append(Signal(
                                strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                                direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl,
                                take_profit=entry + (risk*2), created_at=df.index[i].to_pydatetime(),
                                reasons=("Mitigation Block", "Bullish BOS Pullback")
                            ))
                        break
        return signals