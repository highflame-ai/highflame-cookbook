"""An MLflow ResponsesAgent on Databricks Apps, governed by Highflame.

The App signs in to Highflame with its own Databricks identity (no Highflame key), calls its model
through the Highflame AI gateway and its tools through the Highflame MCP gateway. Highflame's
policies and guardrails run in the gateways, so a blocked prompt or tool call never reaches the model
or the tool.
"""

import asyncio
import json
import logging
import os
import uuid
from contextlib import AsyncExitStack

import httpx
from highflame import AuthenticationError
from highflame.integrations.databricks import AgentNotAdoptedError, default_signin
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mlflow.genai.agent_server import invoke, stream
from mlflow.types.responses import (
    ResponsesAgentRequest,
    ResponsesAgentResponse,
    ResponsesAgentStreamEvent,
    create_text_output_item,
    to_chat_completions_input,
)
from openai import NOT_GIVEN, APIStatusError, AsyncOpenAI

logger = logging.getLogger(__name__)

GATEWAY = os.environ.get("HIGHFLAME_GATEWAY_URL", "https://gateway.highflame.ai").rstrip("/")
# <provider>/<model> as the Highflame AI gateway names it.
MODEL = os.environ.get("HIGHFLAME_MODEL", "databricks/system.ai.gpt-oss-120b")
# MCP servers by their names in Highflame Studio, comma-separated.
MCP_SERVERS = [n.strip() for n in os.environ.get("HIGHFLAME_MCP_SERVERS", "").split(",") if n.strip()]
MAX_STEPS = 8

# One sign-in and one OpenAI client for the process. Every request carries the App's current
# Highflame token, which the SDK renews before it expires; the api_key is a placeholder.
_signin = default_signin()
_auth = _signin.auth()
_model = AsyncOpenAI(
    base_url=f"{GATEWAY}/llm/v1",
    api_key="unused",
    http_client=httpx.AsyncClient(auth=_auth, timeout=120),
)
# One connection pool for every MCP session; the MCP client leaves a client it is given open.
_mcp_http = httpx.AsyncClient(auth=_auth, timeout=httpx.Timeout(30, read=300))


# tool name -> (MCP server, OpenAI tool schema), listed on the first request.
# ponytail: listed once per process; restart the App to pick up new tools.
_tools: dict[str, tuple[str, dict]] | None = None
_tools_lock = asyncio.Lock()


async def _mcp(stack: AsyncExitStack, server: str) -> ClientSession:
    """An initialized session with one MCP server, through the Highflame MCP gateway."""
    read, write = await stack.enter_async_context(
        streamable_http_client(f"{GATEWAY}/mcp/{server}", http_client=_mcp_http))
    session = await stack.enter_async_context(ClientSession(read, write))
    await session.initialize()
    return session


async def _list_tools(server: str) -> list:
    async with AsyncExitStack() as stack:  # its own stack: a session must close in its own task
        return (await (await _mcp(stack, server)).list_tools()).tools


async def _tool_index() -> dict[str, tuple[str, dict]]:
    """Every MCP server's tools, listed together on the first request and then reused."""
    global _tools
    async with _tools_lock:  # concurrent first requests wait for one listing
        if _tools is None:
            listed = await asyncio.gather(*map(_list_tools, MCP_SERVERS))
            _tools = {tool.name: (server, {"type": "function", "function": {
                          "name": tool.name, "description": tool.description or "",
                          "parameters": tool.input_schema}})
                      for server, tools in zip(MCP_SERVERS, listed) for tool in tools}
    return _tools


async def _answer(request: ResponsesAgentRequest) -> str:
    index = await _tool_index()
    tools = [schema for _, schema in index.values()]
    messages = to_chat_completions_input(request.input)
    # A server is connected only when the model first calls one of its tools, then kept for the
    # rest of this request.
    async with AsyncExitStack() as stack:
        sessions: dict[str, ClientSession] = {}
        for _ in range(MAX_STEPS):
            response = await _model.chat.completions.create(
                model=MODEL, messages=messages, tools=tools or NOT_GIVEN)
            message = response.choices[0].message
            if not message.tool_calls:
                return message.content or ""
            messages.append(message.model_dump(exclude_none=True))
            servers = [index[call.function.name][0] for call in message.tool_calls]
            for server in set(servers) - sessions.keys():
                sessions[server] = await _mcp(stack, server)
            # The MCP gateway checks each call and its result; a refusal comes back as an error.
            results = await asyncio.gather(*(
                sessions[server].call_tool(
                    call.function.name, json.loads(call.function.arguments or "{}"))
                for server, call in zip(servers, message.tool_calls)))
            for call, result in zip(message.tool_calls, results):
                text = "".join(getattr(c, "text", "") for c in result.content)
                messages.append({"role": "tool", "tool_call_id": call.id,
                                 "content": ("Error: " if result.is_error else "") + text})
        return "I could not finish within the step limit."


def _refusal(error: BaseException) -> int | None:
    """401 or 403 if Highflame refused a call (for example, the agent was turned off), else None.

    The MCP client raises a refused connection inside an exception group, so look there too.
    """
    if isinstance(error, BaseExceptionGroup):
        return next(filter(None, map(_refusal, error.exceptions)), None)
    if isinstance(error, APIStatusError):
        status = error.status_code
    elif isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
    else:
        return None
    return status if status in (401, 403) else None


async def _reply(request: ResponsesAgentRequest) -> str:
    try:
        await _signin.aget_token()  # cached; refused until the agent is adopted in Studio
    except AuthenticationError as e:  # not approved yet, or turned off in Studio
        logger.warning("Highflame: %s", e)
        if isinstance(e, AgentNotAdoptedError):
            return "This agent is waiting for approval in Highflame."
        return "Highflame refused this agent's sign-in."
    try:
        return await _answer(request)
    except Exception as e:
        # Highflame refused a call, for example because the agent was suspended mid-session. A
        # guardrail block is not an error: the gateway answers 200 with a refusal as the reply.
        # The detail stays in the App's logs: a reply that named the rule would help someone probe for gaps.
        status = _refusal(e)
        if status is None:
            raise
        logger.warning("Highflame refused a call: HTTP %s (%r)", status, e)
        return f"Blocked by Highflame (HTTP {status})."


@invoke()
async def handle_invoke(request: ResponsesAgentRequest) -> ResponsesAgentResponse:
    text = await _reply(request)
    return ResponsesAgentResponse(output=[create_text_output_item(text, str(uuid.uuid4()))])


@stream()
async def handle_stream(request: ResponsesAgentRequest):
    # The whole answer arrives as one event: the tool loop runs before any text is final.
    text = await _reply(request)
    yield ResponsesAgentStreamEvent(type="response.output_item.done",
                                    item=create_text_output_item(text, str(uuid.uuid4())))
