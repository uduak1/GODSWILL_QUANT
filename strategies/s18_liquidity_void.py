import pandas as pd
from core.enums import SignalDirection, Timeframe
from core.types import Signal
from strategies.base import BaseStrategy

class LiquidityVoidFill(BaseStrategy):
    def __init__(self):
        super().__init__("S18_LIQUIDITY_VOID")

    def generate_signals(self, df: pd.DataFrame, symbol: str, timeframe: str) -> list[Signal]:
        signals = []
        if len(df) < 50: return signals
        
        avg_body = (df['close'] - df['open']).abs().rolling(20).mean()
        
        for i in range(20, len(df)):
            current = df.iloc[i]
            body = abs(current['close'] - current['open'])
            
            # Massive momentum candle (Void)
            if body > (avg_body.iloc[i] * 2.5):
                is_bullish = current['close'] > current['open']
                entry = current['open'] + (body * 0.5) # 50% of the void
                
                # We wait for the next few candles to retrace to this 50% level
                for j in range(i+1, min(i+5, len(df))):
                    future = df.iloc[j]
                    if is_bullish and future['low'] <= entry:
                        sl = current['open'] - (body * 0.1)
                        risk = entry - sl
                        if risk > 0:
                            tp = current['close'] + (body * 1.0) # Target the high of the void
                            signals.append(Signal(
                                strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                                direction=SignalDirection.LONG, entry_price=entry, stop_loss=sl, take_profit=tp,
                                created_at=df.index[j].to_pydatetime(), reasons=("Liquidity Void Long", "50% Fill")
                            ))
                            break
                    elif not is_bullish and future['high'] >= entry:
                        sl = current['close'] + (body * 0.1)
                        risk = sl - entry
                        if risk > 0:
                            tp = current['close'] - (body * 1.0)
                            signals.append(Signal(
                                strategy_id=self.strategy_id, symbol=symbol, timeframe=Timeframe(timeframe),
                                direction=SignalDirection.SHORT, entry_price=entry, stop_loss=sl, take_profit=tp,
                                created_at=df.index[j].to_pydatetime(), reasons=("Liquidity Void Short", "50% Fill")
                            ))
                            break
        return signals