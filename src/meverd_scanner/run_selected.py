"""Sequential manual coordinator for selected public-data exchange scans."""
from __future__ import annotations
import importlib, json, os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "reports"
EXCHANGES = {
    "kifpool": ("Kifpool", "kifpool_spot"),
    "bit24": ("Bit24", "bit24_spot"),
    "bitpin": ("Bitpin", "bitpin_spot"),
    "nobitex": ("Nobitex", "nobitex_spot"),
    "ompfinex": ("OMPFinex", "ompfinex_spot"),
    "tabdeal": ("Tabdeal", "tabdeal_spot"),
    "wallex": ("Wallex", "wallex_spot"),
}

def latest_report(label: str, not_before_ns: int | None = None):
    files = list(REPORTS.glob(f"MEVERD_{label}_Spot_Full_Universe_Scan_*.xlsx"))
    if not_before_ns is not None:
        files = [p for p in files if p.stat().st_mtime_ns >= not_before_ns]
    files.sort(key=lambda p: p.stat().st_mtime_ns)
    return files[-1] if files else None

def collect_rows(reports, sheet_name):
    headers, records = [], []
    for label, path, _summary in reports:
        if not path or not path.exists():
            continue
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            if sheet_name not in wb.sheetnames:
                continue
            rows = wb[sheet_name].iter_rows(values_only=True)
            cols = list(next(rows, ()) or ())
            for col in cols:
                if col not in headers:
                    headers.append(col)
            for row in rows:
                if row and any(v is not None for v in row):
                    records.append((label, dict(zip(cols, row))))
        finally:
            wb.close()
    return headers, records

def style(ws):
    if ws.max_row < 1:
        return
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="243B53")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[1].height = 30
    for col in ws.columns:
        letter = get_column_letter(col[0].column)
        ws.column_dimensions[letter].width = min(42, max(12, max(
            (len(str(c.value)) if c.value is not None else 0) for c in col[:250]) + 2))

def run() -> dict[str, Any]:
    selected = [x.strip().lower() for x in os.environ.get("GHQ_EXCHANGES", "").split(",") if x.strip()]
    unknown = sorted(set(selected) - set(EXCHANGES))
    if unknown:
        raise ValueError(f"Unknown exchanges: {unknown}")
    if not selected:
        raise ValueError("Select at least one exchange in the Actions workflow inputs.")
    direction = os.environ.get("GHQ_DIRECTION", "BUY").strip().upper()
    if direction not in {"BUY", "SELL", "BOTH"}:
        raise ValueError("GHQ_DIRECTION must be BUY, SELL, or BOTH")
    os.environ["GHQ_DIRECTION"] = direction
    REPORTS.mkdir(parents=True, exist_ok=True)
    reports, status_rows = [], []
    for key in selected:
        label, module_name = EXCHANGES[key]
        print(json.dumps({"stage":"exchange_started","exchange":label,
                          "direction_filter":direction,"read_only":True}), flush=True)
        scan_started_ns = __import__("time").time_ns()
        summary, error, state = {}, "", "SUCCESS"
        try:
            module = importlib.import_module(f"meverd_scanner.exchanges.{module_name}")
            summary = module.run() or {}
            error_count = int(summary.get("errors", 0) or 0)
            not_processed = int(summary.get("not_processed", summary.get("pairs_not_yet_analyzed", 0)) or 0)
            analyzed_count = int(summary.get("analyzed", summary.get("pairs_analyzed", 0)) or 0)
            if error_count or not_processed or analyzed_count == 0:
                state = "PARTIAL"
        except Exception as exc:
            state, error = "PARTIAL_OR_FAILED", f"{type(exc).__name__}: {exc}"
            print(json.dumps({"stage":"exchange_error","exchange":label,"error":error}), flush=True)
        # Only collect a workbook produced or modified by this invocation.
        # A failed adapter must never silently contribute a stale workbook.
        report = latest_report(label, not_before_ns=scan_started_ns)
        reports.append((label, report, summary))
        discovered = next((summary[k] for k in ("all_markets_returned","all_spot_markets",
            "all_exchange_markets","all_market_pairs_returned","markets_discovered") if k in summary), "")
        processed = next((summary[k] for k in ("processed","pairs_selected_for_scan",
            "markets_scanned","active_spot_pairs","open_market_pairs","listed_pairs_selected") if k in summary), "")
        analyzed = summary.get("analyzed", summary.get("pairs_analyzed", ""))
        status_rows.append([label,state,discovered,processed,analyzed,
            summary.get("qualified_signal_rows",""),summary.get("errors",""),
            str(report.relative_to(ROOT)) if report else "",error])
        print(json.dumps({"stage":"exchange_finished","exchange":label,"status":state,
            "report":str(report) if report else "","summary":summary},ensure_ascii=False,default=str),flush=True)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    output = REPORTS / f"MEVERD_Gold_High_Quality_Aggregated_{stamp}.xlsx"
    wb = Workbook()
    summary_ws = wb.active
    summary_ws.title = "Run_Summary"
    summary_ws.append(["Metric","Value"])
    for row in [
        ["strategy","Gold High Quality EMA21/50/200 + RSI14 + MACD12/26/9 + ADX14 + body >= 0.45"],
        ["direction_filter",direction],["timeframe","1d"],["target_closed_candles",5000],
        ["minimum_closed_candles",300],["win_rate_basis","WR_TRADED"],
        ["win_rate_threshold_percent",40],["freshness_closed_candles",2],
        ["last_n_closed_signals_per_category",100],
        ["SL","1.5 x ATR(14), anchored to signal candle close"],
        ["TP","3.0 x ATR(14), anchored to signal candle close"],
        ["entry","Next candle OPEN"],["one_trade_at_a_time",True],
        ["same_candle_SL_TP_collision","SL first"],["fees_spread_slippage_included",False],
        ["read_only_public_market_data",True],["private_endpoints_used",False],
        ["orders_placed",False],["selected_exchanges",", ".join(EXCHANGES[x][0] for x in selected)]
    ]:
        summary_ws.append(row)
    status_ws = wb.create_sheet("Exchange_Status")
    status_ws.append(["Source_Exchange","Status","Markets_Discovered","Markets_Processed",
                      "Analyzed","Qualified_Signals","Errors","Report_File","Error"])
    for row in status_rows:
        status_ws.append(row)

    for sheet_name in ("Qualified_Signals","Recent_Signals"):
        headers, records = collect_rows(reports, sheet_name)
        ws = wb.create_sheet("Confirmed_Signals" if sheet_name == "Qualified_Signals" else "Recent_Signals")
        ws.append(["Source_Exchange",*headers])
        for label, record in records:
            ws.append([label,*[record.get(h) for h in headers]])
        if not records:
            ws.append(["","No rows produced"])
        if sheet_name == "Qualified_Signals":
            confirmed_count = len(records)
        else:
            recent_count = len(records)
    summary_ws.append(["confirmed_signal_rows",confirmed_count])
    summary_ws.append(["recent_signal_rows",recent_count])
    summary_ws.append(["aggregate_report",str(output.relative_to(ROOT))])
    for ws in wb.worksheets:
        style(ws)
    wb.save(output)
    result = {"aggregate_workbook":str(output.relative_to(ROOT)),
        "exchanges_selected":len(selected),
        "exchanges_successful":sum(r[1]=="SUCCESS" for r in status_rows),
        "exchanges_partial_or_failed":sum(r[1]!="SUCCESS" for r in status_rows),
        "confirmed_signal_rows":confirmed_count,"recent_signal_rows":recent_count,
        "read_only":True,"orders_placed":False}
    print(json.dumps({"stage":"aggregate_complete",**result},ensure_ascii=False,indent=2),flush=True)
    return result

if __name__ == "__main__":
    run()
