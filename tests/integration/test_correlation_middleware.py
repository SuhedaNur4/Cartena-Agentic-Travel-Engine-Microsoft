"""
Integration tests for FastAPI Correlation ID Middleware.
"""

import pytest
import asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from backend.api.middleware.correlation import CorrelationIdMiddleware
from backend.core.logging import get_correlation_id


def create_test_app():
    app = FastAPI()
    app.add_middleware(CorrelationIdMiddleware)

    @app.get("/test-endpoint")
    async def sample_handler():
        active_cid = get_correlation_id()
        return {"status": "ok", "active_cid": active_cid}

    @app.get("/async-slow")
    async def slow_handler(duration: float = 0.05):
        cid_before = get_correlation_id()
        await asyncio.sleep(duration)
        cid_after = get_correlation_id()
        return {"cid_before": cid_before, "cid_after": cid_after}

    return app


@pytest.mark.asyncio
async def test_middleware_generates_correlation_id():
    app = create_test_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/test-endpoint")
        assert response.status_code == 200

        data = response.json()
        assert "X-Correlation-ID" in response.headers
        assert "X-Request-ID" in response.headers
        generated_cid = response.headers["X-Correlation-ID"]

        assert response.headers["X-Request-ID"] == generated_cid
        assert data["active_cid"] == generated_cid


@pytest.mark.asyncio
async def test_middleware_propagates_client_correlation_id():
    app = create_test_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        custom_id = "client-custom-trace-9999"
        response = await client.get(
            "/test-endpoint",
            headers={"X-Correlation-ID": custom_id},
        )
        assert response.status_code == 200

        data = response.json()
        assert response.headers["X-Correlation-ID"] == custom_id
        assert response.headers["X-Request-ID"] == custom_id
        assert data["active_cid"] == custom_id


@pytest.mark.asyncio
async def test_concurrent_requests_correlation_isolation():
    app = create_test_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        async def make_request(req_id: str):
            res = await client.get(
                "/async-slow",
                headers={"X-Correlation-ID": req_id},
            )
            return req_id, res.json()

        ids = [f"req-trace-{i}" for i in range(10)]
        results = await asyncio.gather(*(make_request(i) for i in ids))

        for sent_id, res_data in results:
            assert res_data["cid_before"] == sent_id
            assert res_data["cid_after"] == sent_id
