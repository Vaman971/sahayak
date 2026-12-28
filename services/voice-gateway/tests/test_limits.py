from voice_gateway.api.limits import DAY, HOUR, CallGate


def test_limits_per_visitor_and_frees_up_after_an_hour() -> None:
    gate = CallGate(max_live=0, per_ip_hour=1, per_day=0)
    assert gate.enter("a", 0) is None
    assert "hourly" in (gate.enter("a", 2) or "")
    assert gate.enter("b", 2) is None
    assert gate.enter("a", HOUR + 1) is None


def test_limits_live_calls() -> None:
    gate = CallGate(max_live=1, per_ip_hour=0, per_day=0)
    assert gate.enter("a", 0) is None
    assert "busy" in (gate.enter("b", 0) or "")
    gate.leave()
    assert gate.enter("b", 0) is None


def test_limits_calls_per_day_across_visitors() -> None:
    gate = CallGate(max_live=0, per_ip_hour=0, per_day=2)
    assert [gate.enter(ip, 0) is None for ip in "abc"] == [True, True, False]
    assert gate.enter("d", DAY + 1) is None
