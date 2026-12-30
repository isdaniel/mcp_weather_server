"""Guard the supported ``mcp`` SDK range and the Python floor it implies.

This server targets the mcp 2.x SDK (``MCPError``, constructor-registered handlers),
which requires Python >= 3.11. mcp 1.x and Python 3.10 are intentionally unsupported;
see docs/superpowers/specs/2026-12-30-mcp-v2-migration-design.md.
"""
import re
from pathlib import Path

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet

ROOT = Path(__file__).resolve().parent.parent

# Matches a dependency line that starts with the ``mcp`` distribution, e.g.
#   "mcp[cli]>=2,<3",     (pyproject.toml)
#   mcp>=2,<3             (requirements.txt)
# but not ``mcp_weather_server`` or ``mcp-weather-server``.
_MCP_REQUIREMENT_LINE = re.compile(r"""^\s*["']?(mcp(?:\[[^\]]*\])?(?![\w.-])[^"'#]*)""")


def _mcp_requirements(path: Path) -> list:
    requirements = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _MCP_REQUIREMENT_LINE.match(line)
        if match:
            requirements.append(Requirement(match.group(1).strip()))
    return requirements


def _assert_mcp_range_is_2x(path: Path) -> None:
    requirements = _mcp_requirements(path)
    assert requirements, f"No 'mcp' requirement found in {path.name}"

    for requirement in requirements:
        spec = requirement.specifier
        # 1.x, 2.x pre-releases and 3.x must be excluded.
        for version in ("1.12.0", "1.30.0", "2.0.0rc1", "3.0.0", "3.0.0a1"):
            assert not spec.contains(version, prereleases=True), (
                f"{path.name}: '{requirement}' allows mcp {version}; expected >=2,<3 stable releases only."
            )
        # The supported 2.x stable range must stay installable.
        for version in ("2.0.0", "2.4.1"):
            assert spec.contains(version), (
                f"{path.name}: '{requirement}' unexpectedly excludes mcp {version}."
            )


def test_pyproject_requires_mcp_2x():
    _assert_mcp_range_is_2x(ROOT / "pyproject.toml")


def test_requirements_txt_requires_mcp_2x():
    _assert_mcp_range_is_2x(ROOT / "requirements.txt")


def test_requires_python_floor_is_3_11():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^requires-python\s*=\s*"([^"]+)"', text, re.MULTILINE)
    assert match, "requires-python not found in pyproject.toml"
    spec = SpecifierSet(match.group(1))
    assert not spec.contains("3.10.14"), "mcp 2.x needs Python >= 3.11; 3.10 must be excluded"
    assert spec.contains("3.11.0")


def test_dockerfiles_use_python_3_11_or_newer():
    for name in ("Dockerfile", "Dockerfile.streamable-http"):
        text = (ROOT / name).read_text(encoding="utf-8")
        match = re.search(r"^FROM\s+\S*python(\d+)\.(\d+)", text, re.MULTILINE)
        assert match, f"{name}: no python<major>.<minor> base image found"
        assert (int(match.group(1)), int(match.group(2))) >= (3, 11), (
            f"{name}: base image Python {match.group(1)}.{match.group(2)} is older than 3.11"
        )
