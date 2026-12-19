"""MCP servers to offer the agent, reached through the Highflame MCP gateway.

Each name is an MCP server registered in Highflame Studio (MCP Gateway). The gateway applies
Highflame policies and guardrails to every tool call and calls the server with its own credential, so the
App holds no credential for it. Set HIGHFLAME_MCP_SERVERS in app.yaml to a comma-separated list of
names, for example ``genie-sales,deepwiki``.

Keep ``agent.toml`` free of MCP servers: those are called directly, without Highflame.
"""

import os

from highflame.integrations.databricks import mcp_server


def build_mcp_servers() -> list:
    names = [n.strip() for n in os.environ.get("HIGHFLAME_MCP_SERVERS", "").split(",") if n.strip()]
    return [mcp_server(name) for name in names]
