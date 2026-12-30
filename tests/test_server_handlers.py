"""Unit tests for the mcp 2.x handler adapters and version helper in server.py."""
import importlib.metadata
from unittest.mock import Mock, patch

import pytest
from mcp.types import CallToolRequestParams, CallToolResult, ListToolsResult, TextContent, Tool

from src.mcp_weather_server.server import (
    _get_server_version,
    add_tool_handler,
    handle_call_tool,
    handle_list_tools,
    tool_handlers,
)
from src.mcp_weather_server.tools.toolhandler import ToolHandler


class EchoToolHandler(ToolHandler):
    """Records the arguments it receives and echoes ``text``."""

    def __init__(self):
        super().__init__("echo")
        self.received_args = None

    def get_tool_description(self) -> Tool:
        return Tool(
            name="echo",
            description="Echo the text argument",
            inputSchema={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        )

    async def run_tool(self, args: dict):
        self.received_args = args
        return [TextContent(type="text", text=f"echo: {args.get('text')}")]


class OptionalArgsToolHandler(ToolHandler):
    """A tool whose schema has no required arguments."""

    def __init__(self):
        super().__init__("optional")
        self.received_args = None

    def get_tool_description(self) -> Tool:
        return Tool(
            name="optional",
            description="No required arguments",
            inputSchema={"type": "object", "properties": {"note": {"type": "string"}}},
        )

    async def run_tool(self, args: dict):
        self.received_args = args
        return [TextContent(type="text", text="ok")]


@pytest.fixture(autouse=True)
def isolated_tool_handlers():
    saved = dict(tool_handlers)
    tool_handlers.clear()
    yield
    tool_handlers.clear()
    tool_handlers.update(saved)


@pytest.mark.asyncio
async def test_handle_list_tools_wraps_tools_in_result():
    add_tool_handler(EchoToolHandler())

    result = await handle_list_tools(Mock(), None)

    assert isinstance(result, ListToolsResult)
    assert [tool.name for tool in result.tools] == ["echo"]


@pytest.mark.asyncio
async def test_handle_list_tools_with_no_tools_registered():
    result = await handle_list_tools(Mock(), None)

    assert isinstance(result, ListToolsResult)
    assert result.tools == []


@pytest.mark.asyncio
async def test_handle_call_tool_wraps_content_in_call_tool_result():
    add_tool_handler(EchoToolHandler())

    result = await handle_call_tool(Mock(), CallToolRequestParams(name="echo", arguments={"text": "hi"}))

    assert isinstance(result, CallToolResult)
    assert result.is_error is False
    assert [block.text for block in result.content] == ["echo: hi"]


@pytest.mark.asyncio
async def test_handle_call_tool_defaults_omitted_arguments_to_empty_dict():
    handler = OptionalArgsToolHandler()
    add_tool_handler(handler)

    result = await handle_call_tool(Mock(), CallToolRequestParams(name="optional"))

    assert result.is_error is False
    assert handler.received_args == {}


@pytest.mark.asyncio
async def test_handle_call_tool_rejects_missing_required_argument_like_mcp_1x():
    handler = EchoToolHandler()
    add_tool_handler(handler)

    result = await handle_call_tool(Mock(), CallToolRequestParams(name="echo"))

    assert result.is_error is True
    assert result.content[0].text == "Input validation error: 'text' is a required property"
    assert handler.received_args is None  # the handler never ran


@pytest.mark.asyncio
async def test_handle_call_tool_rejects_wrong_argument_type_like_mcp_1x():
    handler = EchoToolHandler()
    add_tool_handler(handler)

    result = await handle_call_tool(Mock(), CallToolRequestParams(name="echo", arguments={"text": 123}))

    assert result.is_error is True
    assert result.content[0].text.startswith("Input validation error:")
    assert "is not of type 'string'" in result.content[0].text
    assert handler.received_args is None


@pytest.mark.asyncio
async def test_handle_call_tool_unknown_tool_returns_error_text_with_is_error_false():
    result = await handle_call_tool(Mock(), CallToolRequestParams(name="nope", arguments={}))

    assert result.is_error is False  # unchanged from mcp 1.x behavior
    assert "Unknown tool: nope" in result.content[0].text


def test_get_server_version_returns_installed_package_version():
    with patch("importlib.metadata.version", return_value="9.9.9") as mock_version:
        assert _get_server_version() == "9.9.9"
    mock_version.assert_called_once_with("mcp_weather_server")


def test_get_server_version_falls_back_when_package_metadata_missing():
    with patch("importlib.metadata.version", side_effect=importlib.metadata.PackageNotFoundError("mcp_weather_server")):
        assert _get_server_version() == "0.0.0+unknown"
