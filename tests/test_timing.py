import pytest
from smart_grocery import timing


def test_timer_keeps_submillisecond_precision(monkeypatch):
    clock = iter([100, 250100])
    monkeypatch.setattr(timing, "perf_counter_ns", lambda: next(clock))
    with timing.CalculationTimer("test") as timer:
        pass
    assert timer.ms == 0.25
    assert "0.25 мс" in timer.caption


def test_timer_preserves_errors(monkeypatch):
    clock = iter([0, 1500000000])
    monkeypatch.setattr(timing, "perf_counter_ns", lambda: next(clock))
    with pytest.raises(ValueError):
        with timing.CalculationTimer("test") as timer:
            raise ValueError()
    assert "1.50 с" in timer.caption
