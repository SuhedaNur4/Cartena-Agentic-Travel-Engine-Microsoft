import json

import pytest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from backend.main import app


@pytest.fixture(scope="module")
def client():
    with patch("backend.infrastructure.knowledge_base.ingestion_service.IngestionService.ingest", new=AsyncMock(return_value=189)):
        with TestClient(app) as c:
            yield c


def test_weather_endpoint_istanbul(client):
    res = client.get("/api/v1/weather", params={"city": "Istanbul", "days": 1})
    assert res.status_code == 200, f"Weather endpoint failed: {res.text}"
    data = res.json()
    assert "city" in data
    assert "lat" in data and "lon" in data
    assert len(data["days"]) == 1
    day = data["days"][0]
    assert "temp" in day
    assert "temp_min" in day
    assert "temp_max" in day
    assert "condition" in day
    assert "desc" in day
    print(f"\n[PASS] /api/v1/weather?city=Istanbul -> {data['city']} {day['temp']}C {day['condition']} ({day['desc']})")


def test_weather_endpoint_alacati(client):
    res = client.get("/api/v1/weather", params={"city": "Alacati", "days": 2})
    assert res.status_code == 200, f"Weather endpoint failed: {res.text}"
    data = res.json()
    assert len(data["days"]) == 2
    print(f"\n[PASS] /api/v1/weather?city=Alacati -> {data['city']} 2-day forecast: Day1={data['days'][0]['temp']}C, Day2={data['days'][1]['temp']}C")


def test_weather_endpoint_multi_city_query(client):
    res = client.get("/api/v1/weather", params={"city": "prague, munich", "days": 1})
    assert res.status_code == 200, f"Weather endpoint failed: {res.text}"
    data = res.json()
    assert data["city"] == "Prague"
    assert len(data["days"]) == 1
    print(f"\n[PASS] /api/v1/weather?city=prague, munich -> {data['city']} {data['days'][0]['temp']}C ({data['days'][0]['desc']})")


def test_metrics_evaluation_endpoint(client):
    res = client.get("/api/v1/evaluation/metrics")
    assert res.status_code == 200, f"Metrics endpoint failed: {res.text}"
    data = res.json()
    assert "hero" in data
    assert "overall_fidelity" in data
    assert "fidelity" in data
    assert "grounding" in data
    assert "recovery" in data
    assert data["hero"]["active_trips"] >= 71
    # Measured values: the endpoint must report the last evaluation as it was saved
    with open("data/fidelity_evaluation_results.json", encoding="utf-8") as f:
        saved = json.load(f)
    assert data["overall_fidelity"]["rate"] == saved["overall_fidelity"]["rate"]
    assert data["fidelity"] == saved["fidelity"]
    assert data["fidelity"]["map_accuracy"]["rate"] == 100.0


def test_itineraries_limit_100(client):
    res = client.get("/api/v1/itineraries?limit=100")
    assert res.status_code == 200, f"Itineraries endpoint failed: {res.text}"
    data = res.json()
    assert len(data) >= 71, f"Expected at least 71 active itineraries, got {len(data)}"
    print(f"\n[PASS] /api/v1/itineraries?limit=100 returned {len(data)} active trips!")
