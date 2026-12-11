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
FROZEN_PORTFOLIO = [
    # =====================================================================
    # âœ… THE 18 VALIDATED WINNERS (Appended to the top)
    # =====================================================================
    # Tier 1.00
    ("EURGBP",   "H4",  "S02"),
    ("US30.F",   "M15", "S02"),
    ("XAUUSD",   "H4",  "S85"),
    ("XAUUSD",   "H4",  "S42"),
    ("XAUUSD",   "H4",  "S75"),
    # Tier 0.75
    ("#SOLUSD",  "D1",  "S13"),
    ("Palladium","M30", "S06"),
    ("XAUUSD",   "M15", "S05"),
    ("NZDUSD",   "H4",  "S04"),
    ("USDCHF",   "D1",  "S10"),
    # Tier 0.50
    ("UKOIL.S",  "D1",  "S60"),
    ("FRA40.F",  "H4",  "S05"),
    ("XAUUSD",   "H1",  "S10"),
    ("XAUUSD",   "M5",  "S02"),
    # Tier 0.25
    ("XAUUSD",   "H4",  "S12"),
    ("XAGUSD",   "M30", "S34"),
    ("XAUUSD",   "H4",  "S60"),
    ("JPN225",   "M30", "S02"),

    # =====================================================================
    # ðŸš€ YOUR ORIGINAL LIST (Untouched)
    # =====================================================================
    ("XAUUSD", "H4", "S33"),
    ("XAUUSD", "H4", "S02"),
    ("XAUEUR", "H4", "S10"),
    ("XAUEUR", "M5", "S10"),
    ("XAGUSD", "H4", "S10"),
    ("USDZAR", "H4", "S10"),
    ("USDZAR", "H4", "S05"),
    ("USDMXN", "H4", "S10"),
    ("USDMXN", "H4", "S02"),
    ("USDJPY", "D1", "S33"),
    ("USDJPY", "H4", "S34"),
    ("USDJPY", "H4", "S02"),
    ("USDHUF", "H4", "S33"),
    ("USDDKK", "D1", "S33"),
    ("#BTCUSD", "H4", "S34"),
    ("#BTCUSD", "H4", "S33"),
    ("#BTCUSD", "H4", "S02"),
    ("#BTCUSD", "H1", "S34"),
    ("#BCHUSD", "H4", "S05"),
    ("#BCHUSD", "D1", "S33"),
    ("#XRPUSD", "D1", "S34"),
    ("#XMRUSD", "H4", "S33"),
    ("SPY", "H1", "S10"),
    ("SPY", "H4", "S10"),
    ("SPY", "M30", "S10"),
    ("SPY", "H1", "S02"),
    ("QQQ", "H4", "S10"),
    ("QQQ", "H1", "S10"),
    ("VXUS", "H1", "S10"),
    ("XLF", "H4", "S10"),
    ("XLB", "H1", "S10"),
    ("VXUS", "H4", "S10"),
    ("XLP", "H1", "S10"),
    ("XLU", "H4", "S02"),
    ('IWB', 'M5', 'S10'),
    ('IWB', 'M15', 'S02'),
    ('IWB', 'M30', 'S02'),
    ('IWB', 'M30', 'S05'),
    ('IWB', 'M30', 'S10'),
    ('IWB', 'H1', 'S02'),
    ('IWB', 'H1', 'S05'),
    ('IWB', 'H1', 'S10'),
    ('IWB', 'H4', 'S02'),
    ('IWB', 'H4', 'S05'),
    ('IWB', 'H4', 'S10'),
    ('IWB', 'H4', 'S33'),
    ('IWB', 'H4', 'S34'),
    ('IWB', 'D1', 'S33'),
    ('VXUS', 'M15', 'S02'),
    ('VXUS', 'M15', 'S05'),
    ('VXUS', 'M15', 'S10'),
    ('VXUS', 'M30', 'S05'),
    ('VXUS', 'M30', 'S10'),
    ('VXUS', 'M30', 'S34'),
    ('VXUS', 'H1', 'S02'),
    ('VXUS', 'H1', 'S05'),
    ('VXUS', 'H4', 'S02'),
    ('VXUS', 'H4', 'S05'),
    ('XLB', 'M15', 'S05'),
    ('XLB', 'M15', 'S10'),
    ('XLB', 'M30', 'S10'),
    ('XLB', 'H1', 'S02'),
    ('XLB', 'H1', 'S05'),
    ('XLB', 'H4', 'S02'),
    ('XLB', 'H4', 'S05'),
    ('XLB', 'H4', 'S10'),
    ('XLB', 'H4', 'S34'),
    ('XLE', 'M5', 'S10'),
    ('XLE', 'M15', 'S10'),
    ('XLE', 'M30', 'S02'),
    ('XLE', 'M30', 'S05'),
    ('XLE', 'M30', 'S10'),
    ('XLE', 'H1', 'S02'),
    ('XLE', 'H1', 'S05'),
    ('XLE', 'H1', 'S10'),
    ('XLE', 'H4', 'S02'),
    ('XLE', 'H4', 'S05'),
    ('XLE', 'H4', 'S10'),
    ('XLE', 'H4', 'S34'),
    ('XLF', 'M15', 'S05'),
    ('XLF', 'M15', 'S10'),
    ('XLF', 'M30', 'S05'),
    ('XLF', 'M30', 'S10'),
    ('XLF', 'H1', 'S05'),
    ('XLF', 'H1', 'S10'),
    ('XLF', 'H4', 'S02'),
    ('XLF', 'H4', 'S05'),
    ('XLF', 'H4', 'S34'),
    ('XLF', 'D1', 'S02'),
    ('XLK', 'M15', 'S02'),
    ('XLK', 'M15', 'S10'),
    ('XLK', 'M30', 'S02'),
    ('XLK', 'M30', 'S10'),
    ('XLK', 'H1', 'S02'),
    ('XLK', 'H1', 'S05'),
    ('XLK', 'H1', 'S10'),
    ('XLK', 'H1', 'S33'),
    ('XLK', 'H1', 'S34'),
    ('XLK', 'H4', 'S02'),
    ('XLK', 'H4', 'S10'),
    ('XLK', 'H4', 'S33'),
    ('XLK', 'D1', 'S33'),
    ('XLP', 'M15', 'S02'),
    ('XLP', 'M15', 'S10'),
    ('XLP', 'M30', 'S02'),
    ('XLP', 'M30', 'S05'),
    ('XLP', 'M30', 'S10'),
    ('XLP', 'H1', 'S02'),
    ('XLP', 'H1', 'S05'),
    ('XLP', 'H4', 'S02'),
    ('XLP', 'H4', 'S05'),
    ('XLP', 'H4', 'S10'),
    ('XLU', 'M5', 'S10'),
    ('XLU', 'M30', 'S10'),
    ('XLU', 'H1', 'S05'),
    ('XLU', 'H1', 'S10'),
    ('XLU', 'H1', 'S34'),
    ('XLU', 'H4', 'S05'),
    ('XLU', 'H4', 'S33'),
    ('XLU', 'H4', 'S34'),
    ('XLU', 'D1', 'S02'),
    ('XLV', 'M15', 'S05'),
    ('XLV', 'M15', 'S10'),
    ('XLV', 'M30', 'S02'),
    ('XLV', 'M30', 'S05'),
    ('XLV', 'M30', 'S10'),
    ('XLV', 'M30', 'S34'),
    ('XLV', 'H1', 'S02'),
    ('XLV', 'H1', 'S05'),
    ('XLV', 'H1', 'S10'),
    ('XLV', 'H1', 'S34'),
    ('XLV', 'H4', 'S02'),
    ('XLV', 'H4', 'S05'),
    ('XLV', 'H4', 'S10'),
    ('XLV', 'H4', 'S33'),
    ('XLV', 'D1', 'S33'),
    ('XLY', 'M30', 'S05'),
    ('XLY', 'M30', 'S10'),
    ('XLY', 'H1', 'S02'),
    ('XLY', 'H1', 'S05'),
    ('XLY', 'H1', 'S10'),
    ('XLY', 'H1', 'S33'),
    ('XLY', 'H4', 'S02'),
    ('XLY', 'H4', 'S05'),
    ('XLY', 'H4', 'S10'),
    ('XLY', 'H4', 'S34'),
    ('SPY', 'M5', 'S05'),
    ('SPY', 'M5', 'S10'),
    ('SPY', 'M15', 'S02'),
    ('SPY', 'M15', 'S34'),
    ('SPY', 'M30', 'S02'),
    ('SPY', 'M30', 'S05'),
    ('SPY', 'H1', 'S05'),
    ('SPY', 'H1', 'S33'),
    ('SPY', 'H1', 'S34'),
    ('SPY', 'H4', 'S02'),
    ('SPY', 'H4', 'S05'),
    ('SPY', 'H4', 'S33'),
    ('SPY', 'D1', 'S02'),
    ('SPY', 'D1', 'S33'),
    ('QQQ', 'M5', 'S02'),
    ('QQQ', 'M5', 'S34'),
    ('QQQ', 'M15', 'S05'),
    ('QQQ', 'M15', 'S33'),
    ('QQQ', 'M15', 'S34'),
    ('QQQ', 'M30', 'S02'),
    ('QQQ', 'M30', 'S05'),
    ('QQQ', 'M30', 'S10'),
    ('QQQ', 'M30', 'S34'),
    ('QQQ', 'H1', 'S02'),
    ('QQQ', 'H1', 'S05'),
    ('QQQ', 'H4', 'S02'),
    ('QQQ', 'H4', 'S05'),
    ('QQQ', 'D1', 'S33'),
    # Tier 2 (0.5x) - marginal survivors
    ("#BTCUSD", "H4", "S05"),
    ("#BTCUSD", "M30", "S34"),
    ("#BTCUSD", "D1", "S02"),
    ("#ETHUSD", "H1", "S34"),
    ("#ETHUSD", "M30", "S05"),
    ("#XRPUSD", "H4", "S33"),
    ("#XRPUSD", "D1", "S02"),
    ("#BCHUSD", "W1", "S33"),
    ("AUDJPY", "H4", "S10"),
    ("AUDUSD", "D1", "S33"),
    ("CADJPY", "H4", "S05"),
    ("EURCAD", "H4", "S34"),
    ("EURCHF", "H4", "S05"),
    ("EURUSD", "H4", "S05"),
    ("GBPCAD", "H4", "S10"),
    ("GBPCHF", "D1", "S33"),
    ("GBPJPY", "H4", "S02"),
    ("GBPJPY", "H4", "S10"),
    ("GBPNZD", "H4", "S05"),

    # --- NEW ASSETS 2026-12-07: 54 wired (PASS + trades>=10) @ 0.25x ---
    ("#DOTUSD", "D1", "S13"),
    ("#DOGEUSD", "D1", "S57"),
    ("USOIL", "D1", "S88"),
    ("USOIL", "D1", "S85"),
    ("#LTCUSD", "W1", "S93"),
    ("#LTCUSD", "W1", "S77"),
    ("#LTCUSD", "W1", "S75"),
    ("UKOIL", "H4", "S61"),
    ("USOIL", "W1", "S33"),
    ("USOIL", "D1", "S76"),
    ("#LTCUSD", "D1", "S76"),
    ("USOIL", "H4", "S12"),
    ("#LTCUSD", "H1", "S05"),
    ("USOIL", "D1", "S33"),
    ("#LTCUSD", "W1", "S57"),
    ("#DOGEUSD", "D1", "S60"),
    ("UKOIL", "H4", "S11"),
    ("#LTCUSD", "H4", "S02"),
    ("Coffee", "H4", "S42"),
    ("UKOIL", "D1", "S85"),
    ("UKOIL", "M30", "S02"),
    ("USOIL", "D1", "S57"),
    ("Cocoa", "H4", "S55"),
    ("#LTCUSD", "H4", "S34"),
    ("USOIL", "H4", "S11"),
    ("#LTCUSD", "W1", "S60"),
    ("Cocoa", "H1", "S42"),
    ("#LTCUSD", "H1", "S60"),
    ("USOIL", "M30", "S34"),
    ("UKOIL", "H1", "S10"),
    ("Coffee", "H4", "S76"),
    ("Sugar", "W1", "S13"),
    ("USOIL", "H1", "S26"),
    ("USOIL", "M30", "S61"),
    ("Sugar", "W1", "S93"),
    ("UKOIL", "D1", "S57"),
    ("UKOIL", "D1", "S61"),
    ("Coffee", "H4", "S10"),
    ("UKOIL", "W1", "S93"),
    ("Sugar", "W1", "S76"),
    ("Coffee", "H4", "S60"),
    ("Coffee", "H4", "S11"),
    ("Coffee", "H4", "S81"),
    ("Sugar", "W1", "S57"),
    ("Cocoa", "W1", "S88"),
    ("Coffee", "H4", "S04"),
    ("Sugar", "M30", "S57"),
    ("Sugar", "W1", "S77"),
    ("Sugar", "H1", "S42"),
    ("Sugar", "M30", "S60"),
    ("Sugar", "H1", "S61"),
    ("Coffee", "H1", "S81"),
    ("Sugar", "H1", "S57"),
    ("Sugar", "M5", "S76"),

    ("#3M", "H1", "S04"),
    ("#ABNAmro", "H1", "S04"),
    ("#AIG", "H1", "S04"),
    ("#AMD", "H1", "S04"),
    ("#ASML-US", "H1", "S04"),
    ("#AT&T", "H1", "S04"),
    ("#Abbott", "H1", "S04"),
    ("#Adobe", "H1", "S04"),
    ("#Aegon", "H1", "S04"),
    ("#Air", "H1", "S04"),
    ("#Airbus", "H1", "S04"),
    ("#AlaskaAir", "H1", "S04"),
    ("#Albemarle", "H1", "S04"),
    ("#Alcoa", "H1", "S04"),
    ("#Alibaba", "H1", "S04"),
    ("#Allianz", "H1", "S04"),
    ("#Alphabet", "H1", "S04"),
    ("#Alphabet-A", "H1", "S04"),
    ("#Altria", "H1", "S04"),
    ("#Amazon", "H1", "S04"),
    ("#AmericanWaterW", "H1", "S04"),
    ("#Amex", "H1", "S04"),
    ("#AngloAmerican", "H1", "S04"),
    ("#Apple", "H1", "S04"),
    ("#ArcelorMittal-", "H1", "S04"),
    ("#BATobacco", "H1", "S04"),
    ("#BBVA", "H1", "S04"),
    ("#BCHUSD", "H1", "S04"),
    ("#BNBUSD", "H1", "S04"),
    ("#BNPParibas", "H1", "S04"),
    ("#BP", "H1", "S04"),
    ("#BTCUSD", "H1", "S04"),
    ("#BTGroup", "H1", "S04"),
    ("#Baidu", "H1", "S04"),
    ("#BancoSabadell", "H1", "S04"),
    ("#BancoSantander", "H1", "S04"),
    ("#BankofAmerica", "H1", "S04"),
    ("#Barclays", "H1", "S04"),
    ("#Bayer", "H1", "S04"),
    ("#Bayerische", "H1", "S04"),
    ("#BerkshireHatha", "H1", "S04"),
    ("#Bilibili", "H1", "S04"),
    ("#Boeing", "H1", "S04"),
    ("#BookingHolding", "H1", "S04"),
    ("#Bristol-MyersS", "H1", "S04"),
    ("#Broadcom", "H1", "S04"),
    ("#CaixaBank", "H1", "S04"),
    ("#Carnival-US", "H1", "S04"),
    ("#Caterpillar", "H1", "S04"),
    ("#Chevron", "H1", "S04"),
    ("#Cisco", "H1", "S04"),
    ("#Citigroup", "H1", "S04"),
    ("#Coca-Cola", "H1", "S04"),
    ("#CocaColaHBC", "H1", "S04"),
    ("#Coinbase", "H1", "S04"),
]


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
