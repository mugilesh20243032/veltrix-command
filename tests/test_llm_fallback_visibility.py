"""When the LLM is down the canned fallback may answer, but it must never be silent."""
import httpx
import pytest

from backend.app.services.llm_provider import LocalGPUProvider


def _provider(handler):
    p = LocalGPUProvider(base_url="http://llm.test/v1", model="m")
    p.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return p


@pytest.mark.asyncio
async def test_unreachable_llm_is_counted_and_reported():
    def down(request):
        raise httpx.ConnectError("refused")

    p = _provider(down)
    out = await p.generate("hello", "You are Maya, the router.")

    assert out  # a canned answer is still produced
    assert p.fallback_count == 1
    assert p.last_completion_source == "fallback"
    tele = p.get_telemetry()
    assert tele["llm_fallback_count"] == 1
    assert tele["last_completion_source"] == "fallback"


@pytest.mark.asyncio
async def test_http_error_counts_as_fallback():
    p = _provider(lambda request: httpx.Response(503))
    await p.generate("hello", "You are Maya, the router.")
    assert p.last_completion_source == "fallback"


@pytest.mark.asyncio
async def test_real_completion_is_marked_llm():
    body = {"choices": [{"message": {"content": "real answer"}}]}
    p = _provider(lambda request: httpx.Response(200, json=body))

    assert await p.generate("hello", "You are Maya.") == "real answer"
    assert p.fallback_count == 0
    assert p.last_completion_source == "llm"


@pytest.mark.asyncio
async def test_streaming_fallback_is_counted():
    def down(request):
        raise httpx.ConnectError("refused")

    p = _provider(down)
    chunks = [c async for c in p.generate_stream("hello", "You are Maya, the router.")]

    assert chunks
    assert p.fallback_count == 1
