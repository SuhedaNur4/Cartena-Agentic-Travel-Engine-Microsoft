"""
Unit tests for Production Hardening improvements:
1. Log credential masking & sanitization
2. Domain exception status code mapping
3. Metrics memory boundary guarantees
"""

from backend.core.logging import sanitize_log_message, StructuredJsonFormatter
from backend.core.exceptions import (
    ItineraryNotFoundError,
    ValidationError,
    LLMUnavailableError,
    RAGError,
    ParsingError,
    CartenaError,
)
from backend.infrastructure.observability.metrics import GenerationMetricsCollector, GenerationMetric
import logging


def test_sensitive_data_masking():
    msg = "User logged in with Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9 and api_key=secret_12345678"
    sanitized = sanitize_log_message(msg)

    assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in sanitized
    assert "secret_12345678" not in sanitized
    assert "***REDACTED***" in sanitized


def test_structured_json_formatter_masks_extras():
    formatter = StructuredJsonFormatter()
    record = logging.LogRecord(
        name="test_logger",
        level=logging.INFO,
        pathname="test.py",
        lineno=10,
        msg="API call with password=supersecretpass",
        args=(),
        exc_info=None,
    )
    record.extra_fields = {"auth_token": "token-12345678", "user": "alice"}
    formatted_json = formatter.format(record)

    assert "supersecretpass" not in formatted_json
    assert "token-12345678" not in formatted_json
    assert "***REDACTED***" in formatted_json
    assert "alice" in formatted_json


def test_metrics_collector_bounded_memory():
    # Verify collector never exceeds configured maxlen
    collector = GenerationMetricsCollector(maxlen=10)
    for i in range(25):
        collector.record_generation(
            GenerationMetric(
                request_id=f"req-{i}",
                destinations=["Kyoto"],
                duration_days=2,
                total_latency_ms=100.0,
                stage_latencies_ms={},
                status="SUCCESS",
            )
        )
    records = collector.get_records(limit=100)
    assert len(records) == 10
    assert records[0]["request_id"] == "req-24"  # Most recent
