"""GODSWILL entry point."""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, date
import importlib
import csv
import os
from pathlib import Path
from collections import defaultdict

import matplotlib.pyplot as plt

from configuration.settings import Settings, resolve_config_path
from database.connection import Database
from app_logging.setup import configure_logging
from core.enums import Timeframe
from core.exceptions import MarketDataError, MT5ConnectionError

VERSION = "0.5.2" # Fixed strategy ID routing


def _load() -> tuple[Settings, Database, "logging.Logger"]:
    path = resolve_config_path()
    try:
        settings = Settings.load(path)
    except Exception as exc:
        print(f"[FATAL] Config load failed: {exc}", file=sys.stderr)
        sys.exit(2)
    settings.app.data_dir.mkdir(parents=True, exist_ok=True)
    logger = configure_logging(settings.app.data_dir, settings.app.log_level)
    db = Database(settings.database.path)
    db.initialize()
    logger.info("Config loaded from %s; DB schema v%s", path, db.schema_version())

    # â”€â”€ Apply regime thresholds to SYMBOL_PROFILES / DEFAULT_PROFILE â”€â”€
    try:
        from execution.trailing_lock import apply_regime_config
        apply_regime_config(settings.regime.model_dump())
    except ModuleNotFoundError as exc:
        logger.warning("Regime config not applied (missing dep): %s", exc)
    except AttributeError as exc:
        logger.error(
            "Regime config not applied â€” RegimeSettings missing from "
            "configuration/settings.py? (%s)", exc,
        )
    except Exception as exc:
        logger.error("Regime config failed: %s", exc)

    return settings, db, logger


# --------------------------------------------------------------------------- #
# Utility commands
# --------------------------------------------------------------------------- #

def cmd_doctor(args):
    print(f"GODSWILL {VERSION} â€” environment check")
    missing = []
    for mod in ("pydantic", "pandas", "numpy", "PySide6", "matplotlib",
                "pyqtgraph", "MetaTrader5"):
        try:
            __import__(mod)
            print(f"  \u2713 {mod}")
        except ImportError:
            missing.append(mod)
            print(f"  \u2717 {mod} MISSING")
    settings, db, _ = _load()
    print(f"  \u2713 database at {db.db_path} (schema v{db.schema_version()})")
    if missing:
        print(f"\nInstall: pip install {' '.join(missing)}")
        return 1
    print("\nEnvironment OK.")
    return 0


def cmd_discover(args):
    from market_data.mt5_discovery import discover_terminal_paths
    paths = discover_terminal_paths()
    if not paths:
        print("No MT5 terminals detected.")
        return 1
    print(f"Detected {len(paths)} terminal(s):")
    for i, p in enumerate(paths, 1):
        print(f"  [{i}] {p}")
    return 0


def cmd_version(args):
    _, db, _ = _load()
    print(f"GODSWILL {VERSION} â€” schema v{db.schema_version()}")
    return 0


def cmd_run(args):
    """Launch the tabbed PySide6 trading terminal with Settings editor."""
    from PySide6.QtWidgets import QApplication
    from dashboard.main_window import MainWindow
    from dashboard.theme import apply_dark_theme

    settings, db, _ = _load()
    app = QApplication(sys.argv)
    apply_dark_theme(app)
    win = MainWindow(
        settings=settings,
        db=db,
        db_version=db.schema_version(),
    )
    win.show()
    return app.exec()


# --------------------------------------------------------------------------- #
# Data commands
# --------------------------------------------------------------------------- #

def cmd_data(args):
    from market_data.mt5_provider import MT5MarketDataProvider
    from market_data.validation import validate_ohlcv
    settings, db, _ = _load()
    provider = MT5MarketDataProvider(
        settings.mt5, db,
        symbol_suffix=args.suffix, symbol_prefix=args.prefix,
    )
    try:
        tf = Timeframe(args.timeframe)
    except ValueError:
        print(f"[FATAL] Unknown timeframe: {args.timeframe}")
        return 2
    try:
        df = provider.get_candles(args.symbol, tf, count=args.count)
    except (MarketDataError, MT5ConnectionError) as exc:
        print(f"[MT5 ERROR] {exc}")
        return 3
    print(validate_ohlcv(df, args.symbol, tf).summary())
    return 0


def cmd_specs(args):
    from market_data.mt5_provider import MT5MarketDataProvider
    settings, db, _ = _load()
    provider = MT5MarketDataProvider(
        settings.mt5, db,
        symbol_suffix=args.suffix, symbol_prefix=args.prefix,
    )
    try:
        specs = provider.get_symbol_specs(args.symbol)
    except (MarketDataError, MT5ConnectionError) as exc:
        print(f"[MT5 ERROR] {exc}")
        return 3
    width = max(len(k) for k in specs)
    print(f"Specs for {args.symbol}:")
    for k, v in specs.items():
        print(f"  {k:<{width}} : {v}")
    return 0


def cmd_symbols(args):
    from market_data.mt5_provider import MT5MarketDataProvider
    settings, db, _ = _load()
    provider = MT5MarketDataProvider(settings.mt5, db)
    try:
        names = provider.list_available_symbols()
    except (MarketDataError, MT5ConnectionError) as exc:
        print(f"[MT5 ERROR] {exc}")
        return 3
    pattern = (args.pattern or "").upper()
    filtered = [n for n in names if pattern in n.upper()] if pattern else names
    print(f"{len(filtered)} symbols matching '{args.pattern}' (showing {args.limit}):")
    for n in filtered[:args.limit]:
        print(f"  {n}")
    if len(filtered) > args.limit:
        print(f"  ... and {len(filtered) - args.limit} more")
    return 0


# --------------------------------------------------------------------------- #
# Backtest + Scan
# --------------------------------------------------------------------------- #

def _load_strategies():
    from strategies.s01_liquidity_sweep import LiquiditySweepReversal
    from strategies.s02_bos_fvg import BOSFVGStrategy
    from strategies.s03_choch_reversal import CHOCHReversal
    from strategies.s04_failed_breakout import FailedBreakoutReversal
    from strategies.s05_supply_demand import SupplyDemand
    from strategies.s06_breakout_retest import BreakoutRetest
    from strategies.s07_trend_continuation import TrendContinuation
    from strategies.s08_classical_patterns import DoubleTopBottom
    from strategies.s09_range_reversal import RangeReversal
    from strategies.s10_multi_structure import MultiStructureConfluence
    from strategies.s11_ob_mitigation import OBMitigation
    from strategies.s12_dxy_ob_confluence import DXYOrderBlockConfluence
    from strategies.s13_momentum_displacement import MomentumDisplacement
    from strategies.s14_range_extreme_fade import RangeExtremeFade
    from strategies.s15_turtle_soup import TurtleSoup
    from strategies.s16_judas_swing import JudasSwing
    from strategies.s17_inducement_sweep import InducementSweep
    from strategies.s18_liquidity_void import LiquidityVoidFill
    from strategies.s19_sl_cluster import SLClusterHunt
    from strategies.s20_pdh_pdl import PDH_PDL_Sweep
    from strategies.s21_pwh_pwl import PWH_PWL_Sweep
    from strategies.s22_session_purge import SessionExtremePurge
    from strategies.s23_wick_fill import WickFill
    from strategies.s24_trendline_break import RetailTrendlineBreak
    from strategies.s25_inverse_fvg import InverseFVG
    from strategies.s26_nested_fvg import NestedFVG
    from strategies.s27_volume_imbalance import VolumeImbalance
    from strategies.s28_silver_bullet import SilverBullet
    from strategies.s29_asian_breakout import AsianRangeBreakout
    from strategies.s30_orb import ORB
    from strategies.s31_amd import AMDSweep
    from strategies.s32_breaker_block import BreakerBlock
    from strategies.s33_mitigation import MitigationBlock
    from strategies.s34_rejection import RejectionBlock
    from strategies.s35_vwap import VWAPReversion
    from strategies.s36_volume_climax import VolumeClimax
    from strategies.s37_rsi_divergence import RSIDivergence
    from strategies.s38_daily_open import DailyOpenSweep
    from strategies.s39_pdm import PDM
    from strategies.s40_fib_daily import FibDaily
    from strategies.s41_inside_bar import InsideBarFalse
    from strategies.s42_outside_bar import OutsideBar
    from strategies.s43_master_candle import MasterCandle
    from strategies.s44_fvg_overlap import FVGOverlap

    strat_dict = {
        "S01": LiquiditySweepReversal(), "S02": BOSFVGStrategy(), "S03": CHOCHReversal(),
        "S04": FailedBreakoutReversal(), "S05": SupplyDemand(), "S06": BreakoutRetest(),
        "S07": TrendContinuation(), "S08": DoubleTopBottom(), "S09": RangeReversal(),
        "S10": MultiStructureConfluence(), "S11": OBMitigation(), "S12": DXYOrderBlockConfluence(),
        "S13": MomentumDisplacement(), "S14": RangeExtremeFade(), "S15": TurtleSoup(),
        "S16": JudasSwing(), "S17": InducementSweep(), "S18": LiquidityVoidFill(),
        "S19": SLClusterHunt(), "S20": PDH_PDL_Sweep(), "S21": PWH_PWL_Sweep(),
        "S22": SessionExtremePurge(), "S23": WickFill(), "S24": RetailTrendlineBreak(),
        "S25": InverseFVG(), "S26": NestedFVG(), "S27": VolumeImbalance(),
        "S28": SilverBullet(), "S29": AsianRangeBreakout(), "S30": ORB(),
        "S31": AMDSweep(), "S32": BreakerBlock(), "S33": MitigationBlock(),
        "S34": RejectionBlock(), "S35": VWAPReversion(), "S36": VolumeClimax(),
        "S37": RSIDivergence(), "S38": DailyOpenSweep(), "S39": PDM(),
        "S40": FibDaily(), "S41": InsideBarFalse(), "S42": OutsideBar(),
        "S43": MasterCandle(), "S44": FVGOverlap()
    }

    s45_to_100 = {
        "s45_propulsion": "S45", "s46_vacuum": "S46", "s47_london_kz": "S47",
        "s48_ny_kz": "S48", "s49_midnight_bias": "S49", "s50_0830_candle": "S50",
        "s51_1000_reversal": "S51", "s52_london_close": "S52", "s53_day_bias": "S53",
        "s54_power_of_3": "S54", "s55_flow_shift": "S55", "s56_vwap_bounce": "S56",
        "s57_poc": "S57", "s58_vah": "S58", "s59_val": "S59", "s60_hvn": "S60",
        "s61_lvn": "S61", "s62_absorption": "S62", "s63_weekly_open": "S63",
        "s64_monthly_open": "S64", "s65_std_dev": "S65", "s66_midnight_mag": "S66",
        "s67_0830_mag": "S67", "s68_round_num": "S68", "s69_asian_50": "S69",
        "s70_smt_div": "S70", "s71_idx_smt": "S71", "s72_pin_prem": "S72",
        "s73_doji_ex": "S73", "s74_tweezer": "S74", "s75_golden": "S75",
        "s76_star": "S76", "s77_soldiers": "S77", "s78_high_wave": "S78",
        "s79_qm": "S79", "s80_hs_fvg": "S80", "s81_cypher": "S81",
        "s82_bat": "S82", "s83_gartley": "S83", "s84_butterfly": "S84",
        "s85_wedge": "S85", "s86_flag": "S86", "s87_cup": "S87",
        "s88_123": "S88", "s89_bb_squeeze": "S89", "s90_bb_3sd": "S90",
        "s91_atr_extreme": "S91", "s92_keltner": "S92", "s93_donchian20": "S93",
        "s94_donchian55": "S94", "s95_vcp": "S95", "s96_gap_fill": "S96",
        "s97_rsi_div": "S97", "s98_adx_ex": "S98", "s99_pivot": "S99",
        "s100_cpr": "S100"
    }

    for filename, strat_id in s45_to_100.items():
        try:
            module = importlib.import_module(f"strategies.{filename}")
            class_name = "".join(word.capitalize() for word in filename.split('_'))
            strat_class = getattr(module, class_name)
            strat_dict[strat_id] = strat_class()
        except Exception as e:
            pass

    return strat_dict


def cmd_backtest(args):
    from market_data.mt5_gateway import MT5Gateway
    from risk_management.engine import RiskManager
    from backtesting.engine import Backtester

    settings, _, _ = _load()
    gateway = MT5Gateway(settings.mt5)

    try:
        tf = Timeframe(args.timeframe)
    except ValueError:
        print(f"[FATAL] {args.timeframe}")
        return 2

    try:
        with gateway.connection() as gw:
            df = gw.get_rates(args.symbol, tf, count=args.count)
            specs = gw.symbol_specs(args.symbol)
    except Exception as exc:
        print(f"[MT5 ERROR] {exc}")
        return 3

    strategies = _load_strategies()
    strat = strategies.get(args.strategy.upper())
    if not strat:
        print("[FATAL] Unknown strategy")
        return 2

    rm = RiskManager(settings.risk)
    if args.fixed_risk > 0:
        rm.config.fixed_risk_amount = args.fixed_risk

    # REAL COSTS - do NOT use args.spread (guessed). Pull live from MT5.
    from costs import get_real_costs
    _real = get_real_costs(args.symbol)
    print(f"[COSTS] {args.symbol} spread={_real['spread_price']:.3f} swap=10.0/lot/night commission=0.0 (assumed) slippage=0.0 (excluded)")
    bt = Backtester(strat, rm, initial_balance=args.balance, spread_pips=_real["spread_price"], commission_per_lot_roundtrip=0.0, slippage_ticks=0.0, swap_per_lot_per_night=10.0)
    result = bt.run(df, args.symbol, specs, timeframe=tf.value)
    # --- OOS 70/30 ---
    _sorted = sorted(result.trades, key=lambda x: x.exit_time)
    _cut = int(len(_sorted) * 0.70)
    _is_net = sum(x.pnl for x in _sorted[:_cut])
    _oos_net = sum(x.pnl for x in _sorted[_cut:])
    _cut_date = _sorted[_cut-1].exit_time if _cut else None
    print(f"[OOS] {args.symbol} {tf.value} {args.strategy} IS trades={_cut} net=${_is_net:+,.2f} | OOS trades={len(_sorted)-_cut} net=${_oos_net:+,.2f} | cut={_cut_date}")

    print("=" * 50)
    print(f" BACKTEST RESULTS: {result.strategy_id} ")
    print("=" * 50)
    print(f"Initial : ${result.initial_balance:,.2f}")
    print(f"Final   : ${result.final_balance:,.2f}")
    print(f"Net     : ${(result.final_balance - result.initial_balance):,.2f}")
    print(f"Trades  : {result.total_trades}")
    wr = (result.winning_trades / result.total_trades * 100) if result.total_trades else 0
    print(f"Win Rate: {wr:.1f}%")
    print(f"PF      : {result.profit_factor:.2f}")
    print(f"Max DD  : {result.max_drawdown_pct:.2f}%")
    print("=" * 50)

    plt.figure(figsize=(10, 5))
    plt.plot(result.equity_curve, color='#00FF00', linewidth=2)
    plt.title(f"Equity Curve - {result.strategy_id} ({args.symbol})", fontweight='bold')
    plt.xlabel("Trade Number")
    plt.ylabel("Balance ($)")
    plt.grid(True, linestyle='--', alpha=0.7)
    plt.tight_layout()
    plt.show()
    return 0


def cmd_scan_all(args):
    """Scan exactly 3 symbols per asset class across M5-D1."""
    from market_data.mt5_gateway import MT5Gateway
    from risk_management.engine import RiskManager
    from backtesting.engine import Backtester
    from research.scan_report import ScanRow
    from research.validation import FROZEN_PORTFOLIO

    settings, _, _ = _load()
    gateway = MT5Gateway(settings.mt5)

    # --- 1. TIMEFRAMES (Excluding M1, W1, MN1) ---
    timeframes = [
        Timeframe.M5, Timeframe.M15, Timeframe.M30,
        Timeframe.H1, Timeframe.H4, Timeframe.D1,
    ]

    all_strategies = _load_strategies()
    requested = [s.strip().upper() for s in args.strategies.split(",")]
    active = {k: v for k, v in all_strategies.items() if k in requested}
    if not active:
        print("[FATAL] No valid strategies")
        return 2

    def get_spread(s):
        # REAL COSTS - from live MT5 tick, not hardcoded table
        # costs.get_real_costs() uses mt5.symbol_info_tick() on connected account
        from costs import get_real_costs
        try:
            c = get_real_costs(s)
            return c["spread_price"]
        except Exception as e:
            print(f"[COSTS] get_real_costs failed for {s}: {e} - ABORT, do not guess")
            raise

    rm = RiskManager(settings.risk)
    rm.config.fixed_risk_amount = args.fixed_risk

    scan_rows: list[ScanRow] = []
    started_at = datetime.now()

    # --- AUTOSAVE FILE SETUP ---
    os.makedirs("reports", exist_ok=True)
    autosave_path = Path(f"reports/scan_{date.today():%Y-%m-%d}.csv")
    autosave_file = open(autosave_path, "w", newline="", encoding="utf-8")
    csv_writer = csv.writer(autosave_file)
    csv_writer.writerow(["symbol", "timeframe", "strategy_id", "trades", "win_rate", "profit_factor", "max_dd", "net_pnl"])

    print(f"\nðŸš€ Started targeted scan at {started_at.strftime('%H:%M:%S')}. Saving to {autosave_path}\n")

    try:
        with gateway.connection() as gw:
            # --- DYNAMIC SYMBOLS: 3 PER ASSET CLASS ---
            print("Analyzing MT5 Market Watch to select 3 symbols per asset class...")
            try:
                all_symbols = gw._mt5.symbols_get()
                visible_symbols = [s for s in all_symbols if s.visible] if all_symbols else []
            except Exception as e:
                print(f"[ERROR] Could not fetch symbols from MT5: {e}")
                visible_symbols = []

            # Group by folder path (Asset Class)
            asset_classes = defaultdict(list)
            for s in visible_symbols:
                category = s.path.split('\\')[0] if s.path else "Other"
                asset_classes[category].append(s.name)

            frozen_syms = {item[0] for item in FROZEN_PORTFOLIO}
            selected_symbols = []

            print("-" * 60)
            for category, syms in asset_classes.items():
                available = [s for s in syms if s not in frozen_syms]
                chosen = available[:3]
                if chosen:
                    print(f"[{category}] -> Selected: {chosen}")
                    selected_symbols.extend(chosen)
            print("-" * 60)
            
            if not selected_symbols:
                print("[WARN] No new symbols found to scan.")
                return 0

            print(f"Total Symbols Selected: {len(selected_symbols)}")
            print(f"Total Combinations: {len(selected_symbols) * len(timeframes) * len(active)}")
            print("-" * 90)

            for symbol in selected_symbols:
                try:
                    specs = gw.symbol_specs(symbol)
                except Exception:
                    continue
                spread = get_spread(symbol)
                print("=" * 90)
                print(f" SYMBOL: {symbol} (Spread: {spread})")
                print("=" * 90)
                for tf in timeframes:
                    print(f"   Fetching {tf.value} data...", end="", flush=True)
                    try:
                        df = gw.get_rates(symbol, tf, count=args.count)
                        print(f" ({len(df)} bars) -> Running {len(active)} strategies...")
                    except Exception as e:
                        print(f" [FAILED: {e}]")
                        continue

                    for sid, s in active.items():
                        try:
                            print(f"      -> {sid:<4}...", end="", flush=True)
                            bt = Backtester(s, rm, initial_balance=10000.0, spread_pips=spread, commission_per_lot_roundtrip=0.0, slippage_ticks=0.0, swap_per_lot_per_night=10.0)
                            res = bt.run(df, symbol, specs, timeframe=tf.value)
                            net = res.final_balance - res.initial_balance
                            wr = (res.winning_trades / res.total_trades * 100) if res.total_trades else 0

                            scan_rows.append(ScanRow(
                                symbol=symbol,
                                timeframe=tf.value,
                                strategy_id=sid,
                                trades=res.total_trades,
                                win_rate=wr,
                                profit_factor=res.profit_factor,
                                max_dd=res.max_drawdown_pct,
                                net_pnl=net,
                            ))

                            # --- SAVE INSTANTLY TO CSV ---
                            csv_writer.writerow([symbol, tf.value, sid, res.total_trades, wr, res.profit_factor, res.max_drawdown_pct, net])
                            autosave_file.flush() # Force write to disk

                            tag = "OK" if net > 0 else "LOSS"
                            print(f" [{tag}] ${net:+,.2f} (N={res.total_trades})")
                        except Exception as e:
                            print(f" [ERR: {e}]")

                    print(f"   --- Finished {tf.value} ---")
    except Exception as exc:
        print(f"\n[MT5 ERROR] {exc}")
    except KeyboardInterrupt:
        print("\n\n[STOPPED] You pressed Ctrl+C. Saving partial results...")
    finally:
        autosave_file.close()

    print("=" * 90)
    print(" SCAN COMPLETE â€” BUILDING FULL REPORT")
    print("=" * 90)

    if not scan_rows:
        print("[WARN] No rows to report.")
        return 0

    _print_and_save_scan_report(scan_rows, started_at)
    return 0


def _print_and_save_scan_report(scan_rows, started_at):
    """Display ALL results (sorted by Net PnL) + save 6 report files."""
    from research.scan_report import build_reports, _fmt_pf

    elapsed = datetime.now() - started_at
    stamp = started_at.strftime("%Y%m%d_%H%M%S")
    out_dir = Path("reports")

    print(f"\n[1/6] Analysing {len(scan_rows)} backtest results...")
    summary = build_reports(scan_rows, out_dir, stamp)

    print(f"[2/6] Total backtests: {summary['total']} "
          f"(no filtering â€” all results kept)\n")

    print("[3/6] ALL COMBOS â€” sorted by Net PnL (top 100):")
    print(f"  {'Rk':>4}  {'Symbol':<10} {'TF':<4} {'Strat':<6} "
          f"{'N':>5}  {'WR%':>6}  {'PF':>6}  {'DD%':>6}  {'Net PnL':>12}")
    print("  " + "-" * 74)
    for i, r in enumerate(summary["all_combos"][:100], 1):
        print(f"  {i:>4}  {r.symbol:<10} {r.timeframe:<4} {r.strategy_id:<6} "
              f"{r.trades:>5}  {r.win_rate:>6.1f}  "
              f"{_fmt_pf(r.profit_factor):>6}  {r.max_dd:>6.2f}  "
              f"${r.net_pnl:>+11,.0f}")
    if len(summary["all_combos"]) > 100:
        print(f"  ... and {len(summary['all_combos']) - 100} more "
              f"(see CSV for full list)")
    print()

    print("[4/6] Symbol ranking (all combos, by total Net PnL):")
    print(f"  {'Rk':>3}  {'Symbol':<10} {'Combos':>7}  {'AvgPF':>6}  "
          f"{'AvgWR%':>7}  {'AvgDD%':>7}  {'Total Net':>12}  {'Best Combo':<16}")
    print("  " + "-" * 88)
    items = sorted(summary["by_symbol"].items(),
                   key=lambda kv: kv[1]["total_net"],
                   reverse=True)
    for rk, (sym, v) in enumerate(items, 1):
        n = v["total_combos"]
        b = v["best"]
        print(f"  {rk:>3}  {sym:<10} {n:>7}  "
              f"{v['sum_pf']/n:>6.2f}  "
              f"{v['sum_wr']/n:>7.1f}  "
              f"{v['sum_dd']/n:>7.2f}  "
              f"${v['total_net']:>+11,.0f}  {b.timeframe} {b.strategy_id:<10}")
    print()

    print("[5/6] Strategy ranking (all combos, by total Net PnL):")
    print(f"  {'Rk':>3}  {'Strategy':<9} {'Combos':>7}  {'AvgPF':>6}  "
          f"{'AvgWR%':>7}  {'AvgDD%':>7}  {'Total Net':>12}  {'Best Combo':<16}")
    print("  " + "-" * 88)
    items = sorted(summary["by_strategy"].items(),
                   key=lambda kv: kv[1]["total_net"],
                   reverse=True)
    for rk, (sid, v) in enumerate(items, 1):
        n = v["total_combos"]
        b = v["best"]
        print(f"  {rk:>3}  {sid:<9} {n:>7}  "
              f"{v['sum_pf']/n:>6.2f}  "
              f"{v['sum_wr']/n:>7.1f}  "
              f"{v['sum_dd']/n:>7.2f}  "
              f"${v['total_net']:>+11,.0f}  {b.symbol} {b.timeframe:<10}")
    print()

    print("[6/6] Best timeframe per strategy (by avg PF across all combos):")
    print(f"  {'Strategy':<9} {'Best TF':<8} {'Combos':>7}  {'AvgPF':>6}  "
          f"{'Total Net':>12}  Best Combo (Symbol/N/DD/Net)")
    print("  " + "-" * 84)
    for sid in sorted(summary["best_tf"].keys()):
        v = summary["best_tf"][sid]
        if v is None:
            print(f"  {sid:<9} {'-':<8} {0:>7}  {'-':>6}  {'-':>12}  (no combos)")
            continue
        b = v["best_combo"]
        print(f"  {sid:<9} {v['timeframe']:<8} {v['combo_count']:>7}  "
              f"{v['avg_pf']:>6.2f}  ${v['total_net']:>+11,.0f}  "
              f"{b.symbol}/N={b.trades}/DD={b.max_dd:.2f}%/Net=${b.net_pnl:+,.0f}")
    print()

    print("=" * 90)
    print(" REPORTS SAVED")
    print("=" * 90)
    for path in summary["files"].values():
        print(f"  {path}")
    print()

    print("=" * 90)
    print(f" SCAN FINISHED in {elapsed}")
    print(f" Total backtests saved: {summary['total']}  (no filter â€” all kept)")
    print("=" * 90)


# --------------------------------------------------------------------------- #
# OOS Validation
# --------------------------------------------------------------------------- #

def cmd_validate(args):
    from market_data.mt5_gateway import MT5Gateway
    from risk_management.engine import RiskManager
    from research.validation import PortfolioValidator
    import os

    settings, _, _ = _load()
    gateway = MT5Gateway(settings.mt5)
    rm = RiskManager(settings.risk)
    rm.config.fixed_risk_amount = args.fixed_risk
    validator = PortfolioValidator(gateway, rm)

    print(f"\nOOS VALIDATION")
    print(f"In-sample skipped: {args.in_sample} recent candles")
    print(f"OOS window: {args.oos} older candles")
    print(f"Risk: ${args.fixed_risk}")
    print(f"Trailing lock: {'ON' if args.trailing else 'OFF'}\n")

    results = validator.validate_all(
        oos_count=args.oos, in_sample_count=args.in_sample,
        use_trailing_lock=args.trailing,
    )
    passed = [r for r in results if r.passed]

    print("=" * 105)
    print(f" RESULT: {len(passed)}/{len(results)} combos passed OOS")
    print("=" * 105)
    print(f"{'Sym':<10} {'TF':<4} {'S':<4} {'N':<5} {'PF':<6} "
          f"{'DD%':<6} {'P&L':<13} {'T/day':<7} Verdict")
    print("-" * 105)
    for r in sorted(results, key=lambda x: (not x.passed, -x.oos_pf)):
        tag = "PASS" if r.passed else "FAIL"
        print(f"[{tag}] {r.symbol:<9} {r.timeframe:<3} {r.strategy_id:<3} "
              f"{r.oos_trades:<4} {r.oos_pf:<5.2f} {r.oos_dd:<5.1f} "
              f"${r.oos_net_profit:>+11,.0f} {r.trades_per_day:<6.2f} {r.reason}")

    print("\n" + "=" * 105)
    print(f" DEPLOYABLE PORTFOLIO: {len(passed)} combos")
    total_tpd = sum(r.trades_per_day for r in passed)
    print(f" Expected portfolio frequency: ~{total_tpd:.1f} trades/day")
    print("=" * 105)

    os.makedirs("reports", exist_ok=True)
    report_path = ("reports/oos_validation_trailing.json" if args.trailing
                   else "reports/oos_validation.json")
    validator.save_report(results, report_path)
    print(f"\nReport: {report_path}")
    return 0


# --------------------------------------------------------------------------- #
# Live signal engine
# --------------------------------------------------------------------------- #

def cmd_live(args):
    from execution.live_engine import LiveEngine
    from research.validation import FROZEN_PORTFOLIO

    settings, db, _ = _load()

    engine = LiveEngine(
        settings=settings,
        db=db,
        portfolio=FROZEN_PORTFOLIO,
        poll_seconds=args.poll,
        dry_run=args.dry_run,
    )

    mode = "DRY RUN (no chart arrows)" if args.dry_run else "FULL (arrows on MT5)"
    print(f"\nLIVE SIGNAL ENGINE")
    print(f"Mode: {mode}")
    print(f"Poll: {args.poll}s | Combos: {len(FROZEN_PORTFOLIO)}")
    if not args.dry_run:
        print(f"NOTE: MT5 Python API has no chart manipulation.")
        print(f"      Signals log to console + DB. Chart arrows need MQL5 EA.")
    print(f"\nPress Ctrl+C to stop.\n")

    try:
        engine.start()
    except KeyboardInterrupt:
        engine.stop()
        print("\nEngine stopped.")
    return 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main():
    parser = argparse.ArgumentParser(prog="godswill")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor").set_defaults(func=cmd_doctor)
    sub.add_parser("discover").set_defaults(func=cmd_discover)
    sub.add_parser("version").set_defaults(func=cmd_version)
    sub.add_parser("run").set_defaults(func=cmd_run)

    # data
    p = sub.add_parser("data")
    p.add_argument("--symbol", default="EURUSD")
    p.add_argument("--timeframe", default="H1", choices=[t.value for t in Timeframe])
    p.add_argument("--count", type=int, default=1000)
    p.add_argument("--suffix", default="")
    p.add_argument("--prefix", default="")
    p.set_defaults(func=cmd_data)

    # specs
    p = sub.add_parser("specs")
    p.add_argument("--symbol", required=True)
    p.add_argument("--suffix", default="")
    p.add_argument("--prefix", default="")
    p.set_defaults(func=cmd_specs)

    # symbols
    p = sub.add_parser("symbols")
    p.add_argument("--pattern", default="")
    p.add_argument("--limit", type=int, default=200)
    p.set_defaults(func=cmd_symbols)

    # backtest
    p = sub.add_parser("backtest")
    p.add_argument("--strategy", default="S05")
    p.add_argument("--symbol", default="XAUUSD")
    p.add_argument("--timeframe", default="H1")
    p.add_argument("--count", type=int, default=50000)
    p.add_argument("--balance", type=float, default=10000.0)
    p.add_argument("--spread", type=float, default=0.0)
    p.add_argument("--fixed-risk", type=float, default=0.0)
    p.set_defaults(func=cmd_backtest)

    # scan-all (UPDATED DEFAULT STRATEGIES TO S100)
    p = sub.add_parser("scan-all")
    p.add_argument("--strategies", default="S01,S02,S03,S04,S05,S06,S07,S08,S09,S10,S11,S12,S13,S14,S15,S16,S17,S18,S19,S20,S21,S22,S23,S24,S25,S26,S27,S28,S29,S30,S31,S32,S33,S34,S35,S36,S37,S38,S39,S40,S41,S42,S43,S44,S45,S46,S47,S48,S49,S50,S51,S52,S53,S54,S55,S56,S57,S58,S59,S60,S61,S62,S63,S64,S65,S66,S67,S68,S69,S70,S71,S72,S73,S74,S75,S76,S77,S78,S79,S80,S81,S82,S83,S84,S85,S86,S87,S88,S89,S90,S91,S92,S93,S94,S95,S96,S97,S98,S99,S100")
    p.add_argument("--count", type=int, default=50000)
    p.add_argument("--fixed-risk", type=float, default=100.0)
    p.set_defaults(func=cmd_scan_all)

    # validate
    p = sub.add_parser("validate")
    p.add_argument("--oos", type=int, default=2000)
    p.add_argument("--in-sample", type=int, default=1000)
    p.add_argument("--fixed-risk", type=float, default=100.0)
    p.add_argument("--trailing", action="store_true",
                   help="enable adaptive trailing lock in backtest")
    p.set_defaults(func=cmd_validate)

    # live
    p = sub.add_parser("live")
    p.add_argument("--poll", type=int, default=60,
                   help="seconds between market polls")
    p.add_argument("--dry-run", action="store_true",
                   help="run without annotating MT5 charts (DB + logs only)")
    p.set_defaults(func=cmd_live)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
