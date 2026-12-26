"""Gold High Quality strategy port. Pure Python; public-data read-only; no order APIs."""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
import os
from typing import Any


@dataclass(frozen=True)
class Candle:
    open_time: int
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    close_time: int = 0


def _ema(values: list[float], period: int) -> list[float]:
    out = [float("nan")] * len(values)
    if period < 1 or len(values) < period:
        return out
    alpha = 2.0 / (period + 1.0)
    start = None
    for candidate in range(0, len(values) - period + 1):
        if all(isfinite(values[j]) for j in range(candidate, candidate + period)):
            start = candidate
            break
    if start is None:
        return out
    seed_index = start + period - 1
    seed = sum(values[start:seed_index + 1]) / period
    out[seed_index] = seed
    prev = seed
    for i in range(seed_index + 1, len(values)):
        if not isfinite(values[i]):
            continue
        prev = alpha * values[i] + (1.0 - alpha) * prev
        out[i] = prev
    return out


def _wilder(values: list[float], period: int) -> list[float]:
    out = [float("nan")] * len(values)
    if period < 1 or len(values) <= period:
        return out
    seed = sum(values[1:period + 1]) / period
    out[period] = seed
    prev = seed
    for i in range(period + 1, len(values)):
        prev = (prev * (period - 1) + values[i]) / period
        out[i] = prev
    return out


def _indicators(candles: list[Candle], ema_fast: int, ema_slow: int,
                ema_trend: int, rsi_period: int, macd_fast: int,
                macd_slow: int, macd_signal: int, adx_period: int,
                atr_period: int):
    closes = [c.close for c in candles]
    highs = [c.high for c in candles]
    lows = [c.low for c in candles]
    ef, es, et = (_ema(closes, p) for p in (ema_fast, ema_slow, ema_trend))
    macd_fast_line, macd_slow_line = _ema(closes, macd_fast), _ema(closes, macd_slow)
    macd = [a - b if isfinite(a) and isfinite(b) else float("nan")
            for a, b in zip(macd_fast_line, macd_slow_line)]
    # MT5 iMACD signal buffer is an EMA of the MACD main line.
    macd_sig = _ema(macd, macd_signal)
    gains = [0.0] * len(candles)
    losses = [0.0] * len(candles)
    tr = [0.0] * len(candles)
    plus_dm = [0.0] * len(candles)
    minus_dm = [0.0] * len(candles)
    for i in range(1, len(candles)):
        change = closes[i] - closes[i - 1]
        gains[i] = max(change, 0.0)
        losses[i] = max(-change, 0.0)
        tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]),
                    abs(lows[i] - closes[i - 1]))
        up, down = highs[i] - highs[i - 1], lows[i - 1] - lows[i]
        plus_dm[i] = up if up > down and up > 0 else 0.0
        minus_dm[i] = down if down > up and down > 0 else 0.0
    avg_gain, avg_loss = _wilder(gains, rsi_period), _wilder(losses, rsi_period)
    rsi = [float("nan")] * len(candles)
    for i, (g, l) in enumerate(zip(avg_gain, avg_loss)):
        if isfinite(g) and isfinite(l):
            rsi[i] = 100.0 if l == 0 else (0.0 if g == 0 else 100.0 - 100.0 / (1.0 + g / l))
    atr = _wilder(tr, atr_period)
    sm_tr = _wilder(tr, adx_period)
    sm_plus, sm_minus = _wilder(plus_dm, adx_period), _wilder(minus_dm, adx_period)
    dx = [float("nan")] * len(candles)
    for i in range(len(candles)):
        if isfinite(sm_tr[i]) and sm_tr[i] > 0 and isfinite(sm_plus[i]) and isfinite(sm_minus[i]):
            pdi, mdi = 100.0 * sm_plus[i] / sm_tr[i], 100.0 * sm_minus[i] / sm_tr[i]
            denom = pdi + mdi
            dx[i] = 0.0 if denom == 0 else 100.0 * abs(pdi - mdi) / denom
    # ADX Wilder smoothing begins after the first complete DX window.
    adx = [float("nan")] * len(candles)
    valid = [i for i, x in enumerate(dx) if isfinite(x)]
    if len(valid) >= adx_period:
        first = valid[adx_period - 1]
        adx[first] = sum(dx[i] for i in valid[:adx_period]) / adx_period
        prev = adx[first]
        for i in range(first + 1, len(dx)):
            if isfinite(dx[i]):
                prev = (prev * (adx_period - 1) + dx[i]) / adx_period
                adx[i] = prev
    return ef, es, et, rsi, macd, macd_sig, adx, atr


def _resolve(entry_idx: int, direction: int, sl: float, tp: float,
             candles: list[Candle]) -> tuple[int, int]:
    # Only fully closed candles are evaluated; same-candle collision resolves SL first.
    end = len(candles) - 2
    for j in range(entry_idx + 1, end + 1):
        c = candles[j]
        hit_sl = c.low <= sl if direction > 0 else c.high >= sl
        hit_tp = c.high >= tp if direction > 0 else c.low <= tp
        if hit_sl:
            return -1, j
        if hit_tp:
            return 1, j
    return 0, -1


def analyze_symbol(symbol: str, candles: list[Candle], min_wr: float = 40.0,
                   stats_n: int = 100, fresh_bars: int = 2,
                   direction: str | None = None, one_trade: bool = True,
                   min_bars_between: int = 5) -> dict[str, Any]:
    """Mirror the supplied MQL5 signal, entry, sequencing, resolution and WR rules."""
    if len(candles) < 300:
        raise ValueError(f"{symbol}: requires at least 300 bars including current reference bar")
    if stats_n < 1:
        raise ValueError("stats_n must be >= 1")
    direction = (direction or os.environ.get("GHQ_DIRECTION", "BUY")).strip().upper()
    if direction not in {"BOTH", "BUY", "SELL"}:
        raise ValueError("direction must be BOTH, BUY, or SELL")
    for c in candles:
        vals = (c.open, c.high, c.low, c.close)
        if not all(isfinite(x) and x > 0 for x in vals) or c.high < max(c.open, c.close, c.low) or c.low > min(c.open, c.close, c.high):
            raise ValueError(f"{symbol}: invalid OHLC candle")
    ef, es, et, rsi, macd, macd_sig, adx, atr = _indicators(
        candles, 21, 50, 200, 14, 12, 26, 9, 14, 14)
    last = len(candles) - 2  # last closed candle; final candle is current/entry reference
    first = max(200, 26 + 9, 14, 50) + 2
    if first > last:
        raise ValueError(f"{symbol}: insufficient closed history for indicator warmup")

    signals: list[dict[str, Any]] = []
    last_signal_index = -1_000_000
    busy_end = -1
    latest_by_side: dict[str, dict[str, Any]] = {}
    all_by_side = {"BUY": [], "SELL": []}
    traded_by_side = {"BUY": [], "SELL": []}

    for i in range(first, last + 1):
        a = atr[i]
        if not isfinite(a) or a <= 0 or candles[i].high <= candles[i].low:
            continue
        c = candles[i]
        body_pct = abs(c.close - c.open) / (c.high - c.low)
        buy = (ef[i] > es[i] and c.close > es[i] and c.close > et[i]
               and macd[i] > macd_sig[i] and macd[i] - macd_sig[i] > 0
               and 40.0 < rsi[i] < 70.0 and adx[i] > 15.0
               and body_pct >= 0.45 and c.close > c.open)
        sell = (ef[i] < es[i] and c.close < es[i] and c.close < et[i]
                and macd[i] < macd_sig[i] and macd[i] - macd_sig[i] < 0
                and 30.0 < rsi[i] < 60.0 and adx[i] > 15.0
                and body_pct >= 0.45 and c.close < c.open)
        if not buy and not sell:
            continue
        direction_i = 1 if buy else -1
        if i - last_signal_index <= min_bars_between:
            continue
        last_signal_index = i  # shared BUY/SELL spacing, before direction filter
        side = "BUY" if direction_i > 0 else "SELL"
        if direction != "BOTH" and side != direction:
            continue
        entry_idx = i + 1
        if entry_idx >= len(candles):
            continue
        entry = candles[entry_idx].open
        risk, reward = 1.5 * a, 3.0 * a
        if risk <= 0 or reward <= 0:
            continue
        # SL/TP are anchored to the signal candle close, not entry price.
        sl = c.close - risk if direction_i > 0 else c.close + risk
        tp = c.close + reward if direction_i > 0 else c.close - reward
        outcome, end_idx = _resolve(entry_idx, direction_i, sl, tp, candles)
        taken = (not one_trade) or entry_idx > busy_end
        if taken and one_trade:
            busy_end = (10**12 if outcome == 0 else end_idx)
        item = {
            "category": f"Gold High Quality {side.title()}",
            "direction": side,
            "signal_index": i,
            "signal_time": c.open_time,
            "bars_ago": last - i,
            "entry_time": candles[entry_idx].open_time,
            "entry": entry, "stop_loss": sl, "take_profit": tp,
            "result": outcome, "traded": bool(taken), "rr": 2.0,
            "outcome": "win" if outcome > 0 else ("loss" if outcome < 0 else "open"),
        }
        signals.append(item)
        all_by_side[side].append(item)
        if taken:
            traded_by_side[side].append(item)
            latest_by_side[side] = item

    def stats(items: list[dict[str, Any]]) -> dict[str, Any]:
        closed_items = [x for x in items if x["result"] != 0]
        if stats_n:
            closed_items = closed_items[-stats_n:]
        wins = sum(x["result"] > 0 for x in closed_items)
        losses = sum(x["result"] < 0 for x in closed_items)
        opened = sum(x["result"] == 0 for x in items)
        closed = wins + losses
        gross_r = 2.0 * wins
        net_r = gross_r - losses
        return {"closed": closed, "wins": wins, "losses": losses, "open": opened,
                "invalid": 0, "win_rate": (100.0 * wins / closed) if closed else None,
                "gross_r": gross_r, "net_r": net_r,
                "profit_factor": (gross_r / losses) if losses else ("inf" if gross_r else None)}

    categories = []
    for side in ("BUY", "SELL"):
        all_stats = stats(all_by_side[side])
        traded_stats = stats(traded_by_side[side])
        latest = latest_by_side.get(side)
        latest_obj = None
        if latest:
            state = ("ENTER" if latest["signal_index"] == last else "OPEN") if latest["result"] == 0 else ("TP" if latest["result"] > 0 else "SL")
            latest_obj = {**latest, "state": state}
        selected_stats = traded_stats
        qualified = bool(latest_obj and latest_obj["bars_ago"] <= fresh_bars
                         and selected_stats["closed"] > 0
                         and selected_stats["win_rate"] is not None
                         and selected_stats["win_rate"] >= min_wr)
        categories.append({
            "category_index": 0 if side == "BUY" else 1,
            "category": f"Gold High Quality {side.title()}",
            "short_name": f"GHQ-{side}", "direction": side,
            "all_stats": all_stats, "traded_stats": traded_stats,
            "latest_traded_signal": latest_obj, "qualified": qualified,
        })
    return {
        "symbol": symbol, "data_status": "ANALYZED",
        "closed_bars": last + 1, "closed_bars_available": last + 1,
        "closed_bars_used": last + 1, "current_bar_available": True,
        "total_signal_events": len(signals),
        "qualified_count": sum(x["qualified"] for x in categories),
        "categories": categories, "signals": signals,
        "strategy": "Gold High Quality EMA21/50/200 + RSI14 + MACD12/26/9 + ADX14 + body>=0.45; ATR14 SL1.5 TP3",
        "execution_model": "next candle open; SL/TP anchored to signal close; same-candle collision SL first",
        "fees_spread_slippage_included": False,
    }
