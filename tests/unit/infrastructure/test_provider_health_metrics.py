"""
Unit tests for ProviderHealthMetric and fallback telemetry tracking.
"""

from backend.infrastructure.observability.metrics import (
    GenerationMetricsCollector,
    ProviderHealthMetric,
)


def test_provider_health_summary_empty():
    collector = GenerationMetricsCollector()
    summary = collector.get_provider_health_summary()

    assert summary["providers"] == {}
    assert summary["total_fallbacks_triggered"] == 0
    assert summary["fallbacks_by_provider"] == {}
    assert summary["fallback_reasons"] == {}


def test_provider_health_and_fallback_tracking():
    collector = GenerationMetricsCollector()

    # Record Ollama health event
    collector.record_provider_event(
        ProviderHealthMetric(
            provider="ollama",
            status="ONLINE",
            latency_ms=120.5,
            details={"model": "phi-4-mini"},
        )
    )

    # Record ChromaDB health event
    collector.record_provider_event(
        ProviderHealthMetric(
            provider="chroma",
            status="ONLINE",
            latency_ms=15.0,
            details={"document_count": 1420},
        )
    )

    # Record Overpass POI mirror failure & fallback
    collector.record_fallback(
        provider="overpass",
        reason="mirror_http_429",
        details={"mirror": "https://overpass-api.de/api/interpreter", "fallback_mirror": "https://lz4.overpass-api.de/api/interpreter"},
    )
    collector.record_fallback(
        provider="overpass",
        reason="mirror_exception",
        details={"mirror": "https://lz4.overpass-api.de/api/interpreter", "error": "timeout"},
    )
    collector.record_fallback(
        provider="rag",
        reason="kb_miss_for_Antalya",
        details={"destination": "Antalya"},
    )

    collector.record_provider_event(
        ProviderHealthMetric(
            provider="overpass",
            status="ONLINE",
            latency_ms=450.0,
            details={"active_mirror": "https://overpass.kumi.systems/api/interpreter", "pois_found": 8},
        )
    )

    summary = collector.get_provider_health_summary()

    assert len(summary["providers"]) == 3
    assert summary["providers"]["ollama"]["status"] == "ONLINE"
    assert summary["providers"]["ollama"]["latency_ms"] == 120.5
    assert summary["providers"]["chroma"]["status"] == "ONLINE"
    assert summary["providers"]["overpass"]["status"] == "ONLINE"

    assert summary["total_fallbacks_triggered"] == 3
    assert summary["fallbacks_by_provider"]["overpass"] == 2
    assert summary["fallbacks_by_provider"]["rag"] == 1
    assert summary["fallback_reasons"]["overpass:mirror_http_429"] == 1
    assert summary["fallback_reasons"]["overpass:mirror_exception"] == 1
    assert summary["fallback_reasons"]["rag:kb_miss_for_Antalya"] == 1
