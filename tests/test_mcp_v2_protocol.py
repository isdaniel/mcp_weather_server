"""Protocol-level tests: drive the real lowlevel Server through the mcp 2.x Client (in memory).

Each test opens its own ``Client`` inside the test body. ``Client`` runs on an anyio task
group, which must be entered and exited in the same task; a pytest-asyncio async-generator
fixture sets up and tears down in different tasks and fails with "Attempted to exit cancel
scope in a different task than it was entered in".
"""
import json
from unittest.mock import AsyncMock, patch

import pytest
from mcp import Client
from mcp.types import TextContent

from src.mcp_weather_server.server import (
    _get_server_version,
    app,
    register_all_tools,
    tool_handlers,
)

MODES = ["legacy", "auto"]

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

# Tools that call the Open-Meteo API. Their run_tool is stubbed here; they are
# exercised against the live API by the opt-in tests in tests/e2e.
NETWORK_TOOL_ARGS = {
    "get_current_weather": {"city": "Taipei"},
    "get_weather_byDateTimeRange": {"city": "Taipei", "start_date": "2024-01-01", "end_date": "2024-01-02"},
    "get_weather_details": {"city": "Taipei"},
    "get_air_quality": {"city": "Taipei"},
    "get_air_quality_details": {"city": "Taipei"},
}


@pytest.fixture(autouse=True)
def registered_tools():
    saved = dict(tool_handlers)
    tool_handlers.clear()
    register_all_tools()
    yield
    tool_handlers.clear()
    tool_handlers.update(saved)


def _text(result) -> str:
    assert len(result.content) == 1
    block = result.content[0]
    assert isinstance(block, TextContent)
    return block.text


@pytest.mark.asyncio
async def test_initialize_reports_server_identity():
    async with Client(app, mode="legacy") as client:
        info = client.server_info
    assert info is not None
    assert info.name == "mcp-weather-server"
    assert info.version == _get_server_version()
    assert info.version  # 2.x reports an empty version unless the server sets one


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_list_tools_returns_all_eight_tools_with_object_schemas(mode):
    async with Client(app, mode=mode) as client:
        result = await client.list_tools()

    assert {tool.name for tool in result.tools} == EXPECTED_TOOLS
    for tool in result.tools:
        assert tool.description, tool.name
        assert tool.input_schema["type"] == "object", tool.name
        assert set(tool.input_schema.get("required", [])) <= set(tool.input_schema["properties"]), tool.name


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_get_current_datetime_over_protocol(mode):
    async with Client(app, mode=mode) as client:
        result = await client.call_tool("get_current_datetime", {"timezone_name": "Asia/Tokyo"})

    assert result.is_error is False
    payload = json.loads(_text(result))
    assert payload["timezone"] == "Asia/Tokyo"
    assert payload["datetime"].endswith("+09:00")


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_get_timezone_info_over_protocol(mode):
    async with Client(app, mode=mode) as client:
        result = await client.call_tool("get_timezone_info", {"timezone_name": "Asia/Tokyo"})

    assert result.is_error is False
    payload = json.loads(_text(result))
    assert payload["timezone_name"] == "Asia/Tokyo"
    assert payload["utc_offset_hours"] == 9.0


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_convert_time_over_protocol(mode):
    async with Client(app, mode=mode) as client:
        result = await client.call_tool(
            "convert_time",
            {"datetime_str": "2024-01-01T12:00:00", "from_timezone": "UTC", "to_timezone": "Asia/Tokyo"},
        )

    assert result.is_error is False
    payload = json.loads(_text(result))
    assert payload["converted_datetime"] == "2024-01-01T21:00:00+09:00"
    assert payload["time_difference_hours"] == 9.0


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("tool_name", sorted(NETWORK_TOOL_ARGS))
async def test_network_tools_round_trip_through_protocol(mode, tool_name):
    arguments = NETWORK_TOOL_ARGS[tool_name]
    stub = AsyncMock(return_value=[TextContent(type="text", text=f"stub:{tool_name}")])

    with patch.object(tool_handlers[tool_name], "run_tool", stub):
        async with Client(app, mode=mode) as client:
            result = await client.call_tool(tool_name, arguments)

    stub.assert_awaited_once_with(arguments)
    assert result.is_error is False
    assert _text(result) == f"stub:{tool_name}"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_omitted_arguments_are_rejected_as_input_validation_error(mode):
    async with Client(app, mode=mode) as client:
        result = await client.call_tool("get_current_weather")

    # mcp 1.x validated arguments against the tool's inputSchema and answered exactly this.
    assert result.is_error is True
    assert _text(result) == "Input validation error: 'city' is a required property"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_wrong_argument_type_is_rejected_as_input_validation_error(mode):
    async with Client(app, mode=mode) as client:
        result = await client.call_tool("get_current_datetime", {"timezone_name": 123})

    assert result.is_error is True
    assert _text(result).startswith("Input validation error:")
    assert "is not of type 'string'" in _text(result)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_unknown_tool_returns_error_text_not_a_protocol_error(mode):
    async with Client(app, mode=mode) as client:
        result = await client.call_tool("no_such_tool", {})

    assert result.is_error is False  # same as mcp 1.x
    assert "Unknown tool: no_such_tool" in _text(result)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_invalid_timezone_returns_error_text(mode):
    async with Client(app, mode=mode) as client:
        result = await client.call_tool("get_current_datetime", {"timezone_name": "Not/AZone"})

    assert result.is_error is False  # tool-level failures stay text content, same as mcp 1.x
    assert "Invalid timezone" in _text(result)
