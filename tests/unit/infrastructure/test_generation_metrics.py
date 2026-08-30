"""
Unit tests for GenerationMetricsCollector, GenerationMetric, LLMMetric, ValidationMetric, and RepairAttemptMetric.
"""

from backend.infrastructure.observability.metrics import (
    GenerationMetric,
    LLMMetric,
    ValidationMetric,
    RepairAttemptMetric,
    GenerationMetricsCollector,
)


def test_metrics_collector_empty_summary():
    collector = GenerationMetricsCollector()
    summary = collector.get_summary()

    assert summary["total_generations"] == 0
    assert summary["success_rate_pct"] == 100.0
    assert summary["latency_ms"]["avg"] == 0.0
    assert summary["stage_latencies_avg_ms"] == {}

    llm_summary = collector.get_llm_summary()
    assert llm_summary["total_calls"] == 0
    assert llm_summary["total_tokens"] == 0
    assert llm_summary["avg_throughput_tps"] == 0.0

    val_summary = collector.get_validation_summary()
    assert val_summary["validation_attempts"] == 0
    assert val_summary["initial_pass_rate_pct"] == 100.0

    rep_summary = collector.get_repair_summary()
    assert rep_summary["total_repair_attempts"] == 0
    assert rep_summary["repair_success_rate_pct"] == 100.0

    eval_summary = collector.get_evaluation_summary()
    assert eval_summary["total_evaluations"] == 0
    assert eval_summary["single_pass_rate_pct"] == 100.0


def test_metrics_collector_records_and_calculates_percentiles():
    collector = GenerationMetricsCollector()

    # Record 4 metrics (3 success, 1 fail)
    collector.record_generation(
        GenerationMetric(
            request_id="req-1",
            destinations=["Kyoto"],
            duration_days=2,
            total_latency_ms=1000.0,
            stage_latencies_ms={"poi": 200.0, "llm": 800.0},
            status="SUCCESS",
        )
    )
    collector.record_generation(
        GenerationMetric(
            request_id="req-2",
            destinations=["Tokyo"],
            duration_days=3,
            total_latency_ms=2000.0,
            stage_latencies_ms={"poi": 400.0, "llm": 1600.0},
            status="SUCCESS",
        )
    )
    collector.record_generation(
        GenerationMetric(
            request_id="req-3",
            destinations=["Rome"],
            duration_days=4,
            total_latency_ms=3000.0,
            stage_latencies_ms={"poi": 600.0, "llm": 2400.0},
            status="SUCCESS",
        )
    )
    collector.record_generation(
        GenerationMetric(
            request_id="req-4",
            destinations=["Paris"],
            duration_days=1,
            total_latency_ms=500.0,
            stage_latencies_ms={"poi": 100.0},
            status="FAILED",
            error_message="Network timeout",
        )
    )

    summary = collector.get_summary()

    assert summary["total_generations"] == 4
    assert summary["successful_generations"] == 3
    assert summary["failed_generations"] == 1
    assert summary["cancelled_generations"] == 0
    assert summary["success_rate_pct"] == 75.0


def test_generation_evaluation_summary_and_quality_delta():
    collector = GenerationMetricsCollector()

    # Generation 1: Single-pass generation
    collector.record_generation(
        GenerationMetric(
            request_id="gen-1",
            destinations=["Tokyo"],
            duration_days=2,
            total_latency_ms=1500.0,
            stage_latencies_ms={"generation": 1500.0},
            status="SUCCESS",
        )
    )
    collector.record_validation(
        ValidationMetric(
            request_id="gen-1",
            attempt_number=1,
            is_initial=True,
            is_valid=True,
            is_repairable=False,
            constraint_score=1.0,
            quality_score=0.9,
            hard_block_count=0,
            soft_warning_count=0,
            violations_by_type={},
            violations_by_day={},
            violations_by_city={},
        )
    )

    # Generation 2: Multi-pass generation (failed attempt 1 -> repaired attempt 2)
    collector.record_generation(
        GenerationMetric(
            request_id="gen-2",
            destinations=["Kyoto"],
            duration_days=3,
            total_latency_ms=3500.0,
            stage_latencies_ms={"generation": 3500.0},
            status="SUCCESS",
        )
    )
    collector.record_validation(
        ValidationMetric(
            request_id="gen-2",
            attempt_number=1,
            is_initial=True,
            is_valid=False,
            is_repairable=True,
            constraint_score=0.5,
            quality_score=0.6,
            hard_block_count=2,
            soft_warning_count=1,
            violations_by_type={"city_mismatch": 2},
            violations_by_day={"Day 2": 2},
            violations_by_city={"Kyoto": 2},
            raw_hard_violations=["[CITY_MISMATCH Day 2] bad city"],
        )
    )
    collector.record_validation(
        ValidationMetric(
            request_id="gen-2",
            attempt_number=2,
            is_initial=False,
            is_valid=True,
            is_repairable=False,
            constraint_score=1.0,
            quality_score=0.85,
            hard_block_count=0,
            soft_warning_count=0,
            violations_by_type={},
            violations_by_day={},
            violations_by_city={},
            raw_hard_violations=[],
        )
    )

    records = collector.get_evaluation_records(limit=2)
    assert len(records) == 2

    # Verify gen-2 evaluation record details
    gen2_eval = next(r for r in records if r["request_id"] == "gen-2")
    assert gen2_eval["is_single_pass"] is False
    assert gen2_eval["repair_attempts"] == 1
    assert gen2_eval["initial_validation"]["is_valid"] is False
    assert gen2_eval["final_validation"]["is_valid"] is True
    assert gen2_eval["quality_improvement"]["constraint_score_delta"] == 0.5
    assert gen2_eval["quality_improvement"]["quality_score_delta"] == 0.25
    assert gen2_eval["quality_improvement"]["violations_reduced"] == 2

    # Verify gen-1 evaluation record details
    gen1_eval = next(r for r in records if r["request_id"] == "gen-1")
    assert gen1_eval["is_single_pass"] is True
    assert gen1_eval["repair_attempts"] == 0

    summary = collector.get_evaluation_summary()
    assert summary["total_evaluations"] == 2
    assert summary["single_pass_rate_pct"] == 50.0
    assert summary["multi_pass_recovered_rate_pct"] == 50.0
    assert summary["unrecovered_failure_rate_pct"] == 0.0
    assert summary["avg_constraint_improvement"] == 0.25  # (0.0 + 0.5) / 2
    assert summary["avg_violations_reduced"] == 1.0  # (0 + 2) / 2
