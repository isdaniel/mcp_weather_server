"""Opt-in end-to-end tests: start the real server and talk to it over each transport.

Run with:  MCP_E2E=1 python -m pytest tests/e2e -v
"""
import os
import socket
import subprocess
import sys
import tempfile
import time

import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "e2e: starts the real server process (set MCP_E2E=1 to run)")


def pytest_collection_modifyitems(config, items):
    if os.environ.get("MCP_E2E") == "1":
        return
    skip = pytest.mark.skip(reason="end-to-end test; set MCP_E2E=1 to run")
    for item in items:
        if "e2e" in item.keywords:
            item.add_marker(skip)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for_port(port: int, process: subprocess.Popen, log, timeout: float = 40.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            log.seek(0)
            raise RuntimeError(f"server exited early (code {process.returncode}):\n{log.read().decode(errors='replace')[-2000:]}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.25)
    raise RuntimeError(f"server did not open port {port} within {timeout}s")


@pytest.fixture(scope="module", params=["stdio", "sse", "streamable-http", "streamable-http-stateless"])
def endpoint(request):
    """Yield (transport, target): target is None for stdio, else the endpoint URL."""
    name = request.param
    if name == "stdio":
        yield ("stdio", None)
        return

    transport = "sse" if name == "sse" else "streamable-http"
    path = "/sse" if transport == "sse" else "/mcp"
    port = free_port()
    command = [
        sys.executable, "-m", "mcp_weather_server",
        "--mode", transport, "--host", "127.0.0.1", "--port", str(port),
    ]
    if name == "streamable-http-stateless":
        command.append("--stateless")

    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=log)
        try:
            wait_for_port(port, process, log)
            yield (transport, f"http://127.0.0.1:{port}{path}")
        finally:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=15)
