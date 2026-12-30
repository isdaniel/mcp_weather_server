"""End-to-end: all 8 tools over stdio, SSE, streamable-http and streamable-http --stateless.

Network tools call the live Open-Meteo API and are skipped if it is unreachable.
"""
import asyncio
import contextlib
import datetime as dt
import json
import sys

import httpx
import pytest
from mcp import Client, ClientSession, StdioServerParameters
from mcp.client.sse import sse_client
from mcp.types import TextContent

from .result_checks import assert_network_tool_result_ok

pytestmark = pytest.mark.e2e

EXPECTED_TOOLS = {
    "get_current_weather",
    "get_weather_byDateTimeRange",
    "get_weather_details",
    "get_current_datetime",
    "get_timezone_info",
    "convert_time",
    "get_air_quality",
    "get_air_quality_details",
}

TOOL_CALLS = {
    "get_current_datetime": {"timezone_name": "Asia/Taipei"},
    "get_timezone_info": {"timezone_name": "Asia/Taipei"},
    "convert_time": {"datetime_str": "2024-01-01T12:00:00", "from_timezone": "UTC", "to_timezone": "Asia/Taipei"},
    "get_current_weather": {"city": "Taipei"},
    # Relative dates: Open-Meteo's forecast endpoint answers HTTP 400 for windows far in the past.
    "get_weather_byDateTimeRange": {
        "city": "Taipei",
        "start_date": str(dt.date.today() - dt.timedelta(days=2)),
        "end_date": str(dt.date.today()),
    },
    "get_weather_details": {"city": "Taipei"},
    "get_air_quality": {"city": "Taipei"},
    "get_air_quality_details": {"city": "Taipei"},
}
NETWORK_TOOLS = {
    "get_current_weather", "get_weather_byDateTimeRange", "get_weather_details",
    "get_air_quality", "get_air_quality_details",
}


@contextlib.asynccontextmanager
async def open_client(transport: str, target):
    """Yield a connected client exposing list_tools() and call_tool(name, arguments)."""
    if transport == "stdio":
        params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_weather_server", "--mode", "stdio"])
        async with Client(params) as client:
            yield client
    elif transport == "streamable-http":
        async with Client(target) as client:
            yield client
    elif transport == "sse":
        async with sse_client(target) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session
    else:
        raise ValueError(f"unknown transport {transport!r}")


def _text(result) -> str:
    assert result.is_error is False
    assert len(result.content) == 1
    block = result.content[0]
    assert isinstance(block, TextContent)
    return block.text


@pytest.fixture(scope="session")
def open_meteo_reachable():
    try:
        response = httpx.get(
            "https://geocoding-api.open-meteo.com/v1/search", params={"name": "Taipei", "count": 1}, timeout=15
        )
        response.raise_for_status()
    except Exception as exc:  # network down, DNS, proxy, rate limit
        pytest.skip(f"Open-Meteo not reachable: {exc}")


@pytest.mark.asyncio
async def test_list_tools_returns_all_eight_tools(endpoint):
    transport, target = endpoint
    async with asyncio.timeout(60):
        async with open_client(transport, target) as client:
            result = await client.list_tools()

    assert {tool.name for tool in result.tools} == EXPECTED_TOOLS


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", sorted(TOOL_CALLS))
async def test_every_tool_works_live(request, endpoint, tool_name):
    if tool_name in NETWORK_TOOLS:
        request.getfixturevalue("open_meteo_reachable")
    transport, target = endpoint

    async with asyncio.timeout(90):
        async with open_client(transport, target) as client:
            result = await client.call_tool(tool_name, TOOL_CALLS[tool_name])

    text = _text(result)
    assert not text.lstrip().startswith("Error"), text[:300]
    assert "Missing required arguments" not in text
    if tool_name == "get_current_datetime":
        assert json.loads(text)["timezone"] == "Asia/Taipei"
    elif tool_name == "get_timezone_info":
        assert json.loads(text)["utc_offset_hours"] == 8.0
    elif tool_name == "convert_time":
        assert json.loads(text)["converted_datetime"] == "2024-01-01T20:00:00+08:00"
    else:
        assert_network_tool_result_ok(tool_name, text)


@pytest.mark.asyncio
async def test_non_ascii_error_text_survives_the_transport(endpoint):
    transport, target = endpoint

    async with asyncio.timeout(60):
        async with open_client(transport, target) as client:
            result = await client.call_tool("get_current_datetime", {"timezone_name": "台北/時區"})

    assert "台北" in _text(result)


@pytest.mark.asyncio
async def test_concurrent_calls_on_one_connection_each_return_their_own_result(endpoint):
    transport, target = endpoint
    zones = ["UTC", "Asia/Tokyo", "America/New_York", "Europe/London"]

    async with asyncio.timeout(60):
        async with open_client(transport, target) as client:
            results = await asyncio.gather(
                *[client.call_tool("get_current_datetime", {"timezone_name": zone}) for zone in zones]
            )

    assert [json.loads(_text(result))["timezone"] for result in results] == zones


@pytest.mark.asyncio
async def test_stdio_server_exits_cleanly_when_the_client_disconnects():
    async with asyncio.timeout(60):
        async with open_client("stdio", None) as client:
            await client.list_tools()
    # Reaching this line means closing the stdio client returned instead of hanging.
