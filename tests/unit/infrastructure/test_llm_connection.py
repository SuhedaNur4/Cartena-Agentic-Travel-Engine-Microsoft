"""A lost model connection must surface instead of passing for a finished answer."""

import asyncio
import json

import pytest

from backend.core.exceptions import LLMUnavailableError, public_error_message
from backend.infrastructure.llm.ollama_llm_adapter import OllamaLLMAdapter


def _event(text: str) -> bytes:
    chunk = {
        "id": "1", "object": "chat.completion.chunk", "created": 1, "model": "m",
        "choices": [{"index": 0, "delta": {"content": text}}],
    }
    data = f"data: {json.dumps(chunk)}\n\n".encode()
    return b"%x\r\n%s\r\n" % (len(data), data)


async def _stream_from_server(finish: bool) -> tuple[list[str], Exception | None]:
    """Streams from a local server that either finishes the answer or drops the connection."""

    async def handle(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(
            b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\ntransfer-encoding: chunked\r\n\r\n"
        )
        writer.write(_event("Day 1: Paris"))
        if finish:
            writer.write(b"e\r\ndata: [DONE]\n\n\r\n0\r\n\r\n")
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    received, error = [], None
    try:
        async for token in OllamaLLMAdapter(f"http://127.0.0.1:{port}", "m").stream("s", "u", 1):
            received.append(token)
    except Exception as exc:  # noqa: BLE001
        error = exc
    finally:
        server.close()
    return received, error


async def test_finished_answer_raises_nothing():
    assert await _stream_from_server(finish=True) == (["Day 1: Paris"], None)


async def test_answer_cut_halfway_is_an_error():
    received, error = await _stream_from_server(finish=False)
    assert received == ["Day 1: Paris"]
    assert isinstance(error, LLMUnavailableError)


async def test_closed_model_is_an_error():
    # Take a free port and close it again, so that nothing listens there
    server = await asyncio.start_server(lambda r, w: None, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    server.close()
    await server.wait_closed()

    with pytest.raises(LLMUnavailableError) as caught:
        async for _ in OllamaLLMAdapter(f"http://127.0.0.1:{port}", "m").stream("s", "u", 1):
            pass
    message = public_error_message(caught.value)
    assert "Ollama is running" in message
    assert str(port) not in message
