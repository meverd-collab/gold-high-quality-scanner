from meverd_scanner.supertrend_bridge import Candle, analyze_symbol


def test_requires_300_bars():
    candles = [Candle(i*86400000, 100, 101, 99, 100, close_time=(i+1)*86400000-1) for i in range(299)]
    try:
        analyze_symbol("TEST", candles)
    except ValueError as exc:
        assert "300" in str(exc)
    else:
        raise AssertionError("300-bar minimum must be enforced")


def test_result_is_read_only_strategy_contract():
    candles = [Candle(i*86400000, 100+i*.01, 101+i*.01, 99+i*.01, 100+i*.01,
                      close_time=(i+1)*86400000-1) for i in range(305)]
    result = analyze_symbol("TEST", candles)
    assert result["data_status"] == "ANALYZED"
    assert result["fees_spread_slippage_included"] is False
    assert {x["direction"] for x in result["categories"]} == {"BUY", "SELL"}
