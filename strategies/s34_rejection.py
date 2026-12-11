import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class RejectionBlock(BaseStrategy):
    def __init__(self):
        super().__init__("S34_REJECTION_BLOCK")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        highs, lows, closes, opens = df['high'].values, df['low'].values, df['close'].values, df['open'].values
        avg_body = (df['close'] - df['open']).abs().mean()
        
        for i in range(5, len(df) - 1):
            body = abs(closes[i] - opens[i])
            upper_wick = highs[i] - max(closes[i], opens[i])
            
            # Massive bearish wick
            if upper_wick > body * 2 and upper_wick > avg_body * 1.5:
                entry = highs[i] - (upper_wick * 0.5) # 50% of wick
                sl = highs[i]
                risk = sl - entry
                if risk > 0:
                    signals.append(Signal(
                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                        direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl,
                        take_profit=entry - (risk*2), created_at=df.index[i].to_pydatetime(),
                        reasons=("Rejection Block", "50% Wick Fill")
                    ))
        return signals