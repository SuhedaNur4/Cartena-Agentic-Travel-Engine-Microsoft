"""
Infrastructure: OllamaLLMAdapter

Implements ILLMClient using the OpenAI-compatible client pointed at
the local Ollama API endpoint. Uses streaming completion for token-by-token
response delivery via SSE.
"""

from __future__ import annotations

import logging
from typing import AsyncIterator

from openai import AsyncOpenAI

from backend.application.ports.llm_port import ILLMClient
from backend.core.exceptions import LLMUnavailableError

logger = logging.getLogger(__name__)


class OllamaLLMAdapter(ILLMClient):
    """
    Ollama's OpenAI-compatible API wrapper.

    Configuration:
        base_url: Ollama API URL (e.g., http://localhost:11434/v1)
        model:    e.g., "phi4-mini:latest"
    """

    def __init__(
        self,
        base_url: str,
        model: str,
        temperature: float = 0.2,
        max_tokens_per_day: int = 1400,
        max_tokens_floor: int = 6000,
    ) -> None:
        self._model = model
        self.temperature = temperature
        self._max_tokens_per_day = max_tokens_per_day
        self._max_tokens_floor = max_tokens_floor

        # Ollama's OpenAI compatibility layer uses /v1
        if not base_url.endswith("/v1") and not base_url.endswith("/v1/"):
            base_url = f"{base_url.rstrip('/')}/v1"

        self._client = AsyncOpenAI(
            base_url=base_url,
            api_key="ollama",  # dummy key required by openai client
            timeout=300.0,
            max_retries=1,
        )

    @property
    def model_name(self) -> str:
        return self._model

    def token_budget(self, expected_days: int | None, repair_attempt: int = 0) -> int:
        base = max(self._max_tokens_floor, (expected_days or 1) * self._max_tokens_per_day)
        # Each repair pass adds ~500 tokens of feedback overhead; compensate
        repair_overhead = repair_attempt * 500
        return base + repair_overhead

    async def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        expected_days: int | None = None,
        json_schema: dict | None = None,
        repair_attempt: int = 0,
    ) -> AsyncIterator[str]:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        max_tokens = self.token_budget(expected_days, repair_attempt=repair_attempt)
        logger.debug(
            "Starting Ollama LLM stream: model=%s temp=%s max_tokens=%d",
            self._model,
            self.temperature,
            max_tokens,
        )

        kwargs = {
            "model": self._model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }

        if json_schema is not None:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "itinerary_schema",
                    "schema": json_schema,
                },
            }

        import httpx
        import time
        from backend.core.logging import get_correlation_id
        from backend.infrastructure.observability.metrics import LLMMetric, get_metrics_collector

        response = None
        t0 = time.monotonic()
        first_token_time = None
        prompt_tokens = 0
        completion_tokens = 0
        total_tokens = 0
        generated_chars_count = 0

        try:
            response = await self._client.chat.completions.create(**kwargs)
            async for chunk in response:
                if chunk.choices and chunk.choices[0].delta.content:
                    content = chunk.choices[0].delta.content
                    generated_chars_count += len(content)
                    if first_token_time is None:
                        first_token_time = time.monotonic()
                        logger.info(
                            "First token latency: %.2f seconds", first_token_time - t0
                        )
                    yield content
                if hasattr(chunk, "usage") and chunk.usage:
                    prompt_tokens = chunk.usage.prompt_tokens or 0
                    completion_tokens = chunk.usage.completion_tokens or 0
                    total_tokens = chunk.usage.total_tokens or (prompt_tokens + completion_tokens)
                    total_time = time.monotonic() - t0
                    logger.info(
                        "LLM Token Usage: prompt_tokens=%s, completion_tokens=%s, total_tokens=%s",
                        prompt_tokens,
                        completion_tokens,
                        total_tokens,
                    )
                    logger.info("Total generation latency: %.2f seconds", total_time)
        except Exception as e:
            # An empty or cut answer must not pass for a finished one
            logger.warning("Ollama stream error (%s).", e)
            raise LLMUnavailableError(f"Ollama stream failed: {type(e).__name__}") from e
        finally:
            if response is not None:
                try:
                    await response.close()
                except Exception:
                    pass

            # Record LLM telemetry
            total_duration_ms = (time.monotonic() - t0) * 1000
            ttft_ms = ((first_token_time - t0) * 1000) if first_token_time else 0.0

            if completion_tokens == 0 and generated_chars_count > 0:
                completion_tokens = max(1, generated_chars_count // 4)
                prompt_tokens = max(1, (len(system_prompt) + len(user_prompt)) // 4)
                total_tokens = prompt_tokens + completion_tokens

            duration_s = max(0.001, total_duration_ms / 1000.0)
            throughput_tps = round(completion_tokens / duration_s, 2)

            metric = LLMMetric(
                request_id=get_correlation_id() or "unknown",
                model=self._model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                ttft_ms=round(ttft_ms, 2),
                total_duration_ms=round(total_duration_ms, 2),
                throughput_tps=throughput_tps,
            )
            get_metrics_collector().record_llm(metric)

    async def health_check(self) -> bool:
        """Verify Ollama is running by listing available models with a fast 5.0s timeout."""
        try:
            models = await self._client.models.list(timeout=5.0)
            return len(models.data) > 0
        except Exception:
            return False
