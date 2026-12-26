from meverd_scanner.supertrend_bridge import Candle, _resolve, analyze_symbol

def candle(i, o, h, low, c):
    day = 86_400_000
    return Candle(i*day,o,h,low,c,0.0,(i+1)*day-1)

def test_minimum_history_is_300_bars():
    bars=[candle(i,100,101,99,100) for i in range(299)]
    try: analyze_symbol("TEST",bars)
    except ValueError as exc: assert "300" in str(exc)
    else: raise AssertionError("Expected 300-bar minimum")

def test_same_candle_collision_resolves_stop_first():
    bars=[candle(0,100,101,99,100),candle(1,100,103,97,100),
          candle(2,100,112,88,100),candle(3,100,101,99,100)]
    result,end=_resolve(1,1,90,110,bars)
    assert (result,end)==(-1,2)

def test_strategy_report_contract_is_read_only():
    bars=[candle(i,100+i*.01,101+i*.01,99+i*.01,100+i*.01) for i in range(305)]
    result=analyze_symbol("TEST",bars)
    assert result["data_status"]=="ANALYZED"
    assert result["fees_spread_slippage_included"] is False
    assert {x["direction"] for x in result["categories"]}=={"BUY","SELL"}
