import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class MasterCandle(BaseStrategy):
    def __init__(self):
        super().__init__("S43_MASTER_CANDLE")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        
        for i in range(0, len(df) - 6):
            master_high, master_low = df['high'].iloc[i], df['low'].iloc[i]
            # Check if next 5 candles are inside
            inside = all(df['high'].iloc[i+1:i+6] < master_high) and all(df['low'].iloc[i+1:i+6] > master_low)
            
            if inside:
                # Breakout on 6th candle
                if df['close'].iloc[i+5] > master_high:
                    entry, sl = df['close'].iloc[i+5], master_low
                    risk = entry - sl
                    if risk > 0:
                        signals.append(Signal(
                            strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                            direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl,
                            take_profit=entry + (risk*2), created_at=df.index[i+5].to_pydatetime(),
                            reasons=("Master Candle", "Bullish Breakout")
                        ))
        return signals