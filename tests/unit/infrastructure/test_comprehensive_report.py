"""
Unit tests for Comprehensive Evaluation & Telemetry Report Generator.
"""

from backend.infrastructure.observability.metrics import (
    GenerationMetricsCollector,
    GenerationMetric,
    LLMMetric,
    ValidationMetric,
    RepairAttemptMetric,
    ProviderHealthMetric,
)


def test_comprehensive_report_structure_and_markdown():
    collector = GenerationMetricsCollector()

    # Add sample generation telemetry
    collector.record_generation(
        GenerationMetric(
            request_id="gen-report-1",
            destinations=["Tokyo", "Kyoto"],
            duration_days=2,
            total_latency_ms=2200.0,
            stage_latencies_ms={"planning": 200.0, "llm": 2000.0},
            status="SUCCESS",
        )
    )

    # Add sample LLM telemetry
    collector.record_llm(
        LLMMetric(
            request_id="gen-report-1",
            model="phi4-mini",
            prompt_tokens=350,
            completion_tokens=180,
            total_tokens=530,
            ttft_ms=110.0,
            total_duration_ms=1900.0,
            throughput_tps=52.5,
        )
    )

    # Add sample Validation telemetry
    collector.record_validation(
        ValidationMetric(
            request_id="gen-report-1",
            attempt_number=1,
            is_initial=True,
            is_valid=True,
            is_repairable=False,
            constraint_score=1.0,
            quality_score=0.95,
            hard_block_count=0,
            soft_warning_count=0,
            violations_by_type={},
            violations_by_day={},
            violations_by_city={},
        )
    )

    # Add sample Provider health
    collector.record_provider_event(
        ProviderHealthMetric(
            provider="ollama",
            status="ONLINE",
            latency_ms=90.0,
            details={"model": "phi4-mini"},
        )
    )

    rep = collector.get_comprehensive_report()
    assert "report_timestamp" in rep
    assert rep["runtime_environment"] == "local-docker-phi4mini"
    assert rep["generation_performance"]["total_generations"] == 1
    assert rep["llm_telemetry"]["total_calls"] == 1
    assert rep["validation_diagnostics"]["validation_attempts"] == 1
    assert rep["quality_evaluation"]["single_pass_rate_pct"] == 100.0
    assert rep["provider_health"]["providers"]["ollama"]["status"] == "ONLINE"

    md_report = collector.format_markdown_report()
    assert "# Cartena — Observability & Evaluation Summary Report" in md_report
    assert "## 1. Generation Performance" in md_report
    assert "## 2. LLM & Stream Telemetry" in md_report
    assert "## 3. Validation & Constraint Diagnostics" in md_report
    assert "## 4. Repair Loop & Recovery" in md_report
    assert "## 5. Quality & Evaluation Deltas" in md_report
    assert "## 6. Provider Health & Fallbacks" in md_report
