import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class RSIDivergence(BaseStrategy):
    def __init__(self):
        super().__init__("S37_RSI_DIVERGENCE")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 30: return signals
        
        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
        rs = gain / loss
        df['rsi'] = 100 - (100 / (1 + rs))
        
        for i in range(20, len(df)):
            # Bearish Divergence (Price HH, RSI LH)
            if df['high'].iloc[i] > df['high'].iloc[i-10:i].max():
                if df['rsi'].iloc[i] < df['rsi'].iloc[i-10:i].max():
                    entry = df['close'].iloc[i]
                    sl = df['high'].iloc[i]
                    risk = sl - entry
                    if risk > 0:
                        signals.append(Signal(
                            strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                            direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl,
                            take_profit=entry - (risk*2), created_at=df.index[i].to_pydatetime(),
                            reasons=("RSI Divergence", "Bearish LH")
                        ))
        return signals