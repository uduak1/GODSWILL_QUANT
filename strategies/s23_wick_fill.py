import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class WickFill(BaseStrategy):
    def __init__(self):
        super().__init__("S23_WICK_FILL")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        
        for i in range(20, len(df)):
            current = df.iloc[i]
            body = abs(current['close'] - current['open'])
            upper_wick = current['high'] - max(current['close'], current['open'])
            lower_wick = min(current['close'], current['open']) - current['low']
            
            avg_body = (df['close'] - df['open']).abs().iloc[i-20:i].mean()
            
            # Massive lower wick (Bullish pin)
            if lower_wick > (body * 2.5) and lower_wick > (avg_body * 2.0):
                entry = current['low'] + (lower_wick * 0.5) # 50% of the wick
                sl = current['low'] - (lower_wick * 0.1)
                risk = entry - sl
                if risk > 0:
                    tp = current['close'] + (lower_wick * 0.5)
                    # We wait for price to retrace into the wick
                    for j in range(i+1, min(i+10, len(df))):
                        if df.iloc[j]['low'] <= entry:
                            signals.append(Signal(
                                strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                                direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=tp,
                                created_at=df.index[j].to_pydatetime(), reasons=("Wick Fill Long", "50% Rejection")
                            ))
                            break
            
            # Massive upper wick (Bearish pin)
            elif upper_wick > (body * 2.5) and upper_wick > (avg_body * 2.0):
                entry = current['high'] - (upper_wick * 0.5)
                sl = current['high'] + (upper_wick * 0.1)
                risk = sl - entry
                if risk > 0:
                    tp = current['close'] - (upper_wick * 0.5)
                    for j in range(i+1, min(i+10, len(df))):
                        if df.iloc[j]['high'] >= entry:
                            signals.append(Signal(
                                strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                                direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=tp,
                                created_at=df.index[j].to_pydatetime(), reasons=("Wick Fill Short", "50% Rejection")
                            ))
                            break
        return signals