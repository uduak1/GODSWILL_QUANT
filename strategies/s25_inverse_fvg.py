import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class InverseFVG(BaseStrategy):
    def __init__(self):
        super().__init__("S25_INVERSE_FVG")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 20: return signals
        highs, lows, closes = df['high'].values, df['low'].values, df['close'].values
        
        for i in range(2, len(df) - 1):
            # Bullish FVG formed at i-2 and i
            if highs[i-2] < lows[i]:
                fvg_bottom, fvg_top = highs[i-2], lows[i]
                # Look for a future close below the FVG bottom
                for j in range(i+1, min(i+15, len(df))):
                    if closes[j] < fvg_bottom:
                        # FVG is now inverse. Retest it.
                        for k in range(j+1, min(j+10, len(df))):
                            if highs[k] >= fvg_bottom:
                                entry = fvg_bottom
                                sl = fvg_top + (fvg_top - fvg_bottom) * 0.5
                                risk = sl - entry
                                if risk > 0:
                                    signals.append(Signal(
                                        strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                                        direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl,
                                        take_profit=entry - (risk*2), created_at=df.index[k].to_pydatetime(),
                                        reasons=("Inverse FVG", "Failed Bullish FVG")
                                    ))
                                break
                        break
        return signals