"""
Unit tests for Cartena structured logging and correlation ID management.
"""

import json
import logging
from backend.core.logging import (
    get_correlation_id,
    set_correlation_id,
    reset_correlation_id,
    CorrelationFilter,
    StructuredJsonFormatter,
    setup_logging,
)


def test_correlation_id_context_lifecycle():
    assert get_correlation_id() is None

    cid, token = set_correlation_id("test-corr-123")
    assert cid == "test-corr-123"
    assert get_correlation_id() == "test-corr-123"

    reset_correlation_id(token)
    assert get_correlation_id() is None


def test_correlation_id_auto_generation():
    cid, token = set_correlation_id()
    assert isinstance(cid, str) and len(cid) > 0
    assert get_correlation_id() == cid
    reset_correlation_id(token)


def test_correlation_filter_injects_record_attribute():
    filter_instance = CorrelationFilter()
    record = logging.LogRecord(
        name="test_logger",
        level=logging.INFO,
        pathname="test.py",
        lineno=10,
        msg="Sample log message",
        args=(),
        exc_info=None,
    )

    # Without correlation id
    assert filter_instance.filter(record) is True
    assert record.correlation_id == "-"

    # With correlation id
    cid, token = set_correlation_id("req-999")
    try:
        assert filter_instance.filter(record) is True
        assert record.correlation_id == "req-999"
    finally:
        reset_correlation_id(token)


def test_structured_json_formatter():
    formatter = StructuredJsonFormatter()
    record = logging.LogRecord(
        name="cartena.test",
        level=logging.WARNING,
        pathname="test.py",
        lineno=42,
        msg="Overpass mirror returned %d",
        args=(429,),
        exc_info=None,
    )
    record.correlation_id = "corr-abc-xyz"

    formatted_str = formatter.format(record)
    log_dict = json.loads(formatted_str)

    assert log_dict["level"] == "WARNING"
    assert log_dict["logger"] == "cartena.test"
    assert log_dict["correlation_id"] == "corr-abc-xyz"
    assert log_dict["message"] == "Overpass mirror returned 429"
    assert "timestamp" in log_dict


def test_setup_logging_runs_without_errors():
    setup_logging(log_level="DEBUG", json_format=False)
    logger = logging.getLogger("cartena.sanity")
    logger.info("Testing setup_logging text output")

    setup_logging(log_level="INFO", json_format=True)
    logger.info("Testing setup_logging json output")

    # Reset back to text default
    setup_logging(log_level="INFO", json_format=False)
