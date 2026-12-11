import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class VolumeClimax(BaseStrategy):
    def __init__(self):
        super().__init__("S36_VOLUME_CLIMAX")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        avg_vol = df['tick_volume'].rolling(20).mean()
        
        for i in range(20, len(df)):
            body = abs(df['close'].iloc[i] - df['open'].iloc[i])
            upper_wick = df['high'].iloc[i] - max(df['close'].iloc[i], df['open'].iloc[i])
            lower_wick = min(df['close'].iloc[i], df['open'].iloc[i]) - df['low'].iloc[i]
            
            if df['tick_volume'].iloc[i] > avg_vol.iloc[i] * 2.5:
                if lower_wick > body * 2: # Bullish pin
                    entry, sl = df['close'].iloc[i], df['low'].iloc[i]
                    risk = entry - sl
                    if risk > 0:
                        signals.append(Signal(
                            strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                            direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl,
                            take_profit=entry + (risk*2), created_at=df.index[i].to_pydatetime(),
                            reasons=("Volume Climax", "Bullish Pin")
                        ))
        return signals