"""
Integration tests for Metrics API endpoints.
"""

import pytest
from httpx import ASGITransport, AsyncClient
from backend.main import app
from backend.infrastructure.observability.metrics import (
    GenerationMetric,
    LLMMetric,
    ValidationMetric,
    RepairAttemptMetric,
    ProviderHealthMetric,
    get_metrics_collector,
)


@pytest.mark.asyncio
async def test_get_metrics_endpoints():
    collector = get_metrics_collector()
    collector.reset()

    collector.record_generation(
        GenerationMetric(
            request_id="test-api-req",
            destinations=["Kyoto"],
            duration_days=2,
            total_latency_ms=1250.5,
            stage_latencies_ms={"planning": 250.0, "generation": 1000.5},
            status="SUCCESS",
        )
    )

    collector.record_llm(
        LLMMetric(
            request_id="test-api-req",
            model="phi4-mini",
            prompt_tokens=400,
            completion_tokens=200,
            total_tokens=600,
            ttft_ms=95.0,
            total_duration_ms=4000.0,
            throughput_tps=50.0,
        )
    )

    collector.record_validation(
        ValidationMetric(
            request_id="test-api-req",
            attempt_number=1,
            is_initial=True,
            is_valid=True,
            is_repairable=False,
            constraint_score=1.0,
            quality_score=0.95,
            hard_block_count=0,
            soft_warning_count=1,
            violations_by_type={"poi_soft": 1},
            violations_by_day={"Day 1": 1},
            violations_by_city={"Kyoto": 1},
        )
    )

    collector.record_repair(
        RepairAttemptMetric(
            request_id="test-api-req",
            attempt_number=1,
            violations_before=3,
            violations_after=0,
            score_before=0.5,
            score_after=1.0,
            is_recovered=True,
            violations_reduced=3,
            remaining_violations_by_type={},
        )
    )

    collector.record_provider_event(
        ProviderHealthMetric(
            provider="ollama",
            status="ONLINE",
            latency_ms=85.0,
            details={"model": "phi-4-mini"},
        )
    )

    collector.record_fallback(
        provider="overpass",
        reason="mirror_http_429",
        details={"mirror": "https://overpass-api.de/api/interpreter"},
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Generation Metrics Endpoint
        res = await client.get("/api/v1/metrics/generation")
        assert res.status_code == 200
        data = res.json()
        assert data["total_generations"] == 1
        assert data["successful_generations"] == 1

        # LLM Metrics Endpoint
        res_llm = await client.get("/api/v1/metrics/llm")
        assert res_llm.status_code == 200
        llm_data = res_llm.json()
        assert llm_data["total_calls"] == 1

        # Validation Metrics Endpoint
        res_val = await client.get("/api/v1/metrics/validation")
        assert res_val.status_code == 200
        val_data = res_val.json()
        assert val_data["validation_attempts"] == 1
        assert val_data["initial_attempts"] == 1
        assert val_data["initial_passes"] == 1

        # Repair Metrics Endpoint
        res_rep = await client.get("/api/v1/metrics/repair")
        assert res_rep.status_code == 200
        rep_data = res_rep.json()
        assert rep_data["total_repair_attempts"] == 1
        assert rep_data["successful_repairs"] == 1
        assert rep_data["first_repair_recovery_rate_pct"] == 100.0

        # Evaluation Metrics Endpoint
        res_eval = await client.get("/api/v1/metrics/evaluation")
        assert res_eval.status_code == 200
        eval_data = res_eval.json()
        assert eval_data["total_evaluations"] == 1
        assert eval_data["single_pass_rate_pct"] == 100.0

        # Evaluation Recent Records Endpoint
        res_eval_recent = await client.get("/api/v1/metrics/evaluation/recent?limit=5")
        assert res_eval_recent.status_code == 200
        eval_recent_data = res_eval_recent.json()
        assert len(eval_recent_data) == 1
        assert eval_recent_data[0]["request_id"] == "test-api-req"
        assert eval_recent_data[0]["is_single_pass"] is True

        # Provider Health Endpoint
        res_prov = await client.get("/api/v1/metrics/providers")
        assert res_prov.status_code == 200
        prov_data = res_prov.json()
        assert "ollama" in prov_data["providers"]
        assert prov_data["providers"]["ollama"]["status"] == "ONLINE"
        assert prov_data["total_fallbacks_triggered"] == 1

        # Unified Report Endpoint (JSON)
        res_rep_json = await client.get("/api/v1/metrics/report")
        assert res_rep_json.status_code == 200
        rep_data = res_rep_json.json()
        assert rep_data["runtime_environment"] == "local-docker-phi4mini"
        assert "generation_performance" in rep_data
        assert "validation_diagnostics" in rep_data
        assert "repair_recovery" in rep_data

        # Unified Report Endpoint (Markdown)
        res_rep_md = await client.get("/api/v1/metrics/report?format=markdown")
        assert res_rep_md.status_code == 200
        assert "# Cartena — Observability & Evaluation Summary Report" in res_rep_md.text

        # Reset endpoint
        res_reset = await client.post("/api/v1/metrics/generation/reset")
        assert res_reset.status_code == 200
        assert res_reset.json()["success"] is True

        res_eval_after = await client.get("/api/v1/metrics/evaluation")
        assert res_eval_after.json()["total_evaluations"] == 0
