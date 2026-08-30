"""
Cartena Observability: Telemetry Metrics Engine.

Collects, aggregates, and reports per-request generation telemetry,
including turnaround times, per-stage latencies, LLM token metrics,
validation diagnostics, repair loop tracking, evaluation summaries, and provider health.
"""

from __future__ import annotations

import collections
import dataclasses
import datetime
import threading
from typing import Any


@dataclasses.dataclass
class GenerationMetric:
    request_id: str
    destinations: list[str]
    duration_days: int
    total_latency_ms: float
    stage_latencies_ms: dict[str, float]
    status: str  # "SUCCESS", "FAILED", "CANCELLED"
    error_message: str | None = None
    timestamp: str = dataclasses.field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )


@dataclasses.dataclass
class LLMMetric:
    request_id: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    ttft_ms: float
    total_duration_ms: float
    throughput_tps: float
    timestamp: str = dataclasses.field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )


@dataclasses.dataclass
class ValidationMetric:
    request_id: str
    attempt_number: int
    is_initial: bool
    is_valid: bool
    is_repairable: bool
    constraint_score: float
    quality_score: float
    hard_block_count: int
    soft_warning_count: int
    violations_by_type: dict[str, int]
    violations_by_day: dict[str, int]
    violations_by_city: dict[str, int]
    raw_hard_violations: list[str] = dataclasses.field(default_factory=list)
    raw_soft_warnings: list[str] = dataclasses.field(default_factory=list)
    timestamp: str = dataclasses.field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )


@dataclasses.dataclass
class RepairAttemptMetric:
    request_id: str
    attempt_number: int  # 1 for first repair pass, 2 for second, etc.
    violations_before: int
    violations_after: int
    score_before: float
    score_after: float
    is_recovered: bool
    violations_reduced: int
    remaining_violations_by_type: dict[str, int]
    timestamp: str = dataclasses.field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )


@dataclasses.dataclass
class ProviderHealthMetric:
    provider: str  # "ollama" | "chroma" | "overpass" | "embeddings"
    status: str  # "ONLINE" | "OFFLINE" | "DEGRADED"
    latency_ms: float = 0.0
    error: str | None = None
    details: dict[str, Any] = dataclasses.field(default_factory=dict)
    timestamp: str = dataclasses.field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )


@dataclasses.dataclass
class FallbackEvent:
    provider: str
    reason: str
    details: dict[str, Any] = dataclasses.field(default_factory=dict)
    timestamp: str = dataclasses.field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )


class GenerationMetricsCollector:
    """
    Thread-safe in-memory ring-buffer metrics collector and aggregator.
    """

    def __init__(self, maxlen: int = 1000) -> None:
        self._records: collections.deque[GenerationMetric] = collections.deque(maxlen=maxlen)
        self._llm_records: collections.deque[LLMMetric] = collections.deque(maxlen=maxlen)
        self._validation_records: collections.deque[ValidationMetric] = collections.deque(maxlen=maxlen)
        self._repair_records: collections.deque[RepairAttemptMetric] = collections.deque(maxlen=maxlen)
        self._provider_events: collections.deque[ProviderHealthMetric] = collections.deque(maxlen=maxlen)
        self._fallback_events: collections.deque[FallbackEvent] = collections.deque(maxlen=maxlen)
        self._repair_exhaustion_count: int = 0
        self._lock = threading.Lock()

    # ── Generation Metrics ────────────────────────────────────────────────────

    def record_generation(self, metric: GenerationMetric) -> None:
        with self._lock:
            self._records.append(metric)

    def get_records(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            records = list(self._records)
        return [dataclasses.asdict(r) for r in reversed(records[-limit:])]

    def get_summary(self) -> dict[str, Any]:
        with self._lock:
            records = list(self._records)

        total_count = len(records)
        if total_count == 0:
            return {
                "total_generations": 0,
                "successful_generations": 0,
                "failed_generations": 0,
                "cancelled_generations": 0,
                "success_rate_pct": 100.0,
                "latency_ms": {
                    "avg": 0.0,
                    "p50": 0.0,
                    "p95": 0.0,
                    "p99": 0.0,
                    "min": 0.0,
                    "max": 0.0,
                },
                "stage_latencies_avg_ms": {},
            }

        successes = [r for r in records if r.status == "SUCCESS"]
        failures = [r for r in records if r.status == "FAILED"]
        cancellations = [r for r in records if r.status == "CANCELLED"]

        latencies = sorted(r.total_latency_ms for r in records)
        avg_latency = sum(latencies) / total_count

        def percentile(data: list[float], pct: float) -> float:
            if not data:
                return 0.0
            idx = int(len(data) * pct)
            return data[min(idx, len(data) - 1)]

        stage_sums: dict[str, float] = collections.defaultdict(float)
        stage_counts: dict[str, int] = collections.defaultdict(int)

        for r in records:
            for stage, lat in r.stage_latencies_ms.items():
                stage_sums[stage] += lat
                stage_counts[stage] += 1

        stage_averages = {
            stage: round(stage_sums[stage] / stage_counts[stage], 2)
            for stage in stage_sums
        }

        return {
            "total_generations": total_count,
            "successful_generations": len(successes),
            "failed_generations": len(failures),
            "cancelled_generations": len(cancellations),
            "success_rate_pct": round((len(successes) / total_count) * 100, 2),
            "latency_ms": {
                "avg": round(avg_latency, 2),
                "p50": round(percentile(latencies, 0.50), 2),
                "p95": round(percentile(latencies, 0.95), 2),
                "p99": round(percentile(latencies, 0.99), 2),
                "min": round(latencies[0], 2),
                "max": round(latencies[-1], 2),
            },
            "stage_latencies_avg_ms": stage_averages,
        }

    # ── LLM Token & Stream Metrics ────────────────────────────────────────────

    def record_llm(self, metric: LLMMetric) -> None:
        with self._lock:
            self._llm_records.append(metric)

    def get_recent_llm(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            records = list(self._llm_records)
        return [dataclasses.asdict(r) for r in reversed(records[-limit:])]

    def get_llm_summary(self) -> dict[str, Any]:
        with self._lock:
            records = list(self._llm_records)

        total_calls = len(records)
        if total_calls == 0:
            return {
                "total_calls": 0,
                "total_prompt_tokens": 0,
                "total_completion_tokens": 0,
                "total_tokens": 0,
                "avg_throughput_tps": 0.0,
                "avg_ttft_ms": 0.0,
                "avg_duration_ms": 0.0,
            }

        total_prompt = sum(r.prompt_tokens for r in records)
        total_completion = sum(r.completion_tokens for r in records)
        total_tokens = sum(r.total_tokens for r in records)
        avg_throughput = sum(r.throughput_tps for r in records) / total_calls
        avg_ttft = sum(r.ttft_ms for r in records) / total_calls
        avg_duration = sum(r.total_duration_ms for r in records) / total_calls

        return {
            "total_calls": total_calls,
            "total_prompt_tokens": total_prompt,
            "total_completion_tokens": total_completion,
            "total_tokens": total_tokens,
            "avg_throughput_tps": round(avg_throughput, 2),
            "avg_ttft_ms": round(avg_ttft, 2),
            "avg_duration_ms": round(avg_duration, 2),
        }

    # ── Validation Metrics ────────────────────────────────────────────────────

    def record_validation(self, metric: ValidationMetric) -> None:
        with self._lock:
            self._validation_records.append(metric)

    def get_recent_validations(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            records = list(self._validation_records)
        return [dataclasses.asdict(r) for r in reversed(records[-limit:])]

    def get_validation_summary(self) -> dict[str, Any]:
        with self._lock:
            records = list(self._validation_records)

        total_attempts = len(records)
        if total_attempts == 0:
            return {
                "validation_attempts": 0,
                "initial_attempts": 0,
                "initial_passes": 0,
                "initial_failures": 0,
                "initial_pass_rate_pct": 100.0,
                "total_passes": 0,
                "total_failures": 0,
                "validation_failure_rate_pct": 0.0,
                "hard_block_count": 0,
                "soft_warning_count": 0,
                "avg_constraint_score": 1.0,
                "avg_quality_score": 1.0,
                "violations_by_type": {},
                "violations_by_city": {},
                "violations_by_day": {},
            }

        initial_records = [r for r in records if r.is_initial]
        initial_passes = [r for r in initial_records if r.is_valid]
        initial_failures = [r for r in initial_records if not r.is_valid]

        total_passes = [r for r in records if r.is_valid]
        total_failures = [r for r in records if not r.is_valid]

        total_hard_blocks = sum(r.hard_block_count for r in records)
        total_soft_warnings = sum(r.soft_warning_count for r in records)

        avg_constraint = sum(r.constraint_score for r in records) / total_attempts
        avg_quality = sum(r.quality_score for r in records) / total_attempts

        violations_by_type: dict[str, int] = collections.defaultdict(int)
        violations_by_city: dict[str, int] = collections.defaultdict(int)
        violations_by_day: dict[str, int] = collections.defaultdict(int)

        for r in records:
            for v_type, count in r.violations_by_type.items():
                violations_by_type[v_type] += count
            for city, count in r.violations_by_city.items():
                violations_by_city[city] += count
            for day, count in r.violations_by_day.items():
                violations_by_day[day] += count

        initial_attempts_cnt = len(initial_records)
        initial_pass_rate = (
            round((len(initial_passes) / initial_attempts_cnt) * 100, 2)
            if initial_attempts_cnt > 0
            else 100.0
        )
        total_fail_rate = round((len(total_failures) / total_attempts) * 100, 2)

        return {
            "validation_attempts": total_attempts,
            "initial_attempts": initial_attempts_cnt,
            "initial_passes": len(initial_passes),
            "initial_failures": len(initial_failures),
            "initial_pass_rate_pct": initial_pass_rate,
            "total_passes": len(total_passes),
            "total_failures": len(total_failures),
            "validation_failure_rate_pct": total_fail_rate,
            "hard_block_count": total_hard_blocks,
            "soft_warning_count": total_soft_warnings,
            "avg_constraint_score": round(avg_constraint, 2),
            "avg_quality_score": round(avg_quality, 2),
            "violations_by_type": dict(violations_by_type),
            "violations_by_city": dict(violations_by_city),
            "violations_by_day": dict(violations_by_day),
        }

    # ── Repair Loop Metrics ───────────────────────────────────────────────────

    def record_repair(self, metric: RepairAttemptMetric) -> None:
        with self._lock:
            self._repair_records.append(metric)

    def record_repair_exhaustion(self, request_id: str | None = None) -> None:
        with self._lock:
            self._repair_exhaustion_count += 1

    def get_recent_repairs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            records = list(self._repair_records)
        return [dataclasses.asdict(r) for r in reversed(records[-limit:])]

    def get_repair_summary(self) -> dict[str, Any]:
        with self._lock:
            records = list(self._repair_records)
            exhaustion_cnt = self._repair_exhaustion_count

        total_attempts = len(records)
        if total_attempts == 0:
            return {
                "total_repair_attempts": 0,
                "successful_repairs": 0,
                "failed_repairs": 0,
                "repair_success_rate_pct": 100.0,
                "first_repair_recovery_rate_pct": 100.0,
                "repair_exhaustion_count": exhaustion_cnt,
                "avg_violations_before": 0.0,
                "avg_violations_after": 0.0,
                "avg_violation_reduction": 0.0,
                "avg_score_before": 1.0,
                "avg_score_after": 1.0,
                "score_improvement_avg": 0.0,
                "remaining_violations_by_type": {},
                "repair_progression_by_request": {},
            }

        successes = [r for r in records if r.is_recovered]
        failures = [r for r in records if not r.is_recovered]

        first_attempts = [r for r in records if r.attempt_number == 1]
        first_successes = [r for r in first_attempts if r.is_recovered]
        first_recovery_rate = (
            round((len(first_successes) / len(first_attempts)) * 100, 2)
            if first_attempts
            else 100.0
        )

        avg_before = sum(r.violations_before for r in records) / total_attempts
        avg_after = sum(r.violations_after for r in records) / total_attempts
        avg_reduction = sum(r.violations_reduced for r in records) / total_attempts

        avg_score_before = sum(r.score_before for r in records) / total_attempts
        avg_score_after = sum(r.score_after for r in records) / total_attempts
        avg_score_delta = avg_score_after - avg_score_before

        remaining_types: dict[str, int] = collections.defaultdict(int)
        for r in records:
            for v_type, count in r.remaining_violations_by_type.items():
                remaining_types[v_type] += count

        progression: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
        for r in records:
            progression[r.request_id].append({
                "attempt": r.attempt_number,
                "violations_before": r.violations_before,
                "violations_after": r.violations_after,
                "score_before": r.score_before,
                "score_after": r.score_after,
                "recovered": r.is_recovered,
            })

        return {
            "total_repair_attempts": total_attempts,
            "successful_repairs": len(successes),
            "failed_repairs": len(failures),
            "repair_success_rate_pct": round((len(successes) / total_attempts) * 100, 2),
            "first_repair_recovery_rate_pct": first_recovery_rate,
            "repair_exhaustion_count": exhaustion_cnt,
            "avg_violations_before": round(avg_before, 2),
            "avg_violations_after": round(avg_after, 2),
            "avg_violation_reduction": round(avg_reduction, 2),
            "avg_score_before": round(avg_score_before, 2),
            "avg_score_after": round(avg_score_after, 2),
            "score_improvement_avg": round(avg_score_delta, 2),
            "remaining_violations_by_type": dict(remaining_types),
            "repair_progression_by_request": dict(progression),
        }

    # ── Generation Evaluation & Quality Delta ─────────────────────────────────

    def get_evaluation_records(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            gen_records = list(self._records)
            val_records = list(self._validation_records)

        val_by_req: dict[str, list[ValidationMetric]] = collections.defaultdict(list)
        for v in val_records:
            val_by_req[v.request_id].append(v)

        evaluations: list[dict[str, Any]] = []
        for g in reversed(gen_records[-limit:]):
            req_vals = sorted(val_by_req.get(g.request_id, []), key=lambda x: x.attempt_number)
            if not req_vals:
                evaluations.append({
                    "request_id": g.request_id,
                    "destinations": g.destinations,
                    "duration_days": g.duration_days,
                    "status": g.status,
                    "is_single_pass": (g.status == "SUCCESS"),
                    "repair_attempts": 0,
                    "initial_validation": {
                        "is_valid": (g.status == "SUCCESS"),
                        "constraint_score": 1.0 if g.status == "SUCCESS" else 0.0,
                        "quality_score": 1.0 if g.status == "SUCCESS" else 0.0,
                        "violations_count": 0,
                    },
                    "final_validation": {
                        "is_valid": (g.status == "SUCCESS"),
                        "constraint_score": 1.0 if g.status == "SUCCESS" else 0.0,
                        "quality_score": 1.0 if g.status == "SUCCESS" else 0.0,
                        "violations_count": 0,
                    },
                    "quality_improvement": {
                        "constraint_score_delta": 0.0,
                        "quality_score_delta": 0.0,
                        "violations_reduced": 0,
                    },
                    "generation_latency_ms": g.total_latency_ms,
                })
                continue

            first_val = req_vals[0]
            final_val = req_vals[-1]
            repair_attempts = max(0, len(req_vals) - 1)
            is_single_pass = (len(req_vals) == 1 and first_val.is_valid)

            c_delta = round(final_val.constraint_score - first_val.constraint_score, 2)
            q_delta = round(final_val.quality_score - first_val.quality_score, 2)
            v_reduced = max(0, first_val.hard_block_count - final_val.hard_block_count)

            evaluations.append({
                "request_id": g.request_id,
                "destinations": g.destinations,
                "duration_days": g.duration_days,
                "status": g.status,
                "is_single_pass": is_single_pass,
                "repair_attempts": repair_attempts,
                "initial_validation": {
                    "is_valid": first_val.is_valid,
                    "constraint_score": first_val.constraint_score,
                    "quality_score": first_val.quality_score,
                    "violations_count": first_val.hard_block_count,
                    "violations": first_val.raw_hard_violations,
                },
                "final_validation": {
                    "is_valid": final_val.is_valid,
                    "constraint_score": final_val.constraint_score,
                    "quality_score": final_val.quality_score,
                    "violations_count": final_val.hard_block_count,
                    "remaining_violations": final_val.raw_hard_violations,
                },
                "quality_improvement": {
                    "constraint_score_delta": c_delta,
                    "quality_score_delta": q_delta,
                    "violations_reduced": v_reduced,
                },
                "generation_latency_ms": g.total_latency_ms,
            })

        return evaluations

    def get_evaluation_summary(self) -> dict[str, Any]:
        evals = self.get_evaluation_records(limit=1000)
        total = len(evals)

        if total == 0:
            return {
                "total_evaluations": 0,
                "single_pass_rate_pct": 100.0,
                "multi_pass_recovered_rate_pct": 0.0,
                "unrecovered_failure_rate_pct": 0.0,
                "avg_constraint_improvement": 0.0,
                "avg_quality_improvement": 0.0,
                "avg_violations_reduced": 0.0,
            }

        single_pass_cnt = sum(1 for e in evals if e["is_single_pass"])
        recovered_cnt = sum(
            1 for e in evals if not e["is_single_pass"] and e["final_validation"]["is_valid"]
        )
        failed_cnt = sum(1 for e in evals if not e["final_validation"]["is_valid"])

        avg_c_delta = sum(e["quality_improvement"]["constraint_score_delta"] for e in evals) / total
        avg_q_delta = sum(e["quality_improvement"]["quality_score_delta"] for e in evals) / total
        avg_v_red = sum(e["quality_improvement"]["violations_reduced"] for e in evals) / total

        return {
            "total_evaluations": total,
            "single_pass_rate_pct": round((single_pass_cnt / total) * 100, 2),
            "multi_pass_recovered_rate_pct": round((recovered_cnt / total) * 100, 2),
            "unrecovered_failure_rate_pct": round((failed_cnt / total) * 100, 2),
            "avg_constraint_improvement": round(avg_c_delta, 2),
            "avg_quality_improvement": round(avg_q_delta, 2),
            "avg_violations_reduced": round(avg_v_red, 2),
        }

    # ── Provider Health & Fallback Telemetry ──────────────────────────────────

    def record_provider_event(self, metric: ProviderHealthMetric) -> None:
        with self._lock:
            self._provider_events.append(metric)

    def record_fallback(self, provider: str, reason: str, details: dict[str, Any] | None = None) -> None:
        event = FallbackEvent(
            provider=provider,
            reason=reason,
            details=details or {},
        )
        with self._lock:
            self._fallback_events.append(event)

    def get_provider_health_summary(self) -> dict[str, Any]:
        with self._lock:
            events = list(self._provider_events)
            fallbacks = list(self._fallback_events)

        # Get latest event per provider
        latest_by_provider: dict[str, ProviderHealthMetric] = {}
        for ev in events:
            latest_by_provider[ev.provider] = ev

        fallback_counts: dict[str, int] = collections.defaultdict(int)
        for fb in fallbacks:
            fallback_counts[fb.provider] += 1

        fallback_reasons: dict[str, int] = collections.defaultdict(int)
        for fb in fallbacks:
            fallback_reasons[f"{fb.provider}:{fb.reason}"] += 1

        return {
            "providers": {
                p_name: {
                    "status": p_ev.status,
                    "latency_ms": p_ev.latency_ms,
                    "error": p_ev.error,
                    "details": p_ev.details,
                    "last_checked": p_ev.timestamp,
                }
                for p_name, p_ev in latest_by_provider.items()
            },
            "total_fallbacks_triggered": len(fallbacks),
            "fallbacks_by_provider": dict(fallback_counts),
            "fallback_reasons": dict(fallback_reasons),
        }

    def get_comprehensive_report(self) -> dict[str, Any]:
        return {
            "report_timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "runtime_environment": "local-docker-phi4mini",
            "generation_performance": self.get_summary(),
            "llm_telemetry": self.get_llm_summary(),
            "validation_diagnostics": self.get_validation_summary(),
            "repair_recovery": self.get_repair_summary(),
            "quality_evaluation": self.get_evaluation_summary(),
            "provider_health": self.get_provider_health_summary(),
        }

    def format_markdown_report(self) -> str:
        rep = self.get_comprehensive_report()
        gen = rep["generation_performance"]
        llm = rep["llm_telemetry"]
        val = rep["validation_diagnostics"]
        repair = rep["repair_recovery"]
        eval_metrics = rep["quality_evaluation"]
        prov = rep["provider_health"]

        lines = [
            "# Cartena — Observability & Evaluation Summary Report",
            f"**Timestamp:** {rep['report_timestamp']} | **Runtime:** `{rep['runtime_environment']}`",
            "",
            "## 1. Generation Performance",
            f"- **Total Generations:** {gen['total_generations']} (Success: {gen['successful_generations']}, Failed: {gen['failed_generations']}, Cancelled: {gen['cancelled_generations']})",
            f"- **Success Rate:** {gen['success_rate_pct']}%",
            f"- **Latency (Avg / p50 / p95 / p99):** {gen['latency_ms']['avg']}ms / {gen['latency_ms']['p50']}ms / {gen['latency_ms']['p95']}ms / {gen['latency_ms']['p99']}ms",
            "",
            "## 2. LLM & Stream Telemetry",
            f"- **Total LLM Invocations:** {llm['total_calls']}",
            f"- **Total Tokens (Prompt / Completion):** {llm['total_tokens']} ({llm['total_prompt_tokens']} / {llm['total_completion_tokens']})",
            f"- **Average Throughput:** {llm['avg_throughput_tps']} tokens/sec",
            f"- **Average TTFT:** {llm['avg_ttft_ms']} ms",
            "",
            "## 3. Validation & Constraint Diagnostics",
            f"- **Initial Pass Rate:** {val['initial_pass_rate_pct']}% ({val['initial_passes']} passed / {val['initial_attempts']} total)",
            f"- **Hard Blocks / Soft Warnings:** {val['hard_block_count']} / {val['soft_warning_count']}",
            f"- **Average Constraint / Quality Score:** {val['avg_constraint_score']} / {val['avg_quality_score']}",
            "",
            "## 4. Repair Loop & Recovery",
            f"- **Total Repair Attempts:** {repair['total_repair_attempts']}",
            f"- **Repair Success Rate:** {repair['repair_success_rate_pct']}%",
            f"- **First Repair Recovery Rate:** {repair['first_repair_recovery_rate_pct']}%",
            f"- **Repair Budget Exhaustions:** {repair['repair_exhaustion_count']}",
            f"- **Avg Violation Reduction per Attempt:** {repair['avg_violation_reduction']}",
            f"- **Avg Score Improvement:** +{repair['score_improvement_avg']}",
            "",
            "## 5. Quality & Evaluation Deltas",
            f"- **Single-Pass Rate:** {eval_metrics['single_pass_rate_pct']}%",
            f"- **Multi-Pass Recovered Rate:** {eval_metrics['multi_pass_recovered_rate_pct']}%",
            f"- **Unrecovered Failure Rate:** {eval_metrics['unrecovered_failure_rate_pct']}%",
            f"- **Avg Constraint Score Improvement:** +{eval_metrics['avg_constraint_improvement']}",
            f"- **Avg Quality Score Improvement:** +{eval_metrics['avg_quality_improvement']}",
            "",
            "## 6. Provider Health & Fallbacks",
            f"- **Total Fallbacks Triggered:** {prov['total_fallbacks_triggered']}",
        ]

        for p_name, p_data in prov.get("providers", {}).items():
            lines.append(f"- **Provider `{p_name}`:** Status `{p_data['status']}` ({p_data['latency_ms']}ms)")

        return "\n".join(lines)

    def reset(self) -> None:
        with self._lock:
            self._records.clear()
            self._llm_records.clear()
            self._validation_records.clear()
            self._repair_records.clear()
            self._provider_events.clear()
            self._fallback_events.clear()
            self._repair_exhaustion_count = 0


# Global Singleton Instance
_global_metrics_collector = GenerationMetricsCollector()


def get_metrics_collector() -> GenerationMetricsCollector:
    """Returns the global metrics collector singleton."""
    return _global_metrics_collector
