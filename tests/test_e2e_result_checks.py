"""Unit tests for the live end-to-end result checks (they run in the default suite, offline).

The checks must reject every shape a failing network tool returns. Tool failures come back
as *successful* MCP content (is_error=False), so the protocol layer cannot tell them apart.
"""
import pytest

from tests.e2e.result_checks import assert_network_tool_result_ok

GOOD_RESULTS = {
    "get_current_weather": "The weather in Taipei is Overcast with a temperature of 23.3°C (feels like 25.7°C).",
    "get_weather_byDateTimeRange": "Please analyze the following JSON weather forecast information and generate a report.",
    "get_weather_details": '{"city": "Taipei", "temperature_c": 23.3, "weather_description": "Overcast"}',
    "get_air_quality": "Please analyze the following JSON air quality information and generate a report.",
    "get_air_quality_details": '{"city": "Taipei", "current_air_quality": {"pm2_5": 8.1}, "full_data": {}}',
}

# Shapes the real handlers return when something goes wrong.
FAILURE_RESULTS = [
    "Error: Weather API returned status 400",
    "Unexpected error occurred: Missing required arguments: city",
    '{"error": "Weather API returned status 500"}',
    "some unrelated text that is longer than twenty characters",
    "",
]


@pytest.mark.parametrize("tool_name", sorted(GOOD_RESULTS))
def test_good_result_is_accepted(tool_name):
    assert_network_tool_result_ok(tool_name, GOOD_RESULTS[tool_name])


@pytest.mark.parametrize("tool_name", sorted(GOOD_RESULTS))
@pytest.mark.parametrize("bad_text", FAILURE_RESULTS)
def test_failure_shapes_are_rejected(tool_name, bad_text):
    with pytest.raises(AssertionError):
        assert_network_tool_result_ok(tool_name, bad_text)


@pytest.mark.parametrize("tool_name", ["get_weather_details", "get_air_quality_details"])
def test_json_tool_with_error_key_is_rejected_even_if_other_keys_present(tool_name):
    text = '{"error": "partial failure", "temperature_c": 1, "weather_description": "x", "current_air_quality": {}, "full_data": {}}'
    with pytest.raises(AssertionError):
        assert_network_tool_result_ok(tool_name, text)
