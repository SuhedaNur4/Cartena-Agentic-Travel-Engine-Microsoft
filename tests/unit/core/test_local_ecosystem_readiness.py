"""
Unit tests for Phase 4.2 Local Ecosystem Readiness:
1. Configuration loading & environment overrides
2. Container dependency wiring
3. Graceful degradation when Ollama is unavailable
"""

import pytest
from unittest.mock import AsyncMock, patch
from backend.core.config import Settings
from backend.core.container import build as build_container
from backend.infrastructure.llm.ollama_llm_adapter import OllamaLLMAdapter
from backend.infrastructure.embeddings.ollama_embedding_adapter import OllamaEmbeddingAdapter


def test_settings_load_defaults_and_properties():
    settings = Settings(
        ollama_base_url="http://localhost:11434",
        ollama_llm_model="phi4-mini:latest",
        ollama_embedding_model="nomic-embed-text",
        cors_origins="http://localhost:5173, http://127.0.0.1:3000",
    )
    assert settings.ollama_base_url == "http://localhost:11434"
    assert settings.ollama_llm_model == "phi4-mini:latest"
    assert settings.ollama_embedding_model == "nomic-embed-text"
    assert settings.cors_origin_list == ["http://localhost:5173", "http://127.0.0.1:3000"]


def test_container_build_wiring():
    settings = Settings(
        ollama_base_url="http://custom-ollama:11434",
        ollama_llm_model="custom-phi4:latest",
        ollama_embedding_model="custom-nomic:latest",
        sqlite_db_path="./data/test_cartena.db",
        chroma_persist_dir="./data/test_chroma",
    )
    container = build_container(settings)

    assert isinstance(container.llm_client, OllamaLLMAdapter)
    assert container.llm_client.model_name == "custom-phi4:latest"
    assert isinstance(container.embedding_client, OllamaEmbeddingAdapter)
    assert container.embedding_client.model_name == "custom-nomic:latest"


@pytest.mark.asyncio
async def test_ollama_unavailable_graceful_health_check():
    # Adapter pointing to unreachable port
    adapter = OllamaLLMAdapter(
        base_url="http://127.0.0.1:59999",
        model="phi4-mini:latest",
    )
    # Must return False instead of raising an unhandled exception
    is_healthy = await adapter.health_check()
    assert is_healthy is False


@pytest.mark.asyncio
async def test_ollama_embedding_unavailable_graceful_handling():
    # Embedding adapter pointing to unreachable port
    emb_adapter = OllamaEmbeddingAdapter(
        base_url="http://127.0.0.1:59999",
        model="nomic-embed-text",
        timeout=1.0,
    )
    # Must return empty list instead of crashing
    vector = await emb_adapter.embed("test destination query")
    assert vector == []
