"""Out-of-sample validation for the frozen strategy portfolio."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from core.enums import Timeframe
from market_data.mt5_gateway import MT5Gateway
from risk_management.engine import RiskManager
from backtesting.engine import Backtester

# --- BASE STRATEGIES (S01-S14) ---
from strategies.s02_bos_fvg import BOSFVGStrategy
from strategies.s03_choch_reversal import CHOCHReversal
from strategies.s04_failed_breakout import FailedBreakoutReversal
from strategies.s05_supply_demand import SupplyDemand
from strategies.s06_breakout_retest import BreakoutRetest
from strategies.s07_trend_continuation import TrendContinuation
from strategies.s09_range_reversal import RangeReversal
from strategies.s10_multi_structure import MultiStructureConfluence
from strategies.s11_ob_mitigation import OBMitigation
from strategies.s12_dxy_ob_confluence import DXYOrderBlockConfluence
from strategies.s13_momentum_displacement import MomentumDisplacement
from strategies.s14_range_extreme_fade import RangeExtremeFade

# --- SCAN MONSTERS & NEW WINNERS ---
from strategies.s26_nested_fvg import NestedFVG
from strategies.s33_mitigation import MitigationBlock
from strategies.s34_rejection import RejectionBlock
from strategies.s42_outside_bar import OutsideBar
from strategies.s55_flow_shift import S55FlowShift
from strategies.s57_poc import S57Poc
from strategies.s60_hvn import S60Hvn
from strategies.s61_lvn import S61Lvn
from strategies.s85_wedge import S85Wedge
from strategies.s75_golden import S75Golden
from strategies.s76_star import S76Star
from strategies.s77_soldiers import S77Soldiers
from strategies.s81_cypher import S81Cypher
from strategies.s88_123 import S88123
from strategies.s93_donchian20 import S93Donchian20

logger = logging.getLogger("godswill.research.validation")


@dataclass
class ValidationResult:
    symbol: str
    timeframe: str
    strategy_id: str
    oos_trades: int
    oos_pf: float
    oos_dd: float
    oos_winrate: float
    oos_net_profit: float
    trades_per_day: float
    passed: bool
    reason: str


# ---------------------------------------------------------------------- #
# FINAL FROZEN PORTFOLIO (18 New Winners + Your Original List)
# ---------------------------------------------------------------------- #
FROZEN_PORTFOLIO = [('#21stCenturyFox', 'H1', 'S02'), ('#3M', 'H1', 'S04'), ('#ABNAmro', 'H1', 'S04'), ('#AIG', 'H1', 'S02'), ('#AIG', 'H1', 'S04'), ('#AIG', 'H1', 'S07'), ('#AIG', 'H1', 'S10'), ('#AMD', 'H1', 'S03'), ('#AMD', 'H1', 'S04'), ('#AMD', 'H1', 'S61'), ('#ASML-US', 'H1', 'S04'), ('#AT&T', 'H1', 'S04'), ('#Abbott', 'H1', 'S04'), ('#Adobe', 'H1', 'S04'), ('#Adobe', 'H1', 'S52'), ('#Adobe', 'H1', 'S71'), ('#Adobe', 'H1', 'S81'), ('#Aegon', 'H1', 'S04'), ('#Air', 'H1', 'S04'), ('#Airbus', 'H1', 'S04'), ('#AlaskaAir', 'H1', 'S04'), ('#AlaskaAir', 'H1', 'S33'), ('#Albemarle', 'H1', 'S04'), ('#Albemarle', 'H1', 'S25'), ('#Albemarle', 'H1', 'S32'), ('#Alcoa', 'H1', 'S04'), ('#Alibaba', 'H1', 'S04'), ('#Alibaba', 'H1', 'S94'), ('#Allianz', 'H1', 'S02'), ('#Allianz', 'H1', 'S04'), ('#Alphabet', 'H1', 'S04'), ('#Alphabet', 'H1', 'S34'), ('#Alphabet', 'H1', 'S38'), ('#Alphabet', 'H1', 'S56'), ('#Alphabet', 'H1', 'S89'), ('#Alphabet', 'H1', 'S98'), ('#Alphabet-A', 'H1', 'S03'), ('#Alphabet-A', 'H1', 'S04'), ('#Alphabet-A', 'H1', 'S34'), ('#Alphabet-A', 'H1', 'S89'), ('#Alphabet-A', 'H1', 'S98'), ('#Altria', 'H1', 'S04'), ('#Amazon', 'H1', 'S02'), ('#Amazon', 'H1', 'S04'), ('#Amazon', 'H1', 'S32'), ('#Amazon', 'H1', 'S38'), ('#AmericanWaterW', 'H1', 'S04'), ('#AmericanWaterW', 'H1', 'S18'), ('#Amex', 'H1', 'S04'), ('#Amex', 'H1', 'S68'), ('#AngloAmerican', 'H1', 'S04'), ('#Apple', 'H1', 'S04'), ('#ArcelorMittal-', 'H1', 'S04'), ('#ArcelorMittal-', 'H1', 'S13'), ('#BATobacco', 'H1', 'S04'), ('#BBVA', 'H1', 'S04'), ('#BBVA', 'H1', 'S24'), ('#BBVA', 'H1', 'S32'), ('#BCHUSD', 'D1', 'S33'), ('#BCHUSD', 'H1', 'S04'), ('#BCHUSD', 'H4', 'S05'), ('#BCHUSD', 'W1', 'S33'), ('#BNBUSD', 'H1', 'S04'), ('#BNPParibas', 'H1', 'S02'), ('#BNPParibas', 'H1', 'S04'), ('#BP', 'H1', 'S02'), ('#BP', 'H1', 'S04'), ('#BP', 'H1', 'S63'), ('#BTCUSD', 'D1', 'S02'), ('#BTCUSD', 'H1', 'S04'), ('#BTCUSD', 'H1', 'S34'), ('#BTCUSD', 'H4', 'S02'), ('#BTCUSD', 'H4', 'S05'), ('#BTCUSD', 'H4', 'S33'), ('#BTCUSD', 'H4', 'S34'), ('#BTCUSD', 'M30', 'S06'), ('#BTCUSD', 'M30', 'S34'), ('#BTGroup', 'H1', 'S04'), ('#BTGroup', 'H1', 'S55'), ('#Baidu', 'H1', 'S04'), ('#Baidu', 'H1', 'S38'), ('#Baidu', 'H1', 'S63'), ('#BancoSabadell', 'H1', 'S04'), ('#BancoSantander', 'H1', 'S04'), ('#BankofAmerica', 'H1', 'S04'), ('#BankofAmerica', 'H1', 'S94'), ('#Barclays', 'H1', 'S04'), ('#Barclays', 'H1', 'S33'), ('#Bayer', 'H1', 'S04'), ('#Bayerische', 'H1', 'S04'), ('#BerkshireHatha', 'H1', 'S04'), ('#BerkshireHatha', 'H1', 'S11'), ('#BerkshireHatha', 'H1', 'S18'), ('#BerkshireHatha', 'H1', 'S42'), ('#BerkshireHatha', 'H1', 'S49'), ('#BerkshireHatha', 'H1', 'S52'), ('#BerkshireHatha', 'H1', 'S66'), ('#BerkshireHatha', 'H1', 'S88'), ('#Bilibili', 'H1', 'S04'), ('#Bilibili', 'H1', 'S13'), ('#Bilibili', 'H1', 'S52'), ('#Bilibili', 'H1', 'S56'), ('#Boeing', 'H1', 'S04'), ('#BookingHolding', 'H1', 'S04'), ('#BookingHolding', 'H1', 'S46'), ('#Bristol-MyersS', 'H1', 'S04'), ('#Bristol-MyersS', 'H1', 'S26'), ('#Bristol-MyersS', 'H1', 'S34'), ('#Broadcom', 'H1', 'S04'), ('#Broadcom', 'H1', 'S80'), ('#Broadcom', 'H1', 'S85'), ('#CaixaBank', 'H1', 'S04'), ('#Carnival-US', 'H1', 'S04'), ('#Caterpillar', 'H1', 'S04'), ('#Caterpillar', 'H1', 'S05'), ('#Chevron', 'H1', 'S04'), ('#Chevron', 'H1', 'S45'), ('#Chevron', 'H1', 'S46'), ('#Chevron', 'H1', 'S66'), ('#Cisco', 'H1', 'S04'), ('#Citigroup', 'H1', 'S04'), ('#Citigroup', 'H1', 'S34'), ('#Citigroup', 'H1', 'S68'), ('#Citigroup', 'H1', 'S89'), ('#Coca-Cola', 'H1', 'S04'), ('#Coca-Cola', 'H1', 'S06'), ('#Coca-Cola', 'H1', 'S33'), ('#Coca-Cola', 'H1', 'S42'), ('#CocaColaHBC', 'H1', 'S04'), ('#Coinbase', 'H1', 'S04'), ('#Coinbase', 'H1', 'S34'), ('#DOGEUSD', 'D1', 'S57'), ('#DOGEUSD', 'D1', 'S60'), ('#DOTUSD', 'D1', 'S13'), ('#Danone', 'H1', 'S60'), ('#DevonEnergy', 'H1', 'S02'), ('#Disney', 'H1', 'S49'), ('#Disney', 'H1', 'S54'), ('#Disney', 'H1', 'S60'), ('#ETHUSD', 'H1', 'S34'), ('#ETHUSD', 'M30', 'S05'), ('#EliLilly', 'H1', 'S49'), ('#EliLilly', 'H1', 'S52'), ('#EliLilly', 'H1', 'S61'), ('#EliLilly', 'H1', 'S91'), ('#ExxonMobil', 'H1', 'S02'), ('#ExxonMobil', 'H1', 'S11'), ('#ExxonMobil', 'H1', 'S45'), ('#ExxonMobil', 'H1', 'S76'), ('#Ferrari', 'H1', 'S18'), ('#FirstSolar', 'H1', 'S89'), ('#Ford', 'H1', 'S24'), ('#Ford', 'H1', 'S26'), ('#GSK', 'H1', 'S63'), ('#GeneralElectri', 'H1', 'S52'), ('#GeneralMotors', 'H1', 'S26'), ('#GoldmanSachs', 'H1', 'S02'), ('#Hasbro', 'H1', 'S05'), ('#Hasbro', 'H1', 'S33'), ('#Hasbro', 'H1', 'S60'), ('#Hasbro', 'H1', 'S63'), ('#Hasbro', 'H1', 'S98'), ('#HewlettPackard', 'H1', 'S46'), ('#HewlettPackard', 'H1', 'S54'), ('#HewlettPackard', 'H1', 'S63'), ('#HewlettPackard', 'H1', 'S94'), ('#Hilton', 'H1', 'S55'), ('#Humana', 'H1', 'S24'), ('#Iberdrola', 'H1', 'S42'), ('#Iberdrola', 'H1', 'S71'), ('#Iberdrola', 'H1', 'S81'), ('#IntBusinessMac', 'H1', 'S42'), ('#JPMorgan', 'H1', 'S05'), ('#LTCUSD', 'D1', 'S76'), ('#LTCUSD', 'H1', 'S05'), ('#LTCUSD', 'H1', 'S60'), ('#LTCUSD', 'H4', 'S02'), ('#LTCUSD', 'H4', 'S34'), ('#LTCUSD', 'W1', 'S57'), ('#LTCUSD', 'W1', 'S60'), ('#LTCUSD', 'W1', 'S75'), ('#LTCUSD', 'W1', 'S77'), ('#LTCUSD', 'W1', 'S93'), ('#LVMH', 'H1', 'S57'), ('#Mastercard', 'H1', 'S02'), ('#Mastercard', 'H1', 'S07'), ('#Mastercard', 'H1', 'S11'), ('#Mastercard', 'H1', 'S33'), ('#Mastercard', 'H1', 'S60'), ('#Mattel', 'H1', 'S05'), ('#Mattel', 'H1', 'S33'), ('#McCormick', 'H1', 'S80'), ('#McDonalds', 'H1', 'S04'), ('#McDonalds', 'H1', 'S06'), ('#McDonalds', 'H1', 'S07'), ('#McDonalds', 'H1', 'S54'), ('#McDonalds', 'H1', 'S71'), ('#McDonalds', 'H1', 'S81'), ('#Mercedes', 'H1', 'S33'), ('#Mercedes', 'H1', 'S63'), ('#Meta', 'H1', 'S05'), ('#MicronTechnolo', 'H1', 'S63'), ('#Microsoft', 'H1', 'S05'), ('#Microsoft', 'H1', 'S27'), ('#Moderna', 'H1', 'S13'), ('#Moderna', 'H1', 'S55'), ('#Moderna', 'H1', 'S85'), ('#Moderna', 'H1', 'S88'), ('#MonsterBeverag', 'H1', 'S13'), ('#MonsterBeverag', 'H1', 'S55'), ('#MonsterBeverag', 'H1', 'S56'), ('#MonsterBeverag', 'H1', 'S63'), ('#Nasdaq', 'H1', 'S46'), ('#NatwestGroup', 'H1', 'S05'), ('#Netflix', 'H1', 'S32'), ('#Netflix', 'H1', 'S63'), ('#Netflix', 'H1', 'S94'), ('#Netflix', 'H1', 'S95'), ('#NokiaCorpAdr', 'H1', 'S24'), ('#NokiaCorpAdr', 'H1', 'S85'), ('#Procter&Gamble', 'H1', 'S55'), ('#RWE', 'H1', 'S02'), ('#RWE', 'H1', 'S04'), ('#RealtyIncome', 'H1', 'S55'), ('#RioTinto-UK', 'H1', 'S02'), ('#RioTinto-UK', 'H1', 'S04'), ('#Rivian', 'H1', 'S46'), ('#RollsRoyce', 'H1', 'S89'), ('#S&P', 'H1', 'S05'), ('#S&P', 'H1', 'S42'), ('#S&P', 'H1', 'S52'), ('#SOLUSD', 'D1', 'S13'), ('#Salesforce', 'H1', 'S34'), ('#Salesforce', 'H1', 'S38'), ('#Salesforce', 'H1', 'S63'), ('#Salesforce', 'H1', 'S68'), ('#Salesforce', 'H1', 'S76'), ('#Salesforce', 'H1', 'S85'), ('#SiriusXM', 'H1', 'S02'), ('#Snap', 'H1', 'S81'), ('#Starbucks', 'H1', 'S05'), ('#Starbucks', 'H1', 'S17'), ('#Starbucks', 'H1', 'S55'), ('#Starbucks', 'H1', 'S66'), ('#TALEducation', 'H1', 'S24'), ('#Telefonica', 'H1', 'S02'), ('#Teva', 'H1', 'S11'), ('#Teva', 'H1', 'S33'), ('#Tyson', 'H1', 'S26'), ('#Tyson', 'H1', 'S60'), ('#Tyson', 'H1', 'S63'), ('#UBER', 'H1', 'S05'), ('#UBER', 'H1', 'S33'), ('#Visa', 'H1', 'S55'), ('#Volkswagen', 'H1', 'S07'), ('#Volkswagen', 'H1', 'S94'), ('#WarnerBrosDi', 'H1', 'S07'), ('#WasteManagemen', 'H1', 'S02'), ('#WasteManagemen', 'H1', 'S26'), ('#WasteManagemen', 'H1', 'S33'), ('#WasteManagemen', 'H1', 'S61'), ('#WasteManagemen', 'H1', 'S85'), ('#XMRUSD', 'H4', 'S33'), ('#XRPUSD', 'D1', 'S02'), ('#XRPUSD', 'D1', 'S34'), ('#XRPUSD', 'H1', 'S24'), ('#XRPUSD', 'H1', 'S94'), ('#XRPUSD', 'H4', 'S33'), ('#adidas', 'H1', 'S26'), ('#eBay', 'H1', 'S02'), ('#eBay', 'H1', 'S05'), ('AUDCAD', 'H1', 'S04'), ('AUDCHF', 'H12', 'S33'), ('AUDCHF', 'H12', 'S63'), ('AUDCHF', 'H8', 'S33'), ('AUDJPY', 'H4', 'S10'), ('AUDNZD', 'H1', 'S04'), ('AUDNZD', 'H1', 'S61'), ('AUDUSD', 'D1', 'S33'), ('AUDUSD', 'H1', 'S06'), ('AUDUSD', 'H1', 'S94'), ('AUDUSD', 'H12', 'S07'), ('AUDUSD', 'H4', 'S07'), ('AUS200', 'H1', 'S94'), ('CADCHF', 'D1', 'S93'), ('CADCHF', 'H12', 'S33'), ('CADJPY', 'H4', 'S05'), ('CHFJPY', 'H12', 'S93'), ('CHFJPY', 'H4', 'S88'), ('CHFJPY', 'H8', 'S13'), ('CHFJPY', 'H8', 'S75'), ('CHFJPY', 'H8', 'S93'), ('CHFPLN', 'D1', 'S100'), ('CHFPLN', 'D1', 'S24'), ('CHFPLN', 'D1', 'S39'), ('CHFPLN', 'D1', 'S54'), ('CHFPLN', 'D1', 'S87'), ('CHFPLN', 'D1', 'S93'), ('CHFPLN', 'D1', 'S99'), ('CHFPLN', 'H1', 'S57'), ('CHFPLN', 'H1', 'S71'), ('CHFPLN', 'H12', 'S02'), ('CHFPLN', 'H12', 'S24'), ('CHFPLN', 'H12', 'S85'), ('CHFPLN', 'H4', 'S76'), ('CHFPLN', 'H6', 'S24'), ('CHFPLN', 'H6', 'S57'), ('CHFSGD', 'D1', 'S13'), ('CHFSGD', 'D1', 'S88'), ('CHFSGD', 'D1', 'S95'), ('CHFSGD', 'H1', 'S05'), ('CHFSGD', 'H1', 'S38'), ('CHFSGD', 'H12', 'S85'), ('CHFSGD', 'H2', 'S49'), ('CHFSGD', 'H8', 'S02'), ('CHFSGD', 'H8', 'S07'), ('CHFSGD', 'H8', 'S54'), ('CHFSGD', 'H8', 'S88'), ('Cocoa', 'H1', 'S42'), ('Cocoa', 'H4', 'S55'), ('Cocoa', 'W1', 'S88'), ('Coffee', 'H1', 'S81'), ('Coffee', 'H4', 'S04'), ('Coffee', 'H4', 'S10'), ('Coffee', 'H4', 'S11'), ('Coffee', 'H4', 'S42'), ('Coffee', 'H4', 'S60'), ('Coffee', 'H4', 'S76'), ('Coffee', 'H4', 'S81'), ('EURAUD', 'H1', 'S06'), ('EURAUD', 'H1', 'S56'), ('EURAUD', 'H1', 'S57'), ('EURAUD', 'H1', 'S71'), ('EURAUD', 'H1', 'S80'), ('EURAUD', 'H1', 'S81'), ('EURAUD', 'H1', 'S85'), ('EURCAD', 'H4', 'S34'), ('EURCHF', 'H4', 'S05'), ('EURCHF', 'M30', 'S63'), ('EURGBP', 'H12', 'S39'), ('EURGBP', 'H4', 'S02'), ('EURGBP', 'H4', 'S24'), ('EURHUF', 'D1', 'S75'), ('EURJPY', 'H12', 'S88'), ('EURNZD', 'H1', 'S81'), ('EURPLN', 'D1', 'S20'), ('EURPLN', 'D1', 'S57'), ('EURPLN', 'H12', 'S57'), ('EURUSD', 'H1', 'S94'), ('EURUSD', 'H2', 'S81'), ('EURUSD', 'H4', 'S05'), ('EURUSD', 'H6', 'S94'), ('EURUSD', 'H8', 'S07'), ('EURUSD', 'H8', 'S100'), ('EURUSD', 'M30', 'S94'), ('EURZAR', 'D1', 'S81'), ('FRA40', 'H1', 'S60'), ('FRA40', 'H1', 'S85'), ('FRA40', 'H1', 'S94'), ('FRA40', 'H1', 'S98'), ('FRA40.F', 'H4', 'S05'), ('GBPAUD', 'H1', 'S11'), ('GBPAUD', 'H1', 'S56'), ('GBPAUD', 'H1', 'S81'), ('GBPAUD', 'H1', 'S88'), ('GBPCAD', 'H1', 'S05'), ('GBPCAD', 'H4', 'S10'), ('GBPCHF', 'D1', 'S33'), ('GBPJPY', 'H12', 'S39'), ('GBPJPY', 'H4', 'S02'), ('GBPJPY', 'H4', 'S10'), ('GBPNZD', 'H4', 'S05'), ('GBPPLN', 'H8', 'S85'), ('GBPUSD', 'H6', 'S02'), ('GBPUSD', 'M15', 'S94'), ('GBPZAR', 'H12', 'S64'), ('GER40', 'H1', 'S24'), ('GER40', 'H1', 'S98'), ('GER40', 'M15', 'S06'), ('HK50', 'H1', 'S04'), ('HK50', 'H1', 'S32'), ('IWB', 'D1', 'S33'), ('IWB', 'H1', 'S02'), ('IWB', 'H1', 'S05'), ('IWB', 'H1', 'S10'), ('IWB', 'H4', 'S02'), ('IWB', 'H4', 'S05'), ('IWB', 'H4', 'S10'), ('IWB', 'H4', 'S33'), ('IWB', 'H4', 'S34'), ('IWB', 'M15', 'S02'), ('IWB', 'M30', 'S02'), ('IWB', 'M30', 'S05'), ('IWB', 'M30', 'S10'), ('IWB', 'M5', 'S10'), ('JPN225', 'M30', 'S02'), ('JPN225', 'M30', 'S06'), ('NZDCAD', 'D1', 'S32'), ('NZDCAD', 'D1', 'S39'), ('NZDCAD', 'D1', 'S64'), ('NZDCAD', 'D1', 'S76'), ('NZDCAD', 'D1', 'S99'), ('NZDCAD', 'H12', 'S20'), ('NZDCAD', 'H6', 'S06'), ('NZDCHF', 'H12', 'S33'), ('NZDCHF', 'H3', 'S02'), ('NZDCHF', 'H8', 'S33'), ('NZDUSD', 'H4', 'S04'), ('Palladium', 'M30', 'S06'), ('QQQ', 'D1', 'S33'), ('QQQ', 'H1', 'S02'), ('QQQ', 'H1', 'S05'), ('QQQ', 'H1', 'S10'), ('QQQ', 'H4', 'S02'), ('QQQ', 'H4', 'S05'), ('QQQ', 'H4', 'S10'), ('QQQ', 'M15', 'S05'), ('QQQ', 'M15', 'S33'), ('QQQ', 'M15', 'S34'), ('QQQ', 'M30', 'S02'), ('QQQ', 'M30', 'S05'), ('QQQ', 'M30', 'S10'), ('QQQ', 'M30', 'S34'), ('QQQ', 'M5', 'S02'), ('QQQ', 'M5', 'S34'), ('SPA35', 'H1', 'S05'), ('SPY', 'D1', 'S02'), ('SPY', 'D1', 'S33'), ('SPY', 'H1', 'S02'), ('SPY', 'H1', 'S05'), ('SPY', 'H1', 'S10'), ('SPY', 'H1', 'S33'), ('SPY', 'H1', 'S34'), ('SPY', 'H4', 'S02'), ('SPY', 'H4', 'S05'), ('SPY', 'H4', 'S10'), ('SPY', 'H4', 'S33'), ('SPY', 'M15', 'S02'), ('SPY', 'M15', 'S34'), ('SPY', 'M30', 'S02'), ('SPY', 'M30', 'S05'), ('SPY', 'M30', 'S10'), ('SPY', 'M5', 'S05'), ('SPY', 'M5', 'S10'), ('SUI20', 'H1', 'S64'), ('SUI20', 'H1', 'S94'), ('SUI20.F', 'H1', 'S94'), ('Sugar', 'H1', 'S42'), ('Sugar', 'H1', 'S57'), ('Sugar', 'H1', 'S61'), ('Sugar', 'M30', 'S57'), ('Sugar', 'M30', 'S60'), ('Sugar', 'M5', 'S76'), ('Sugar', 'W1', 'S13'), ('Sugar', 'W1', 'S57'), ('Sugar', 'W1', 'S76'), ('Sugar', 'W1', 'S77'), ('Sugar', 'W1', 'S93'), ('UK100', 'H1', 'S18'), ('UK100', 'H1', 'S94'), ('UKOIL', 'D1', 'S57'), ('UKOIL', 'D1', 'S61'), ('UKOIL', 'D1', 'S85'), ('UKOIL', 'H1', 'S10'), ('UKOIL', 'H1', 'S49'), ('UKOIL', 'H4', 'S11'), ('UKOIL', 'H4', 'S61'), ('UKOIL', 'M30', 'S02'), ('UKOIL', 'W1', 'S93'), ('UKOIL.S', 'D1', 'S60'), ('UKOIL.S', 'H1', 'S49'), ('US30.F', 'M15', 'S02'), ('US500.F', 'H1', 'S02'), ('USA100', 'H1', 'S04'), ('USA100', 'H1', 'S07'), ('USA2000', 'H1', 'S05'), ('USA2000', 'H1', 'S34'), ('USA2000', 'H1', 'S38'), ('USA2000', 'H1', 'S98'), ('USA30', 'H1', 'S85'), ('USA30', 'H1', 'S98'), ('USA500', 'H1', 'S02'), ('USDCAD', 'D1', 'S88'), ('USDCHF', 'D1', 'S10'), ('USDCHF', 'H1', 'S88'), ('USDCHF', 'M5', 'S88'), ('USDCNH', 'D1', 'S24'), ('USDCNH', 'D1', 'S54'), ('USDCNH', 'D1', 'S95'), ('USDCNH', 'H12', 'S100'), ('USDCNH', 'H12', 'S54'), ('USDCNH', 'H12', 'S95'), ('USDCNH', 'H12', 'S99'), ('USDCZK', 'H8', 'S11'), ('USDDKK', 'D1', 'S33'), ('USDDKK', 'D1', 'S75'), ('USDDKK', 'H6', 'S42'), ('USDDKK', 'H6', 'S77'), ('USDDKK', 'H8', 'S40'), ('USDHUF', 'H4', 'S33'), ('USDJPY', 'D1', 'S33'), ('USDJPY', 'H12', 'S13'), ('USDJPY', 'H12', 'S39'), ('USDJPY', 'H12', 'S40'), ('USDJPY', 'H12', 'S88'), ('USDJPY', 'H12', 'S99'), ('USDJPY', 'H4', 'S02'), ('USDJPY', 'H4', 'S34'), ('USDMXN', 'D1', 'S100'), ('USDMXN', 'D1', 'S39'), ('USDMXN', 'D1', 'S75'), ('USDMXN', 'D1', 'S88'), ('USDMXN', 'D1', 'S93'), ('USDMXN', 'D1', 'S99'), ('USDMXN', 'H4', 'S02'), ('USDMXN', 'H4', 'S10'), ('USDNOK', 'D1', 'S88'), ('USDNOK', 'H8', 'S02'), ('USDPLN', 'D1', 'S13'), ('USDPLN', 'D1', 'S75'), ('USDPLN', 'D1', 'S81'), ('USDPLN', 'D1', 'S87'), ('USDPLN', 'D1', 'S93'), ('USDPLN', 'H1', 'S26'), ('USDPLN', 'H12', 'S60'), ('USDPLN', 'H8', 'S13'), ('USDSGD', 'D1', 'S13'), ('USDTRY', 'D1', 'S13'), ('USDTRY', 'D1', 'S24'), ('USDTRY', 'D1', 'S54'), ('USDTRY', 'D1', 'S61'), ('USDTRY', 'D1', 'S75'), ('USDTRY', 'D1', 'S85'), ('USDTRY', 'D1', 'S88'), ('USDTRY', 'H12', 'S88'), ('USDTRY', 'H8', 'S11'), ('USDTRY', 'H8', 'S42'), ('USDTRY', 'H8', 'S75'), ('USDTRY', 'H8', 'S88'), ('USDZAR', 'H4', 'S05'), ('USDZAR', 'H4', 'S10'), ('USOIL', 'D1', 'S33'), ('USOIL', 'D1', 'S57'), ('USOIL', 'D1', 'S76'), ('USOIL', 'D1', 'S85'), ('USOIL', 'D1', 'S88'), ('USOIL', 'H1', 'S26'), ('USOIL', 'H1', 'S89'), ('USOIL', 'H4', 'S11'), ('USOIL', 'H4', 'S12'), ('USOIL', 'M30', 'S34'), ('USOIL', 'M30', 'S61'), ('USOIL', 'W1', 'S33'), ('USOIL.S', 'H1', 'S49'), ('VXUS', 'H1', 'S02'), ('VXUS', 'H1', 'S05'), ('VXUS', 'H1', 'S10'), ('VXUS', 'H4', 'S02'), ('VXUS', 'H4', 'S05'), ('VXUS', 'H4', 'S10'), ('VXUS', 'M15', 'S02'), ('VXUS', 'M15', 'S05'), ('VXUS', 'M15', 'S10'), ('VXUS', 'M30', 'S05'), ('VXUS', 'M30', 'S10'), ('VXUS', 'M30', 'S34'), ('XAGEUR', 'H1', 'S42'), ('XAGUSD', 'H4', 'S10'), ('XAGUSD', 'M30', 'S02'), ('XAGUSD', 'M30', 'S34'), ('XAUEUR', 'H1', 'S56'), ('XAUEUR', 'H1', 'S87'), ('XAUEUR', 'H4', 'S10'), ('XAUEUR', 'M5', 'S10'), ('XAUUSD', 'D1', 'S06'), ('XAUUSD', 'D1', 'S93'), ('XAUUSD', 'H1', 'S10'), ('XAUUSD', 'H1', 'S33'), ('XAUUSD', 'H1', 'S89'), ('XAUUSD', 'H12', 'S07'), ('XAUUSD', 'H12', 'S49'), ('XAUUSD', 'H12', 'S54'), ('XAUUSD', 'H12', 'S75'), ('XAUUSD', 'H12', 'S77'), ('XAUUSD', 'H12', 'S93'), ('XAUUSD', 'H2', 'S94'), ('XAUUSD', 'H3', 'S38'), ('XAUUSD', 'H3', 'S85'), ('XAUUSD', 'H4', 'S02'), ('XAUUSD', 'H4', 'S12'), ('XAUUSD', 'H4', 'S33'), ('XAUUSD', 'H4', 'S42'), ('XAUUSD', 'H4', 'S60'), ('XAUUSD', 'H4', 'S75'), ('XAUUSD', 'H4', 'S85'), ('XAUUSD', 'H6', 'S54'), ('XAUUSD', 'H6', 'S66'), ('XAUUSD', 'H6', 'S76'), ('XAUUSD', 'H6', 'S77'), ('XAUUSD', 'H8', 'S100'), ('XAUUSD', 'H8', 'S11'), ('XAUUSD', 'H8', 'S54'), ('XAUUSD', 'H8', 'S60'), ('XAUUSD', 'H8', 'S66'), ('XAUUSD', 'H8', 'S76'), ('XAUUSD', 'M10', 'S13'), ('XAUUSD', 'M10', 'S24'), ('XAUUSD', 'M10', 'S72'), ('XAUUSD', 'M12', 'S13'), ('XAUUSD', 'M12', 'S68'), ('XAUUSD', 'M12', 'S94'), ('XAUUSD', 'M15', 'S05'), ('XAUUSD', 'M15', 'S13'), ('XAUUSD', 'M15', 'S53'), ('XAUUSD', 'M15', 'S87'), ('XAUUSD', 'M15', 'S98'), ('XAUUSD', 'M2', 'S87'), ('XAUUSD', 'M20', 'S07'), ('XAUUSD', 'M20', 'S68'), ('XAUUSD', 'M20', 'S72'), ('XAUUSD', 'M20', 'S94'), ('XAUUSD', 'M3', 'S06'), ('XAUUSD', 'M3', 'S13'), ('XAUUSD', 'M3', 'S53'), ('XAUUSD', 'M3', 'S66'), ('XAUUSD', 'M3', 'S77'), ('XAUUSD', 'M3', 'S95'), ('XAUUSD', 'M30', 'S06'), ('XAUUSD', 'M30', 'S53'), ('XAUUSD', 'M30', 'S94'), ('XAUUSD', 'M30', 'S95'), ('XAUUSD', 'M4', 'S06'), ('XAUUSD', 'M4', 'S53'), ('XAUUSD', 'M5', 'S02'), ('XAUUSD', 'M5', 'S13'), ('XAUUSD', 'M5', 'S24'), ('XAUUSD', 'M5', 'S53'), ('XAUUSD', 'M5', 'S54'), ('XAUUSD', 'M5', 'S85'), ('XAUUSD', 'M5', 'S87'), ('XAUUSD', 'M5', 'S88'), ('XAUUSD', 'M5', 'S93'), ('XAUUSD', 'M6', 'S06'), ('XAUUSD', 'M6', 'S53'), ('XAUUSD247', 'H1', 'S71'), ('XAUUSD247', 'H1', 'S79'), ('XLB', 'H1', 'S02'), ('XLB', 'H1', 'S05'), ('XLB', 'H1', 'S10'), ('XLB', 'H4', 'S02'), ('XLB', 'H4', 'S05'), ('XLB', 'H4', 'S10'), ('XLB', 'H4', 'S34'), ('XLB', 'M15', 'S05'), ('XLB', 'M15', 'S10'), ('XLB', 'M30', 'S10'), ('XLE', 'H1', 'S02'), ('XLE', 'H1', 'S05'), ('XLE', 'H1', 'S10'), ('XLE', 'H4', 'S02'), ('XLE', 'H4', 'S05'), ('XLE', 'H4', 'S10'), ('XLE', 'H4', 'S34'), ('XLE', 'M15', 'S10'), ('XLE', 'M30', 'S02'), ('XLE', 'M30', 'S05'), ('XLE', 'M30', 'S10'), ('XLE', 'M5', 'S10'), ('XLF', 'D1', 'S02'), ('XLF', 'H1', 'S05'), ('XLF', 'H1', 'S10'), ('XLF', 'H4', 'S02'), ('XLF', 'H4', 'S05'), ('XLF', 'H4', 'S10'), ('XLF', 'H4', 'S34'), ('XLF', 'M15', 'S05'), ('XLF', 'M15', 'S10'), ('XLF', 'M30', 'S05'), ('XLF', 'M30', 'S10'), ('XLK', 'D1', 'S33'), ('XLK', 'H1', 'S02'), ('XLK', 'H1', 'S05'), ('XLK', 'H1', 'S10'), ('XLK', 'H1', 'S33'), ('XLK', 'H1', 'S34'), ('XLK', 'H4', 'S02'), ('XLK', 'H4', 'S10'), ('XLK', 'H4', 'S33'), ('XLK', 'M15', 'S02'), ('XLK', 'M15', 'S10'), ('XLK', 'M30', 'S02'), ('XLK', 'M30', 'S10'), ('XLP', 'H1', 'S02'), ('XLP', 'H1', 'S05'), ('XLP', 'H1', 'S10'), ('XLP', 'H4', 'S02'), ('XLP', 'H4', 'S05'), ('XLP', 'H4', 'S10'), ('XLP', 'M15', 'S02'), ('XLP', 'M15', 'S10'), ('XLP', 'M30', 'S02'), ('XLP', 'M30', 'S05'), ('XLP', 'M30', 'S10'), ('XLU', 'D1', 'S02'), ('XLU', 'H1', 'S05'), ('XLU', 'H1', 'S10'), ('XLU', 'H1', 'S34'), ('XLU', 'H4', 'S02'), ('XLU', 'H4', 'S05'), ('XLU', 'H4', 'S33'), ('XLU', 'H4', 'S34'), ('XLU', 'M30', 'S10'), ('XLU', 'M5', 'S10'), ('XLV', 'D1', 'S33'), ('XLV', 'H1', 'S02'), ('XLV', 'H1', 'S05'), ('XLV', 'H1', 'S10'), ('XLV', 'H1', 'S34'), ('XLV', 'H4', 'S02'), ('XLV', 'H4', 'S05'), ('XLV', 'H4', 'S10'), ('XLV', 'H4', 'S33'), ('XLV', 'M15', 'S05'), ('XLV', 'M15', 'S10'), ('XLV', 'M30', 'S02'), ('XLV', 'M30', 'S05'), ('XLV', 'M30', 'S10'), ('XLV', 'M30', 'S34'), ('XLY', 'H1', 'S02'), ('XLY', 'H1', 'S05'), ('XLY', 'H1', 'S10'), ('XLY', 'H1', 'S33'), ('XLY', 'H4', 'S02'), ('XLY', 'H4', 'S05'), ('XLY', 'H4', 'S10'), ('XLY', 'H4', 'S34'), ('XLY', 'M30', 'S05'), ('XLY', 'M30', 'S10')]


# ---------------------------------------------------------------------- #
# RISK MULTIPLIER PER COMBO
# ---------------------------------------------------------------------- #
TIER_RISK = {
    # =====================================================================
    # âœ… THE 18 VALIDATED WINNERS
    # =====================================================================
    # Tier 1.00
    ("EURGBP",   "H4",  "S02"): 1.00,
    ("US30.F",   "M15", "S02"): 1.00,
    ("XAUUSD",   "H4",  "S85"): 1.00,
    ("XAUUSD",   "H4",  "S42"): 1.00,
    ("XAUUSD",   "H4",  "S75"): 1.00,
    # Tier 0.75
    ("#SOLUSD",  "D1",  "S13"): 0.75,
    ("Palladium","M30", "S06"): 0.75,
    ("XAUUSD",   "M15", "S05"): 0.75,
    ("NZDUSD",   "H4",  "S04"): 0.75,
    ("USDCHF",   "D1",  "S10"): 0.75,
    # Tier 0.50
    ("UKOIL.S",  "D1",  "S60"): 0.50,
    ("FRA40.F",  "H4",  "S05"): 0.50,
    ("XAUUSD",   "H1",  "S10"): 0.50,
    ("XAUUSD",   "M5",  "S02"): 0.50,
    # Tier 0.25
    ("XAUUSD",   "H4",  "S12"): 0.25,
    ("XAGUSD",   "M30", "S34"): 0.25,
    ("XAUUSD",   "H4",  "S60"): 0.25,
    ("JPN225",   "M30", "S02"): 0.25,

    # =====================================================================
    # ðŸš€ YOUR ORIGINAL TIER RISK (Untouched)
    # =====================================================================
    # =====================================================================
    # TIER 1.00 (Flawless OOS Performance)
    # =====================================================================
    ("EURGBP",   "H4",  "S02"): 1.00,  # PF 3.55 | DD 1.6%
    ("US30.F",   "M15", "S02"): 1.00,  # PF 2.52 | DD 4.9%
    ("XAUUSD",   "H4",  "S85"): 1.00,  # PF 1.96 | DD 1.6%
    ("XAUUSD",   "H4",  "S42"): 1.00,  # PF 1.87 | DD 1.6%
    ("XAUUSD",   "H4",  "S75"): 1.00,  # PF 1.18 | DD 3.9%

    # =====================================================================
    # TIER 0.75 (Strong Passes)
    # =====================================================================
    ("#SOLUSD",  "D1",  "S13"): 0.75,  # PF 2.09 | DD 3.6%
    ("Palladium","M30", "S06"): 0.75,  # PF 1.44 | DD 3.1%
    ("NZDUSD",   "H4",  "S04"): 0.75,  # PF 1.19 | DD 2.0%
    ("USDCHF",   "D1",  "S10"): 0.75,  # Whitelisted

    # =====================================================================
    # TIER 0.50 (High PF but failed OOS due to low trade count)
    # =====================================================================
    ("UKOIL.S",  "D1",  "S60"): 0.50,  # PF 3.87 | DD 5.4%
    ("FRA40.F",  "H4",  "S05"): 0.50,  # PF 2.23 | DD 7.3%
    ("XAUUSD",   "H1",  "S10"): 0.50,  # PF 1.92 | DD 1.6%
    ("XAUUSD",   "M5",  "S02"): 0.50,  # PF 1.73 | DD 1.0%
    ("XAUUSD",   "M15", "S02"): 0.50,  # PF 1.48 | DD 1.0%

    # =====================================================================
    # ðŸš¨ TIER 0.25 (Your original strategies that FAILED OOS)
    # =====================================================================
    ("US100.F", "H1",  "S09"): 0.25,
    ("XAUUSD",  "H4",  "S57"): 0.25,
    ("XAUUSD",  "H4",  "S60"): 0.25,
    ("JPN225",  "M15", "S05"): 0.25,
    ("XAUUSD",  "H4",  "S12"): 0.25,
    ("#BTCUSD", "H1",  "S10"): 0.25,
    ("JPN225",  "M30", "S02"): 0.25,
    ("XAUUSD",  "M15", "S05"): 0.25,
    ("XAUUSD",  "M30", "S77"): 0.25,
    ("XAUUSD",  "H1",  "S10"): 0.25,
    ("GER40",   "H4",  "S03"): 0.25,
    ("XAUUSD",  "M30", "S34"): 0.25,
    ("XAUUSD",  "M30", "S57"): 0.25,
    ("XAUUSD",  "M30", "S76"): 0.25,
    ("UK100",   "H4",  "S04"): 0.25,
    ("UK100",   "M30", "S09"): 0.25,
    ("XAUUSD",  "M30", "S93"): 0.25,
    ("XAGUSD",  "M30", "S34"): 0.25,
    ("UKOIL",   "M15", "S10"): 0.25,
    ("USDJPY",  "W1",  "S13"): 0.25,
    ("GBPUSD",  "D1",  "S04"): 0.25,
    ("GER40",   "M30", "S09"): 0.25,
    ("XAGUSD",  "H1",  "S26"): 0.25,

    # =====================================================================
    # ðŸª™ CRYPTO & ETFs (Risk capped at 0.10x to protect against math bugs)
    # =====================================================================
    ("#BNBUSD",  "H4",  "S02"): 0.10,
    ("#BCHUSD",  "M5",  "S06"): 0.10,
    ("SPY",      "D1",  "S04"): 0.10,
    ("QQQ",      "H4",  "S11"): 0.10,

    # --- NEW ASSETS 2026-12-07 @ 0.25x ---
    ("#DOTUSD", "D1", "S13"): 0.25,
    ("#DOGEUSD", "D1", "S57"): 0.25,
    ("USOIL", "D1", "S88"): 0.25,
    ("USOIL", "D1", "S85"): 0.25,
    ("#LTCUSD", "W1", "S93"): 0.25,
    ("#LTCUSD", "W1", "S77"): 0.25,
    ("#LTCUSD", "W1", "S75"): 0.25,
    ("UKOIL", "H4", "S61"): 0.25,
    ("USOIL", "W1", "S33"): 0.25,
    ("USOIL", "D1", "S76"): 0.25,
    ("#LTCUSD", "D1", "S76"): 0.25,
    ("USOIL", "H4", "S12"): 0.25,
    ("#LTCUSD", "H1", "S05"): 0.25,
    ("USOIL", "D1", "S33"): 0.25,
    ("#LTCUSD", "W1", "S57"): 0.25,
    ("#DOGEUSD", "D1", "S60"): 0.25,
    ("UKOIL", "H4", "S11"): 0.25,
    ("#LTCUSD", "H4", "S02"): 0.25,
    ("Coffee", "H4", "S42"): 0.25,
    ("UKOIL", "D1", "S85"): 0.25,
    ("UKOIL", "M30", "S02"): 0.25,
    ("USOIL", "D1", "S57"): 0.25,
    ("Cocoa", "H4", "S55"): 0.25,
    ("#LTCUSD", "H4", "S34"): 0.25,
    ("USOIL", "H4", "S11"): 0.25,
    ("#LTCUSD", "W1", "S60"): 0.25,
    ("Cocoa", "H1", "S42"): 0.25,
    ("#LTCUSD", "H1", "S60"): 0.25,
    ("USOIL", "M30", "S34"): 0.25,
    ("UKOIL", "H1", "S10"): 0.25,
    ("Coffee", "H4", "S76"): 0.25,
    ("Sugar", "W1", "S13"): 0.25,
    ("USOIL", "H1", "S26"): 0.25,
    ("USOIL", "M30", "S61"): 0.25,
    ("Sugar", "W1", "S93"): 0.25,
    ("UKOIL", "D1", "S57"): 0.25,
    ("UKOIL", "D1", "S61"): 0.25,
    ("Coffee", "H4", "S10"): 0.25,
    ("UKOIL", "W1", "S93"): 0.25,
    ("Sugar", "W1", "S76"): 0.25,
    ("Coffee", "H4", "S60"): 0.25,
    ("Coffee", "H4", "S11"): 0.25,
    ("Coffee", "H4", "S81"): 0.25,
    ("Sugar", "W1", "S57"): 0.25,
    ("Cocoa", "W1", "S88"): 0.25,
    ("Coffee", "H4", "S04"): 0.25,
    ("Sugar", "M30", "S57"): 0.25,
    ("Sugar", "W1", "S77"): 0.25,
    ("Sugar", "H1", "S42"): 0.25,
    ("Sugar", "M30", "S60"): 0.25,
    ("Sugar", "H1", "S61"): 0.25,
    ("Coffee", "H1", "S81"): 0.25,
    ("Sugar", "H1", "S57"): 0.25,
    ("Sugar", "M5", "S76"): 0.25,

    ("#3M", "H1", "S04"): 0.25,
    ("#ABNAmro", "H1", "S04"): 0.25,
    ("#AIG", "H1", "S04"): 0.25,
    ("#AMD", "H1", "S04"): 0.25,
    ("#ASML-US", "H1", "S04"): 0.25,
    ("#AT&T", "H1", "S04"): 0.25,
    ("#Abbott", "H1", "S04"): 0.25,
    ("#Adobe", "H1", "S04"): 0.25,
    ("#Aegon", "H1", "S04"): 0.25,
    ("#Air", "H1", "S04"): 0.25,
    ("#Airbus", "H1", "S04"): 0.25,
    ("#AlaskaAir", "H1", "S04"): 0.25,
    ("#Albemarle", "H1", "S04"): 0.25,
    ("#Alcoa", "H1", "S04"): 0.25,
    ("#Alibaba", "H1", "S04"): 0.25,
    ("#Allianz", "H1", "S04"): 0.25,
    ("#Alphabet", "H1", "S04"): 0.25,
    ("#Alphabet-A", "H1", "S04"): 0.25,
    ("#Altria", "H1", "S04"): 0.25,
    ("#Amazon", "H1", "S04"): 0.25,
    ("#AmericanWaterW", "H1", "S04"): 0.25,
    ("#Amex", "H1", "S04"): 0.25,
    ("#AngloAmerican", "H1", "S04"): 0.25,
    ("#Apple", "H1", "S04"): 0.25,
    ("#ArcelorMittal-", "H1", "S04"): 0.25,
    ("#BATobacco", "H1", "S04"): 0.25,
    ("#BBVA", "H1", "S04"): 0.25,
    ("#BCHUSD", "H1", "S04"): 0.25,
    ("#BNBUSD", "H1", "S04"): 0.25,
    ("#BNPParibas", "H1", "S04"): 0.25,
    ("#BP", "H1", "S04"): 0.25,
    ("#BTCUSD", "H1", "S04"): 0.25,
    ("#BTGroup", "H1", "S04"): 0.25,
    ("#Baidu", "H1", "S04"): 0.25,
    ("#BancoSabadell", "H1", "S04"): 0.25,
    ("#BancoSantander", "H1", "S04"): 0.25,
    ("#BankofAmerica", "H1", "S04"): 0.25,
    ("#Barclays", "H1", "S04"): 0.25,
    ("#Bayer", "H1", "S04"): 0.25,
    ("#Bayerische", "H1", "S04"): 0.25,
    ("#BerkshireHatha", "H1", "S04"): 0.25,
    ("#Bilibili", "H1", "S04"): 0.25,
    ("#Boeing", "H1", "S04"): 0.25,
    ("#BookingHolding", "H1", "S04"): 0.25,
    ("#Bristol-MyersS", "H1", "S04"): 0.25,
    ("#Broadcom", "H1", "S04"): 0.25,
    ("#CaixaBank", "H1", "S04"): 0.25,
    ("#Carnival-US", "H1", "S04"): 0.25,
    ("#Caterpillar", "H1", "S04"): 0.25,
    ("#Chevron", "H1", "S04"): 0.25,
    ("#Cisco", "H1", "S04"): 0.25,
    ("#Citigroup", "H1", "S04"): 0.25,
    ("#Coca-Cola", "H1", "S04"): 0.25,
    ("#CocaColaHBC", "H1", "S04"): 0.25,
    ("#Coinbase", "H1", "S04"): 0.25,
    ("US500.F", "H1", "S02"): 0.5,
    ("#BerkshireHatha", "H1", "S88"): 0.5,
    ("USA500", "H1", "S02"): 0.5,
    ("#Netflix", "H1", "S94"): 0.5,
    ("#Mastercard", "H1", "S11"): 0.5,
    ("#McDonalds", "H1", "S81"): 0.5,
    ("#McDonalds", "H1", "S06"): 0.5,
    ("#Albemarle", "H1", "S25"): 0.5,
    ("#RioTinto-UK", "H1", "S02"): 0.5,
    ("#Teva", "H1", "S33"): 0.5,
    ("#eBay", "H1", "S05"): 0.5,
    ("#Amazon", "H1", "S38"): 0.5,
    ("#Baidu", "H1", "S38"): 0.5,
    ("#Citigroup", "H1", "S34"): 0.5,
    ("#Broadcom", "H1", "S80"): 0.5,
    ("#Broadcom", "H1", "S85"): 0.5,
    ("#BerkshireHatha", "H1", "S11"): 0.5,
    ("#Mastercard", "H1", "S60"): 0.5,
    ("#Starbucks", "H1", "S66"): 0.5,
    ("#BankofAmerica", "H1", "S94"): 0.5,
    ("#Salesforce", "H1", "S63"): 0.5,
    ("#Disney", "H1", "S49"): 0.5,
    ("#McDonalds", "H1", "S71"): 0.5,
    ("#UBER", "H1", "S33"): 0.5,
    ("#LVMH", "H1", "S57"): 0.5,
    ("#S&P", "H1", "S42"): 0.5,
    ("#AmericanWaterW", "H1", "S18"): 0.5,
    ("#S&P", "H1", "S52"): 0.5,
    ("#Mastercard", "H1", "S07"): 0.5,
    ("#Volkswagen", "H1", "S94"): 0.5,
    ("#McDonalds", "H1", "S54"): 0.5,
    ("#Danone", "H1", "S60"): 0.5,
    ("XAUUSD", "H1", "S33"): 0.5,
    ("#Adobe", "H1", "S52"): 0.5,
    ("#Alibaba", "H1", "S94"): 0.5,
    ("#Disney", "H1", "S54"): 0.5,
    ("#S&P", "H1", "S05"): 0.5,
    ("#Adobe", "H1", "S71"): 0.5,
    ("#Volkswagen", "H1", "S07"): 0.5,
    ("#EliLilly", "H1", "S61"): 0.5,
    ("#Alphabet-A", "H1", "S03"): 0.5,
    ("USA2000", "H1", "S38"): 0.5,
    ("#Alphabet-A", "H1", "S34"): 0.5,
    ("#EliLilly", "H1", "S52"): 0.5,
    ("#ExxonMobil", "H1", "S45"): 0.5,
    ("#Netflix", "H1", "S32"): 0.5,
    ("#BerkshireHatha", "H1", "S66"): 0.5,
    ("UK100", "H1", "S94"): 0.5,
    ("#NatwestGroup", "H1", "S05"): 0.5,
    ("#DevonEnergy", "H1", "S02"): 0.5,
    ("#BBVA", "H1", "S24"): 0.5,
    ("USA2000", "H1", "S34"): 0.5,
    ("#MicronTechnolo", "H1", "S63"): 0.5,
    ("#Meta", "H1", "S05"): 0.5,
    ("#Alphabet-A", "H1", "S98"): 0.5,
    ("#Albemarle", "H1", "S32"): 0.5,
    ("#Barclays", "H1", "S33"): 0.5,
    ("#Tyson", "H1", "S60"): 0.5,
    ("GER40", "H1", "S98"): 0.5,
    ("#Moderna", "H1", "S85"): 0.5,
    ("#Salesforce", "H1", "S38"): 0.5,
    ("XAGEUR", "H1", "S42"): 0.5,
    ("#Salesforce", "H1", "S34"): 0.5,
    ("#NokiaCorpAdr", "H1", "S24"): 0.5,
    ("AUDUSD", "H1", "S06"): 0.5,
    ("#Adobe", "H1", "S81"): 0.5,
    ("#Moderna", "H1", "S88"): 0.5,
    ("#SiriusXM", "H1", "S02"): 0.5,
    ("#Tyson", "H1", "S26"): 0.5,
    ("#Iberdrola", "H1", "S81"): 0.5,
    ("#Baidu", "H1", "S63"): 0.5,
    ("#AIG", "H1", "S10"): 0.5,
    ("#Bilibili", "H1", "S13"): 0.5,
    ("#adidas", "H1", "S26"): 0.5,
    ("#RWE", "H1", "S04"): 0.5,
    ("#Coca-Cola", "H1", "S06"): 0.5,
    ("#BerkshireHatha", "H1", "S18"): 0.5,
    ("#WasteManagemen", "H1", "S33"): 0.5,
    ("#BerkshireHatha", "H1", "S42"): 0.5,
    ("#Chevron", "H1", "S45"): 0.5,
    ("#GoldmanSachs", "H1", "S02"): 0.5,
    ("#Coinbase", "H1", "S34"): 0.5,
    ("#Hasbro", "H1", "S60"): 0.5,
    ("FRA40", "H1", "S60"): 0.5,
    ("GBPAUD", "H1", "S11"): 0.5,
    ("HK50", "H1", "S04"): 0.5,
    ("#EliLilly", "H1", "S91"): 0.5,
    ("#Hasbro", "H1", "S98"): 0.5,
    ("#Amex", "H1", "S68"): 0.5,
    ("#AMD", "H1", "S61"): 0.5,
    ("#RealtyIncome", "H1", "S55"): 0.5,
    ("#RollsRoyce", "H1", "S89"): 0.5,
    ("#Bristol-MyersS", "H1", "S34"): 0.5,
    ("#HewlettPackard", "H1", "S63"): 0.5,
    ("#RioTinto-UK", "H1", "S04"): 0.5,
    ("USA100", "H1", "S04"): 0.5,
    ("#Alphabet", "H1", "S56"): 0.5,
    ("#Citigroup", "H1", "S89"): 0.5,
    ("#Citigroup", "H1", "S68"): 0.5,
    ("#Rivian", "H1", "S46"): 0.5,
    ("#BTGroup", "H1", "S55"): 0.5,
    ("#Microsoft", "H1", "S05"): 0.5,
    ("#McDonalds", "H1", "S04"): 0.5,
    ("#Salesforce", "H1", "S76"): 0.5,
    ("#Hasbro", "H1", "S05"): 0.5,
    ("#BookingHolding", "H1", "S46"): 0.5,
    ("#RWE", "H1", "S02"): 0.5,
    ("#Amazon", "H1", "S32"): 0.5,
    ("#Caterpillar", "H1", "S05"): 0.5,
    ("EURAUD", "H1", "S06"): 0.5,
    ("USA2000", "H1", "S05"): 0.5,
    ("#Coca-Cola", "H1", "S33"): 0.5,
    ("#AMD", "H1", "S03"): 0.5,
    ("#WasteManagemen", "H1", "S26"): 0.5,
    ("AUS200", "H1", "S94"): 0.5,
    ("USOIL.S", "H1", "S49"): 0.5,
    ("#WasteManagemen", "H1", "S61"): 0.5,
    ("#JPMorgan", "H1", "S05"): 0.5,
    ("#MonsterBeverag", "H1", "S56"): 0.5,
    ("USA2000", "H1", "S98"): 0.5,
    ("#Visa", "H1", "S55"): 0.5,
    ("#Mastercard", "H1", "S33"): 0.5,
    ("#AIG", "H1", "S07"): 0.5,
    ("#Mattel", "H1", "S05"): 0.5,
    ("#Ferrari", "H1", "S18"): 0.5,
    ("#GSK", "H1", "S63"): 0.5,
    ("#Chevron", "H1", "S46"): 0.5,
    ("#WasteManagemen", "H1", "S85"): 0.5,
    ("#Microsoft", "H1", "S27"): 0.5,
    ("EURUSD", "H1", "S94"): 0.5,
    ("USA100", "H1", "S07"): 0.5,
    ("GBPAUD", "H1", "S81"): 0.5,
    ("#Moderna", "H1", "S55"): 0.5,
    ("#Alphabet", "H1", "S98"): 0.5,
    ("#Alphabet-A", "H1", "S89"): 0.5,
    ("#EliLilly", "H1", "S49"): 0.5,
    ("#AlaskaAir", "H1", "S33"): 0.5,
    ("#Telefonica", "H1", "S02"): 0.5,
    ("#McDonalds", "H1", "S07"): 0.5,
    ("SPA35", "H1", "S05"): 0.5,
    ("#Salesforce", "H1", "S68"): 0.5,
    ("XAUUSD247", "H1", "S79"): 0.5,
    ("UKOIL", "H1", "S49"): 0.5,
    ("#Procter&Gamble", "H1", "S55"): 0.5,
    ("#Disney", "H1", "S60"): 0.5,
    ("GBPAUD", "H1", "S56"): 0.5,
    ("SUI20.F", "H1", "S94"): 0.5,
    ("#HewlettPackard", "H1", "S46"): 0.5,
    ("#ExxonMobil", "H1", "S76"): 0.5,
    ("#Hilton", "H1", "S55"): 0.5,
    ("SUI20", "H1", "S94"): 0.5,
    ("#Starbucks", "H1", "S55"): 0.5,
    ("GER40", "H1", "S24"): 0.5,
    ("#UBER", "H1", "S05"): 0.5,
    ("#MonsterBeverag", "H1", "S55"): 0.5,
    ("#TALEducation", "H1", "S24"): 0.5,
    ("#AIG", "H1", "S02"): 0.5,
    ("XAUUSD", "H1", "S89"): 0.5,
    ("#BerkshireHatha", "H1", "S49"): 0.5,
    ("#ExxonMobil", "H1", "S02"): 0.5,
    ("#HewlettPackard", "H1", "S54"): 0.5,
    ("EURAUD", "H1", "S57"): 0.5,
    ("#Alphabet", "H1", "S89"): 0.5,
    ("#Hasbro", "H1", "S63"): 0.5,
    ("#BP", "H1", "S63"): 0.5,
    ("#BerkshireHatha", "H1", "S52"): 0.5,
    ("GBPAUD", "H1", "S88"): 0.5,
    ("XAUEUR", "H1", "S56"): 0.5,
    ("#Alphabet", "H1", "S34"): 0.5,
    ("#HewlettPackard", "H1", "S94"): 0.5,
    ("#McCormick", "H1", "S80"): 0.5,
    ("#Starbucks", "H1", "S05"): 0.5,
    ("CHFPLN", "H1", "S71"): 0.5,
    ("#Bilibili", "H1", "S56"): 0.5,
    ("#XRPUSD", "H1", "S24"): 0.5,
    ("EURNZD", "H1", "S81"): 0.5,
    ("SUI20", "H1", "S64"): 0.5,
    ("FRA40", "H1", "S98"): 0.5,
    ("#Iberdrola", "H1", "S42"): 0.5,
    ("#Amazon", "H1", "S02"): 0.5,
    ("#Bilibili", "H1", "S52"): 0.5,
    ("UK100", "H1", "S18"): 0.5,
    ("USDCHF", "H1", "S88"): 0.5,
    ("#NokiaCorpAdr", "H1", "S85"): 0.5,
    ("EURAUD", "H1", "S81"): 0.5,
    ("#BP", "H1", "S02"): 0.5,
    ("#Chevron", "H1", "S66"): 0.5,
    ("#BNPParibas", "H1", "S02"): 0.5,
    ("EURAUD", "H1", "S80"): 0.5,
    ("#IntBusinessMac", "H1", "S42"): 0.5,
    ("#Nasdaq", "H1", "S46"): 0.5,
    ("#WasteManagemen", "H1", "S02"): 0.5,
    ("#XRPUSD", "H1", "S94"): 0.5,
    ("AUDNZD", "H1", "S04"): 0.5,
    ("#WarnerBrosDi", "H1", "S07"): 0.5,
    ("#Mattel", "H1", "S33"): 0.5,
    ("#ExxonMobil", "H1", "S11"): 0.5,
    ("#MonsterBeverag", "H1", "S63"): 0.5,
    ("#eBay", "H1", "S02"): 0.5,
    ("#Iberdrola", "H1", "S71"): 0.5,
    ("#Netflix", "H1", "S63"): 0.5,
    ("#Coca-Cola", "H1", "S42"): 0.5,
    ("#Teva", "H1", "S11"): 0.5,
    ("CHFPLN", "H1", "S57"): 0.5,
    ("AUDCAD", "H1", "S04"): 0.5,
    ("FRA40", "H1", "S94"): 0.5,
    ("#Mercedes", "H1", "S63"): 0.5,
    ("AUDUSD", "H1", "S94"): 0.5,
    ("#Snap", "H1", "S81"): 0.5,
    ("GBPCAD", "H1", "S05"): 0.5,
    ("XAUEUR", "H1", "S87"): 0.5,
    ("#Netflix", "H1", "S95"): 0.5,
    ("CHFSGD", "H1", "S05"): 0.5,
    ("#Alphabet", "H1", "S38"): 0.5,
    ("XAUUSD247", "H1", "S71"): 0.5,
    ("#21stCenturyFox", "H1", "S02"): 0.5,
    ("USA30", "H1", "S85"): 0.5,
    ("#Allianz", "H1", "S02"): 0.5,
    ("#Moderna", "H1", "S13"): 0.5,
    ("#Humana", "H1", "S24"): 0.5,
    ("#GeneralMotors", "H1", "S26"): 0.5,
    ("#BBVA", "H1", "S32"): 0.5,
    ("UKOIL.S", "H1", "S49"): 0.5,
    ("EURAUD", "H1", "S71"): 0.5,
    ("USDPLN", "H1", "S26"): 0.5,
    ("EURAUD", "H1", "S56"): 0.5,
    ("EURAUD", "H1", "S85"): 0.5,
    ("#GeneralElectri", "H1", "S52"): 0.5,
    ("#Starbucks", "H1", "S17"): 0.5,
    ("#Bristol-MyersS", "H1", "S26"): 0.5,
    ("AUDNZD", "H1", "S61"): 0.5,
    ("#Tyson", "H1", "S63"): 0.5,
    ("#Ford", "H1", "S26"): 0.5,
    ("FRA40", "H1", "S85"): 0.5,
    ("#FirstSolar", "H1", "S89"): 0.5,
    ("#Mastercard", "H1", "S02"): 0.5,
    ("HK50", "H1", "S32"): 0.5,
    ("#Hasbro", "H1", "S33"): 0.5,
    ("#Ford", "H1", "S24"): 0.5,
    ("#MonsterBeverag", "H1", "S13"): 0.5,
    ("#ArcelorMittal-", "H1", "S13"): 0.5,
    ("USOIL", "H1", "S89"): 0.5,
    ("USA30", "H1", "S98"): 0.5,
    ("#Salesforce", "H1", "S85"): 0.5,
    ("#Mercedes", "H1", "S33"): 0.5,
    ("JPN225", "M30", "S06"): 1.00,  # OOS-2x FULL LOT net=549.79 dd=2.99 trades=12
    ("XAUUSD", "M30", "S53"): 1.00,  # OOS-2x FULL LOT net=277.02 dd=2.09 trades=6
    ("XAUUSD", "M20", "S94"): 1.00,  # OOS-2x FULL LOT net=76.46 dd=2.14 trades=7
    ("XAUUSD", "M5", "S13"): 1.00,  # OOS-2x FULL LOT net=648.02 dd=2.12 trades=8
    ("XAUUSD", "M5", "S93"): 1.00,  # OOS-2x FULL LOT net=761.04 dd=3.18 trades=12
    ("#BTCUSD", "M30", "S06"): 1.00,  # OOS-2x FULL LOT net=328.96 dd=3.18 trades=7
    ("XAUUSD", "M5", "S53"): 1.00,  # OOS-2x FULL LOT net=800.36 dd=1.0 trades=11
    ("GER40", "M15", "S06"): 1.00,  # OOS-2x FULL LOT net=518.09 dd=1.28 trades=5
    ("XAUUSD", "M5", "S85"): 1.00,  # OOS-2x FULL LOT net=350.34 dd=1.05 trades=6
    ("XAUUSD", "M20", "S72"): 1.00,  # OOS-2x FULL LOT net=501.42 dd=0.89 trades=13
    ("XAUUSD", "M15", "S98"): 1.00,  # OOS-2x FULL LOT net=178.57 dd=2.52 trades=9
    ("XAGUSD", "M30", "S02"): 1.00,  # OOS-2x FULL LOT net=288.04 dd=1.48 trades=5
    ("EURCHF", "M30", "S63"): 1.00,  # OOS-2x FULL LOT net=232.75 dd=1.39 trades=5
    ("XAUUSD", "M5", "S54"): 1.00,  # OOS-2x FULL LOT net=220.9 dd=3.06 trades=10
    ("XAUUSD", "M5", "S24"): 1.00,  # OOS-2x FULL LOT net=289.74 dd=1.78 trades=6

}


# ---------------------------------------------------------------------- #
# LEGACY PORTFOLIO
# ---------------------------------------------------------------------- #
LEGACY_COMBOS = {
    ("XAUUSD", "M15", "S05"),
    ("NZDUSD", "H4",  "S04"),
    ("#BTCUSD", "M30", "S04"),
}


SPREADS = {
    "XAUUSD": 0.25, "XAGUSD": 0.03,
    "USOIL": 0.03, "UKOIL": 0.03,
    "EURUSD": 0.00015, "GBPUSD": 0.00015,
    "AUDUSD": 0.00015, "USDCHF": 0.00015,
    "USDCAD": 0.00015, "USDJPY": 0.015,
    "NZDUSD": 0.00015,
    "EURJPY": 0.020, "GBPJPY": 0.030,
    "EURGBP": 0.00020, "AUDJPY": 0.015,
    "CADJPY": 0.020, "EURCHF": 0.00020,
    "#BTCUSD": 30.0, "#ETHUSD": 2.5, "#BNBUSD": 5.0, "#SOLUSD": 0.5,
    "#BCHUSD": 0.5,
    "GER40": 1.0, "US30.F": 2.0, "US100.F": 1.5, "US500.F": 0.5, "UK100": 1.5, "JPN225": 1.5,
    "FRA40.F": 1.5, "UKOIL.S": 0.03, "Palladium": 0.25, "JP225.F": 1.5,
    "SPY": 0.20, "QQQ": 0.20,
}

COMMISSION_PER_LOT = {
    "XAUUSD": 8.0, "XAGUSD": 8.0,
    "USOIL": 8.0, "UKOIL": 8.0,
    "EURUSD": 4.0, "GBPUSD": 4.0,
    "AUDUSD": 4.0, "USDCHF": 4.0,
    "USDCAD": 4.0, "USDJPY": 4.0,
    "NZDUSD": 4.0,
    "EURJPY": 4.0, "GBPJPY": 4.0,
    "EURGBP": 4.0, "AUDJPY": 4.0,
    "CADJPY": 4.0, "EURCHF": 4.0,
    "#BTCUSD": 16.0, "#ETHUSD": 12.0, "#BNBUSD": 12.0, "#SOLUSD": 12.0,
    "#BCHUSD": 12.0,
    "GER40": 8.0, "US30.F": 8.0, "US100.F": 8.0, "US500.F": 8.0, "UK100": 8.0, "JPN225": 8.0,
    "FRA40.F": 8.0, "UKOIL.S": 8.0, "Palladium": 8.0, "JP225.F": 8.0,
    "SPY": 2.0, "QQQ": 2.0,
}

SLIPPAGE_TICKS = {
    "XAUUSD": 1.0, "XAGUSD": 1.0,
    "USOIL": 1.5, "UKOIL": 1.5,
    "EURUSD": 0.5, "GBPUSD": 0.8,
    "AUDUSD": 0.8, "USDCHF": 0.8,
    "USDCAD": 0.8, "USDJPY": 0.8,
    "NZDUSD": 1.0,
    "EURJPY": 1.0, "GBPJPY": 1.5,
    "EURGBP": 0.8, "AUDJPY": 1.0,
    "CADJPY": 1.0, "EURCHF": 1.0,
    "#BTCUSD": 3.0, "#ETHUSD": 3.0, "#BNBUSD": 3.0, "#SOLUSD": 3.0,
    "#BCHUSD": 3.0,
    "GER40": 2.0, "US30.F": 2.0, "US100.F": 2.0, "US500.F": 2.0, "UK100": 2.0, "JPN225": 2.0,
    "FRA40.F": 2.0, "UKOIL.S": 1.5, "Palladium": 1.0, "JP225.F": 2.0,
    "SPY": 1.0, "QQQ": 1.0,
}

DAYS_PER_1000_CANDLES = {
    "M1": 1000/1440, "M5": 1000/288, "M15": 1000/96, "M30": 1000/48,
    "H1": 1000/24, "H4": 1000/6, "D1": 1000.0, "W1": 7000.0,
}


class PortfolioValidator:
    MIN_OOS_TRADES = 10
    MIN_OOS_PF = 1.14
    MAX_OOS_DD = 25.0
    MIN_TRADES_PER_DAY = 0.01
    SUSPICIOUS_PF = 5.0
    MAX_TRADES_PER_DAY = 4.0

    EXEMPT_COMBOS = {
        ("USDCHF", "D1", "S10"),
    }

    def __init__(self, gateway: MT5Gateway, risk_manager: RiskManager):
        self.gateway = gateway
        self.risk_manager = risk_manager
        self._strategies = {
            "S02": BOSFVGStrategy(),
            "S03": CHOCHReversal(),
            "S04": FailedBreakoutReversal(),
            "S05": SupplyDemand(),
            "S06": BreakoutRetest(),
            "S07": TrendContinuation(),
            "S09": RangeReversal(),
            "S10": MultiStructureConfluence(),
            "S11": OBMitigation(),
            "S12": DXYOrderBlockConfluence(),
            "S13": MomentumDisplacement(),
            "S14": RangeExtremeFade(),
            "S26": NestedFVG(),
            "S33": MitigationBlock(),
            "S34": RejectionBlock(),
            "S42": OutsideBar(),
            "S55": S55FlowShift(),
            "S57": S57Poc(),
            "S60": S60Hvn(),
            "S61": S61Lvn(),
            "S85": S85Wedge(),
            "S75": S75Golden(),
            "S76": S76Star(),
            "S77": S77Soldiers(),
            "S81": S81Cypher(),
            "S88": S88123(),
            "S93": S93Donchian20(),
        }

    def validate_all(self, oos_count: int = 2000, in_sample_count: int = 1000,
                     use_trailing_lock: bool = False):
        results = []
        with self.gateway.connection() as gw:
            for symbol, tf_str, strat_id in FROZEN_PORTFOLIO:
                try:
                    tf = Timeframe(tf_str)
                    specs = gw.symbol_specs(symbol)
                    df = gw.get_rates(
                        symbol, tf, count=oos_count, start_pos=in_sample_count
                    )
                    if df is None or len(df) < 100:
                        logger.warning(f"Skip {symbol} {tf_str}: insufficient OOS data")
                        continue
                    strategy = self._strategies.get(strat_id)
                    if strategy is None:
                        continue

                    spread = SPREADS.get(symbol, 0.0)
                    commission = COMMISSION_PER_LOT.get(symbol, 2.0)
                    slippage = SLIPPAGE_TICKS.get(symbol, 1.0)

                    combo_key = (symbol, tf_str, strat_id)
                    tier_multiplier = TIER_RISK.get(combo_key, 1.0)

                    bt = Backtester(
                        strategy, self.risk_manager,
                        initial_balance=10000.0, spread_pips=spread,
                        commission_per_lot_roundtrip=commission,
                        slippage_ticks=slippage,
                        tier_multiplier=tier_multiplier,
                        use_trailing_lock=use_trailing_lock,
                        legacy_combos=LEGACY_COMBOS,
                    )
                    res = bt.run(df, symbol, specs, timeframe=tf.value)

                    win_rate = (
                        res.winning_trades / res.total_trades * 100
                        if res.total_trades > 0 else 0
                    )
                    net_profit = res.final_balance - res.initial_balance
                    days = DAYS_PER_1000_CANDLES.get(tf_str, 100) * (oos_count / 1000)
                    tpd = res.total_trades / max(days, 1e-6)

                    passed, reason = self._verdict(res, net_profit, tpd, symbol, tf_str, strat_id)

                    results.append(ValidationResult(
                        symbol=symbol, timeframe=tf_str, strategy_id=strat_id,
                        oos_trades=res.total_trades, oos_pf=res.profit_factor,
                        oos_dd=res.max_drawdown_pct, oos_winrate=win_rate,
                        oos_net_profit=net_profit, trades_per_day=tpd,
                        passed=passed, reason=reason,
                    ))
                except Exception as exc:
                    logger.error(f"OOS failed {symbol} {tf_str} {strat_id}: {exc}")
        return results

    def _verdict(self, res, net_profit, tpd, symbol, tf_str, strat_id):
        if (symbol, tf_str, strat_id) in self.EXEMPT_COMBOS:
            return True, f"PASS (Whitelisted) N={res.total_trades} PF={res.profit_factor:.2f}"

        if res.total_trades < self.MIN_OOS_TRADES:
            return False, f"N={res.total_trades}<{self.MIN_OOS_TRADES}"
        if res.profit_factor > self.SUSPICIOUS_PF:
            return False, f"PF={res.profit_factor:.1f} suspicious"
        if res.profit_factor < self.MIN_OOS_PF:
            return False, f"PF={res.profit_factor:.2f}<{self.MIN_OOS_PF}"
        if res.max_drawdown_pct > self.MAX_OOS_DD:
            return False, f"DD={res.max_drawdown_pct:.1f}%>{self.MAX_OOS_DD}%"
        if net_profit <= 0:
            return False, f"Net ${net_profit:+,.0f}"
        if tpd < self.MIN_TRADES_PER_DAY:
            return False, f"Freq {tpd:.3f}/day<{self.MIN_TRADES_PER_DAY}"
        if tpd > self.MAX_TRADES_PER_DAY:
            return False, f"Freq {tpd:.2f}/day too high"
        return True, (
            f"PASS N={res.total_trades} PF={res.profit_factor:.2f} "
            f"DD={res.max_drawdown_pct:.1f}% {tpd:.2f}/day"
        )

    def save_report(self, results, path):
        payload = {
            "validated_at": datetime.now(timezone.utc).isoformat(),
            "total_combos": len(results),
            "passed": sum(1 for r in results if r.passed),
            "failed": sum(1 for r in results if not r.passed),
            "results": [r.__dict__ for r in results],
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
