"""API Router: GET /api/v1/health — system health check."""

from __future__ import annotations

import asyncio
import logging
import time

from fastapi import APIRouter, Request

from backend.api.schemas.responses import HealthResponseDTO
from backend.core.container import Container
from backend.infrastructure.observability.metrics import (
    ProviderHealthMetric,
    get_metrics_collector,
)

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get(
    "/health",
    response_model=HealthResponseDTO,
    summary="Check system health (Ollama + ChromaDB status)",
)
async def health_check(request: Request) -> HealthResponseDTO:
    container: Container = request.app.state.container

    async def check_llm():
        t0 = time.monotonic()
        try:
            ok = await container.llm_client.health_check()
            lat = (time.monotonic() - t0) * 1000
            get_metrics_collector().record_provider_event(
                ProviderHealthMetric(
                    provider="ollama",
                    status="ONLINE" if ok else "OFFLINE",
                    latency_ms=round(lat, 2),
                    details={"model": container.llm_client.model_name},
                )
            )
            return ok
        except Exception as e:
            logger.warning("Health check failed: %s", e)
            lat = (time.monotonic() - t0) * 1000
            get_metrics_collector().record_provider_event(
                ProviderHealthMetric(
                    provider="ollama",
                    status="OFFLINE",
                    latency_ms=round(lat, 2),
                    error=type(e).__name__,
                )
            )
            return False

    async def check_emb():
        t0 = time.monotonic()
        try:
            ok = await container.embedding_client.health_check()
            lat = (time.monotonic() - t0) * 1000
            get_metrics_collector().record_provider_event(
                ProviderHealthMetric(
                    provider="embeddings",
                    status="ONLINE" if ok else "OFFLINE",
                    latency_ms=round(lat, 2),
                    details={"model": container.embedding_client.model_name},
                )
            )
            return ok
        except Exception as e:
            logger.warning("Health check failed: %s", e)
            lat = (time.monotonic() - t0) * 1000
            get_metrics_collector().record_provider_event(
                ProviderHealthMetric(
                    provider="embeddings",
                    status="OFFLINE",
                    latency_ms=round(lat, 2),
                    error=type(e).__name__,
                )
            )
            return False

    async def check_chroma():
        t0 = time.monotonic()
        try:
            ok = await container.vector_store.health_check()
            lat = (time.monotonic() - t0) * 1000
            doc_count = 0
            if ok:
                try:
                    doc_count = await container.vector_store.document_count()
                except Exception:
                    pass
            get_metrics_collector().record_provider_event(
                ProviderHealthMetric(
                    provider="chroma",
                    status="ONLINE" if ok else "OFFLINE",
                    latency_ms=round(lat, 2),
                    details={"document_count": doc_count},
                )
            )
            return ok, doc_count
        except Exception as e:
            logger.warning("Health check failed: %s", e)
            lat = (time.monotonic() - t0) * 1000
            get_metrics_collector().record_provider_event(
                ProviderHealthMetric(
                    provider="chroma",
                    status="OFFLINE",
                    latency_ms=round(lat, 2),
                    error=type(e).__name__,
                )
            )
            return False, 0

    llm_ok, emb_ok, (chroma_ok, kb_count) = await asyncio.gather(
        check_llm(),
        check_emb(),
        check_chroma(),
    )

    if llm_ok and chroma_ok:
        status = "healthy"
    elif chroma_ok:
        status = "degraded"
    else:
        status = "offline"

    return HealthResponseDTO(
        status=status,
        llm="online" if llm_ok else "offline",
        embedding="online" if emb_ok else "offline",
        chroma="ready" if chroma_ok else "not_ready",
        kb_document_count=kb_count,
        llm_model=container.llm_client.model_name,
        embedding_model=container.embedding_client.model_name,
    )
