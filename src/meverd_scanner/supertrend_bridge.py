"""Backward-compatible import alias; strategy implementation lives in gold_strategy.py."""
from .gold_strategy import Candle, analyze_symbol, _resolve, _indicators
__all__ = ["Candle", "analyze_symbol"]
