"""Wall-clock latency of server-side calculations."""
import logging
from time import perf_counter_ns


class CalculationTimer:
    def __init__(self, operation: str):
        self.operation = operation

    def __enter__(self):
        self.start = perf_counter_ns()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.ms = (perf_counter_ns() - self.start) / 1e6
        logging.getLogger(__name__).info(
            "operation=%s duration_ms=%.3f exception=%s",
            self.operation, self.ms, exc_type is not None,
        )

    @property
    def caption(self):
        value = f"{self.ms:.2f} мс" if self.ms < 1000 else f"{self.ms / 1000:.2f} с"
        return f"Время расчёта меню и покупок — {value}"
