"""Guard the supported ``mcp`` SDK version range.

mcp 2.x renamed ``McpError`` to ``MCPError`` and replaced the decorator-style
low-level ``Server`` handlers (``@app.list_tools()`` / ``@app.call_tool()``),
so this server only works with mcp 1.x. With no upper bound, a fresh install
resolves to mcp 2.x and fails at import time with::

    ImportError: cannot import name 'McpError' from 'mcp'

(see https://github.com/isdaniel/mcp_weather_server/issues/25).

Until the code is migrated to mcp 2.x, every file that declares an ``mcp``
dependency must exclude 2.x. Remove or relax these tests as part of that
migration.
"""
import re
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parent.parent

# Matches a dependency line that starts with the ``mcp`` distribution, e.g.
#   "mcp[cli]>=1.12.0",     (pyproject.toml)
#   mcp>=1.12.0             (requirements.txt)
# but not ``mcp_weather_server`` or ``mcp-weather-server``.
_MCP_REQUIREMENT_LINE = re.compile(r"""^\s*["']?(mcp(?:\[[^\]]*\])?(?![\w.-])[^"'#]*)""")


def _mcp_requirements(path: Path) -> list:
    requirements = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _MCP_REQUIREMENT_LINE.match(line)
        if match:
            requirements.append(Requirement(match.group(1).strip()))
    return requirements


def _assert_mcp_range_is_1x(path: Path) -> None:
    requirements = _mcp_requirements(path)
    assert requirements, f"No 'mcp' requirement found in {path.name}"

    for requirement in requirements:
        spec = requirement.specifier
        # 2.x must be excluded, including pre-releases of 2.0.
        for version in ("2.0.0a2", "2.0.0", "2.4.1"):
            assert not spec.contains(version, prereleases=True), (
                f"{path.name}: '{requirement}' allows mcp {version}, which no longer "
                f"provides McpError. Add an upper bound such as '<2'."
            )
        # The supported 1.x range must stay installable.
        for version in ("1.12.0", "1.30.0"):
            assert spec.contains(version), (
                f"{path.name}: '{requirement}' unexpectedly excludes mcp {version}."
            )


def test_pyproject_excludes_mcp_2x():
    _assert_mcp_range_is_1x(ROOT / "pyproject.toml")


def test_requirements_txt_excludes_mcp_2x():
    _assert_mcp_range_is_1x(ROOT / "requirements.txt")
