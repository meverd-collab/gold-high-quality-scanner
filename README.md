# MEVERD Gold High Quality Scanner

Read-only multi-exchange scanner porting the signal and hypothetical trade-resolution logic of `Gold_HighQuality_Trader_Scanner.mq5`.

## Exchanges
Kifpool, Bit24, Bitpin, Nobitex, OMPFinex, Tabdeal and Wallex. Binance is excluded. Each adapter discovers and scans its own exchange market universe.

## Strategy defaults
- EMA 21 / 50 / 200
- RSI 14: BUY 40–70; SELL 30–60 (strict bounds)
- MACD 12 / 26 / 9
- ADX 14 > 15
- Candle body / range >= 0.45
- ATR 14; SL = 1.5 ATR and TP = 3 ATR, anchored to signal candle close
- Entry at the next candle OPEN
- Minimum 5-bar shared spacing between BUY and SELL signals
- One hypothetical trade at a time
- Direction filter defaults to BUY; BUY / SELL / BOTH are selectable in the manual workflow
- Win rate: last 100 closed signals per category; traded-only basis; minimum 40%; freshness 2 closed bars
- 5,000 daily closed candles requested; 300 minimum

## Running
Use **Actions → Gold High Quality Multi-Exchange Scan → Run workflow**. Select one or more exchanges and the direction. Unit tests run first; selected exchanges then run sequentially. The workflow is manual-only; no schedule is configured.

## Safety and limitations
- Public market-data GET requests only; no API keys, private endpoints, trading functions, or order submission.
- Binance is excluded.
- Fees, spread and slippage are not included in the source strategy.
- Exchange APIs may return less than 5,000 candles or omit a current daily candle; these cases are reported, not silently replaced with synthetic bars.
- A successful Wallex-only live scan has been completed. This validates the exchange-data path and report generation, not profitability or exact numerical parity with MetaTrader indicator buffers.
