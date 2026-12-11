"""Generate summary and ranking reports from scan-all results.

NO filtering — every result is kept. Sorted by Net PnL for readability.
"""
from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path


def _fmt_pf(pf: float) -> str:
    if math.isinf(pf):
        return "inf"
    if math.isnan(pf):
        return "NaN"
    return f"{pf:.2f}"


def _pf_for_avg(pf: float) -> float:
    if math.isinf(pf) or math.isnan(pf) or pf > 10.0:
        return 10.0
    return pf


@dataclass
class ScanRow:
    symbol: str
    timeframe: str
    strategy_id: str
    trades: int
    win_rate: float
    profit_factor: float
    max_dd: float
    net_pnl: float


def build_reports(rows: list[ScanRow], out_dir: Path, stamp: str) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)

    ordered = sorted(rows, key=lambda r: r.net_pnl, reverse=True)

    # ---- aggregate by symbol (ALL combos) ----
    by_symbol = defaultdict(lambda: {
        "total_combos": 0, "total_net": 0.0,
        "sum_pf": 0.0, "sum_wr": 0.0,
        "sum_dd": 0.0, "best": None,
    })
    for r in rows:
        b = by_symbol[r.symbol]
        b["total_combos"] += 1
        b["total_net"] += r.net_pnl
        b["sum_pf"] += _pf_for_avg(r.profit_factor)
        b["sum_wr"] += r.win_rate
        b["sum_dd"] += r.max_dd
        if b["best"] is None or r.net_pnl > b["best"].net_pnl:
            b["best"] = r

    # ---- aggregate by strategy (ALL combos) ----
    by_strategy = defaultdict(lambda: {
        "total_combos": 0, "total_net": 0.0,
        "sum_pf": 0.0, "sum_wr": 0.0,
        "sum_dd": 0.0, "best": None,
    })
    for r in rows:
        b = by_strategy[r.strategy_id]
        b["total_combos"] += 1
        b["total_net"] += r.net_pnl
        b["sum_pf"] += _pf_for_avg(r.profit_factor)
        b["sum_wr"] += r.win_rate
        b["sum_dd"] += r.max_dd
        if b["best"] is None or r.net_pnl > b["best"].net_pnl:
            b["best"] = r

    # ---- best TF per strategy (by avg PF across all combos) ----
    best_tf: dict = {}
    for sid in by_strategy:
        strategy_rows = [r for r in rows if r.strategy_id == sid]
        if not strategy_rows:
            best_tf[sid] = None
            continue
        tf_groups = defaultdict(list)
        for r in strategy_rows:
            tf_groups[r.timeframe].append(r)
        ranked = []
        for tf, group in tf_groups.items():
            avg_pf = sum(_pf_for_avg(r.profit_factor) for r in group) / len(group)
            tot_net = sum(r.net_pnl for r in group)
            ranked.append((avg_pf, tot_net, tf, group))
        ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)
        best_avg_pf, best_tot_net, best_tf_name, best_group = ranked[0]
        best_combo = max(best_group, key=lambda r: r.net_pnl)
        best_tf[sid] = {
            "timeframe": best_tf_name,
            "combo_count": len(best_group),
            "avg_pf": best_avg_pf,
            "total_net": best_tot_net,
            "best_combo": best_combo,
        }

    # ---- write files ----
    files = {}

    p = out_dir / f"scan_{stamp}_all_combos.csv"
    _csv_all(p, ordered); files["all_combos_csv"] = p

    p = out_dir / f"scan_{stamp}_by_symbol.csv"
    _csv_bucket(p, by_symbol, "symbol", True); files["by_symbol_csv"] = p

    p = out_dir / f"scan_{stamp}_by_strategy.csv"
    _csv_bucket(p, by_strategy, "strategy", False); files["by_strategy_csv"] = p

    p = out_dir / f"scan_{stamp}_best_tf_per_strategy.csv"
    _csv_best_tf(p, best_tf); files["best_tf_csv"] = p

    p = out_dir / f"scan_{stamp}_summary.json"
    payload = {
        "generated_at": datetime.now().isoformat(),
        "total_backtests": len(rows),
        "all_combos": [asdict(r) for r in ordered],
        "by_symbol": {
            k: {
                "total_combos": v["total_combos"],
                "avg_pf": v["sum_pf"] / v["total_combos"],
                "avg_wr": v["sum_wr"] / v["total_combos"],
                "avg_dd": v["sum_dd"] / v["total_combos"],
                "total_net": v["total_net"],
                "best": asdict(v["best"]) if v["best"] else None,
            } for k, v in by_symbol.items()
        },
        "by_strategy": {
            k: {
                "total_combos": v["total_combos"],
                "avg_pf": v["sum_pf"] / v["total_combos"],
                "avg_wr": v["sum_wr"] / v["total_combos"],
                "avg_dd": v["sum_dd"] / v["total_combos"],
                "total_net": v["total_net"],
                "best": asdict(v["best"]) if v["best"] else None,
            } for k, v in by_strategy.items()
        },
        "best_tf_per_strategy": {
            k: (
                {
                    "timeframe": v["timeframe"],
                    "combo_count": v["combo_count"],
                    "avg_pf": v["avg_pf"],
                    "total_net": v["total_net"],
                    "best_combo": asdict(v["best_combo"]),
                } if v else None
            ) for k, v in best_tf.items()
        },
    }
    p.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    files["summary_json"] = p

    p = out_dir / f"scan_{stamp}_summary.md"
    _md(p, ordered, by_symbol, by_strategy, best_tf)
    files["summary_md"] = p

    return {
        "files": {k: str(v) for k, v in files.items()},
        "total": len(rows),
        "all_combos": ordered,
        "by_symbol": by_symbol,
        "by_strategy": by_strategy,
        "best_tf": best_tf,
    }


# ---------------------------------------------------------------------------
# File writers
# ---------------------------------------------------------------------------

def _csv_all(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["rank", "symbol", "timeframe", "strategy", "trades",
                    "win_rate_pct", "profit_factor", "max_dd_pct", "net_pnl"])
        for i, r in enumerate(rows, 1):
            w.writerow([i, r.symbol, r.timeframe, r.strategy_id, r.trades,
                        f"{r.win_rate:.2f}", _fmt_pf(r.profit_factor),
                        f"{r.max_dd:.2f}", f"{r.net_pnl:.2f}"])


def _csv_bucket(path, bucket, key_name, is_symbol: bool):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([key_name, "total_combos", "avg_pf", "avg_wr",
                    "avg_dd", "total_net", "best_combo", "best_net"])
        items = sorted(bucket.items(),
                       key=lambda kv: kv[1]["total_net"],
                       reverse=True)
        for k, v in items:
            b = v["best"]
            n = v["total_combos"]
            label = (f"{b.timeframe} {b.strategy_id}"
                     if is_symbol else f"{b.symbol} {b.timeframe}")
            w.writerow([k, n,
                        f"{v['sum_pf']/n:.2f}",
                        f"{v['sum_wr']/n:.2f}",
                        f"{v['sum_dd']/n:.2f}",
                        f"{v['total_net']:.2f}",
                        label,
                        f"{b.net_pnl:.2f}"])


def _csv_best_tf(path, best_tf):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["strategy", "best_tf", "combos_on_tf", "avg_pf", "total_net",
                    "best_symbol", "best_trades", "best_wr", "best_pf",
                    "best_dd", "best_net"])
        for sid in sorted(best_tf.keys()):
            v = best_tf[sid]
            if v is None:
                w.writerow([sid, "", 0, 0, 0, "", 0, 0, 0, 0, 0])
                continue
            b = v["best_combo"]
            w.writerow([sid, v["timeframe"], v["combo_count"],
                        f"{v['avg_pf']:.2f}", f"{v['total_net']:.2f}",
                        b.symbol, b.trades, f"{b.win_rate:.2f}",
                        _fmt_pf(b.profit_factor), f"{b.max_dd:.2f}",
                        f"{b.net_pnl:.2f}"])


def _md(path, ordered, by_symbol, by_strategy, best_tf):
    L = []
    L.append("# Scan Report — All Results\n")
    L.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  ")
    L.append(f"Total backtests: **{len(ordered)}**  ")
    L.append(f"Sorted by Net PnL (descending). No filtering applied.\n")

    L.append("## All combos (sorted by Net PnL)\n")
    L.append("| Rank | Symbol | TF | Strategy | N | WR% | PF | DD% | Net PnL |")
    L.append("|---:|:---|---:|:---|---:|---:|---:|---:|---:|")
    for i, r in enumerate(ordered, 1):
        L.append(f"| {i} | {r.symbol} | {r.timeframe} | {r.strategy_id} | "
                 f"{r.trades} | {r.win_rate:.1f} | {_fmt_pf(r.profit_factor)} | "
                 f"{r.max_dd:.2f} | ${r.net_pnl:+,.0f} |")
    L.append("")

    L.append("## Symbol ranking (by total Net PnL)\n")
    L.append("| Rank | Symbol | Combos | Avg PF | Avg WR% | Avg DD% | Total Net | Best Combo |")
    L.append("|---:|:---|---:|---:|---:|---:|---:|:---|")
    items = sorted(by_symbol.items(), key=lambda kv: kv[1]["total_net"], reverse=True)
    for rk, (sym, v) in enumerate(items, 1):
        n = v["total_combos"]
        b = v["best"]
        L.append(f"| {rk} | {sym} | {n} | "
                 f"{v['sum_pf']/n:.2f} | {v['sum_wr']/n:.1f} | "
                 f"{v['sum_dd']/n:.2f} | "
                 f"${v['total_net']:+,.0f} | {b.timeframe} {b.strategy_id} |")
    L.append("")

    L.append("## Strategy ranking (by total Net PnL)\n")
    L.append("| Rank | Strategy | Combos | Avg PF | Avg WR% | Avg DD% | Total Net | Best Combo |")
    L.append("|---:|:---|---:|---:|---:|---:|---:|:---|")
    items = sorted(by_strategy.items(), key=lambda kv: kv[1]["total_net"], reverse=True)
    for rk, (sid, v) in enumerate(items, 1):
        n = v["total_combos"]
        b = v["best"]
        L.append(f"| {rk} | {sid} | {n} | "
                 f"{v['sum_pf']/n:.2f} | {v['sum_wr']/n:.1f} | "
                 f"{v['sum_dd']/n:.2f} | "
                 f"${v['total_net']:+,.0f} | {b.symbol} {b.timeframe} |")
    L.append("")

    L.append("## Best timeframe per strategy (by avg PF across all combos)\n")
    L.append("| Strategy | Best TF | Combos on TF | Avg PF | Total Net | Best Combo |")
    L.append("|:---|:---|---:|---:|---:|:---|")
    for sid in sorted(best_tf.keys()):
        v = best_tf[sid]
        if v is None:
            L.append(f"| {sid} | — | 0 | — | — | — |")
            continue
        b = v["best_combo"]
        L.append(f"| {sid} | {v['timeframe']} | {v['combo_count']} | "
                 f"{v['avg_pf']:.2f} | ${v['total_net']:+,.0f} | "
                 f"{b.symbol} N={b.trades} DD={b.max_dd:.2f}% "
                 f"Net=${b.net_pnl:+,.0f} |")
    L.append("")

    path.write_text("\n".join(L), encoding="utf-8")