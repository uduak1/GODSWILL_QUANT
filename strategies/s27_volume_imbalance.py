import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class VolumeImbalance(BaseStrategy):
    def __init__(self):
        super().__init__("S27_VOLUME_IMBALANCE")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        opens, highs, lows, closes = df['open'].values, df['high'].values, df['low'].values, df['close'].values
        
        for i in range(2, len(df) - 1):
            # Bullish Volume Imbalance (Gap up)
            if opens[i] > closes[i-1] and lows[i] > closes[i-1]:
                entry = closes[i-1] # Fill the gap
                sl = lows[i] - abs(opens[i] - closes[i-1])
                risk = entry - sl
                if risk > 0:
                    signals.append(Signal(
                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                        direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl,
                        take_profit=entry + (risk*2), created_at=df.index[i].to_pydatetime(),
                        reasons=("Volume Imbalance", "Gap Fill")
                    ))
        return signals