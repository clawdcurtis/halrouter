#!/home/hermes/.hermes/hermes-agent/.venv/bin/python3
"""
halrouter/mcp_server.py -- MCP server exposing other Hermes agents as tools.

Reads ~/data/agent-capabilities.yaml at startup and registers one MCP tool
per capability entry. Each tool routes a message to the appropriate agent's
API server and returns the response.

Hermes spawns this as a subprocess via mcp_servers in config.yaml:

    mcp_servers:
      halrouter:
        command: "/home/hermes/src/clawdcurtis/halrouter/mcp_server.py"

Reload with /reload-mcp after updating agent-capabilities.yaml.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import yaml
from mcp.server.fastmcp import FastMCP

logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                    format="[halrouter] %(levelname)s %(message)s")
log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

BASE_HOST = "http://172.17.0.1"

PROFILE_TO_PORT: dict[str, int] = {
    "rex":   8642,
    "zoe":   8643,
    "ned":   8644,
    "joe":   8645,
    "shorf": 8646,
}

CAPABILITIES_FILE = Path.home() / "data" / "agent-capabilities.yaml"


def load_capabilities() -> dict[str, Any]:
    if not CAPABILITIES_FILE.exists():
        log.error("Capabilities file not found: %s", CAPABILITIES_FILE)
        return {}
    with CAPABILITIES_FILE.open() as f:
        data = yaml.safe_load(f) or {}
    return data.get("tools", {})


# ---------------------------------------------------------------------------
# Agent communication
# ---------------------------------------------------------------------------

# In-process session registry: agent_name -> session_id
# Allows multi-step tool calls to the same agent to share a session.
_sessions: dict[str, str] = {}


def get_api_key(profile: str) -> str:
    result = subprocess.run(
        ["doppler", "secrets", "get", "API_SERVER_KEY",
         "--project", profile, "--config", "dev", "--plain"],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        raise RuntimeError(f"Failed to fetch API key for '{profile}': {result.stderr.strip()}")
    return result.stdout.strip()


def ask_agent(profile: str, message: str) -> str:
    """Send a message to an agent and return its response. Maintains session per agent."""
    port = PROFILE_TO_PORT.get(profile)
    if port is None:
        return f"Error: unknown agent '{profile}'"

    try:
        api_key = get_api_key(profile)
    except RuntimeError as e:
        return f"Error: {e}"

    session_id = _sessions.get(profile)
    hdr_file = tempfile.mktemp()

    args = [
        "curl", "-s",
        "-H", f"Authorization: Bearer {api_key}",
        "-H", "Content-Type: application/json",
        "-D", hdr_file,
    ]
    if session_id:
        args += ["-H", f"X-Hermes-Session-Id: {session_id}"]

    body = json.dumps({
        "model": "hermes-agent",
        "messages": [{"role": "user", "content": message}]
    })

    result = subprocess.run(
        args + ["-d", body, f"{BASE_HOST}:{port}/v1/chat/completions"],
        capture_output=True, text=True, timeout=120
    )

    # Extract and persist session ID
    try:
        with open(hdr_file) as f:
            for line in f:
                if line.lower().startswith("x-hermes-session-id:"):
                    _sessions[profile] = line.split(":", 1)[1].strip()
        os.unlink(hdr_file)
    except Exception:
        pass

    try:
        data = json.loads(result.stdout)
        return data["choices"][0]["message"]["content"]
    except Exception as e:
        return f"Error parsing response: {e}\nRaw: {result.stdout[:500]}"


# ---------------------------------------------------------------------------
# MCP server
# ---------------------------------------------------------------------------

mcp = FastMCP("halrouter")


def _make_tool(tool_name: str, agent: str, description: str):
    """Dynamically create and register an MCP tool for a capability."""

    def tool_fn(message: str) -> str:
        log.info("Tool '%s' -> agent '%s': %s", tool_name, agent, message[:80])
        return ask_agent(agent, message)

    tool_fn.__name__ = tool_name
    tool_fn.__doc__ = description.strip()

    # Annotate for FastMCP schema generation
    tool_fn.__annotations__ = {"message": str, "return": str}

    mcp.tool()(tool_fn)
    log.info("Registered tool: %s -> %s (port %s)", tool_name, agent, PROFILE_TO_PORT.get(agent, "?"))


def register_tools():
    capabilities = load_capabilities()
    if not capabilities:
        log.warning("No capabilities loaded -- server will start with no tools")
        return

    for tool_name, config in capabilities.items():
        agent = config.get("agent")
        description = config.get("description", f"Delegate to agent {agent}.")
        if not agent:
            log.warning("Tool '%s' has no agent configured, skipping", tool_name)
            continue
        _make_tool(tool_name, agent, description)

    log.info("Registered %d tools from %s", len(capabilities), CAPABILITIES_FILE)


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    log.info("halrouter MCP server starting")
    log.info("Capabilities file: %s", CAPABILITIES_FILE)
    register_tools()
    mcp.run()  # stdio transport -- hermes connects via stdin/stdout
