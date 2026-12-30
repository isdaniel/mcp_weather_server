"""Result checks for the live end-to-end tests.

A tool failure is returned as *successful* MCP content (``is_error=False``), so the protocol
layer cannot tell success from failure. These checks look at what the tool actually returned.
"""
import json

# tool name -> ("json", required keys) or ("text", required marker)
EXPECTED_SUCCESS = {
    "get_current_weather": ("text", "The weather in"),
    "get_weather_byDateTimeRange": ("text", "weather forecast information"),
    "get_weather_details": ("json", ("temperature_c", "weather_description")),
    "get_air_quality": ("text", "air quality information"),
    "get_air_quality_details": ("json", ("current_air_quality", "full_data")),
}


def assert_network_tool_result_ok(tool_name: str, text: str) -> None:
    head = text.strip()[:300]
    assert not text.lstrip().startswith("Error"), f"{tool_name}: {head!r}"
    assert "Unexpected error occurred" not in text, f"{tool_name}: {head!r}"

    kind, expected = EXPECTED_SUCCESS[tool_name]
    if kind == "json":
        try:
            payload = json.loads(text)
        except ValueError as exc:
            raise AssertionError(f"{tool_name}: expected JSON, got {head!r}") from exc
        assert isinstance(payload, dict) and "error" not in payload, f"{tool_name}: {head!r}"
        missing = [key for key in expected if key not in payload]
        assert not missing, f"{tool_name}: missing keys {missing} in {head!r}"
    else:
        assert expected in text, f"{tool_name}: {expected!r} not found in {head!r}"
