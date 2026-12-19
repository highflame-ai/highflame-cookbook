"""An MLflow ResponsesAgent on Databricks Apps, governed by Highflame.

The App signs in to Highflame with its own Databricks identity (no Highflame key), calls its model
through the Highflame AI gateway and its tools through the Highflame MCP gateway. Highflame's
policies and guardrails run in the gateways, so a blocked prompt or tool call never reaches the model
or the tool.
"""

import json
import logging
import os
import uuid
from contextlib import AsyncExitStack

import httpx
from highflame import AuthenticationError
from highflame.integrations.databricks import AgentNotAdoptedError, default_signin
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from mlflow.genai.agent_server import invoke, stream
from mlflow.types.responses import (
    ResponsesAgentRequest,
    ResponsesAgentResponse,
    ResponsesAgentStreamEvent,
)
from openai import APIStatusError, AsyncOpenAI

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


def _messages(request: ResponsesAgentRequest) -> list[dict]:
    """The conversation as chat messages (text turns only)."""
    out = []
    for item in request.input:
        item = item.model_dump() if hasattr(item, "model_dump") else dict(item)
        content = item.get("content")
        if isinstance(content, list):
            content = "".join(c.get("text", "") for c in content if isinstance(c, dict))
        if item.get("role") in ("user", "assistant", "system") and content:
            out.append({"role": item["role"], "content": content})
    return out


async def _answer(request: ResponsesAgentRequest) -> str:
    async with AsyncExitStack() as stack:
        sessions, tools = {}, []
        for name in MCP_SERVERS:
            read, write, _ = await stack.enter_async_context(
                streamablehttp_client(f"{GATEWAY}/mcp/{name}", auth=_auth)
            )
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            for tool in (await session.list_tools()).tools:
                sessions[tool.name] = session
                tools.append({"type": "function", "function": {
                    "name": tool.name, "description": tool.description or "",
                    "parameters": tool.inputSchema}})

        messages = _messages(request)
        for _ in range(MAX_STEPS):
            response = await _model.chat.completions.create(
                model=MODEL, messages=messages, **({"tools": tools} if tools else {}))
            message = response.choices[0].message
            if not message.tool_calls:
                return message.content or ""
            messages.append(message.model_dump(exclude_none=True))
            for call in message.tool_calls:
                # The MCP gateway checks the call and its result; a refusal comes back as an error.
                result = await sessions[call.function.name].call_tool(
                    call.function.name, json.loads(call.function.arguments or "{}"))
                text = "".join(getattr(c, "text", "") for c in result.content)
                messages.append({"role": "tool", "tool_call_id": call.id,
                                 "content": ("Error: " if result.isError else "") + text})
        return "I could not finish within the step limit."


def _refusal(error: BaseException) -> int | None:
    """The HTTP status Highflame refused a call with, if that is what ``error`` is.

    The MCP client raises a refused connection inside an exception group, so look there too.
    """
    if isinstance(error, APIStatusError):
        return error.status_code
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code
    if isinstance(error, BaseExceptionGroup):
        return next(filter(None, map(_refusal, error.exceptions)), None)
    return None


async def _reply(request: ResponsesAgentRequest) -> str:
    try:
        await _signin.aget_token()  # cached; refused until the agent is adopted in Studio
    except AgentNotAdoptedError as e:
        logger.warning("Highflame: %s", e)
        return "This agent is waiting for approval in Highflame."
    except AuthenticationError as e:  # for example, the agent was suspended in Studio
        logger.warning("Highflame: %s", e)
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
    return ResponsesAgentResponse(output=[{
        "type": "message", "id": str(uuid.uuid4()), "role": "assistant",
        "content": [{"type": "output_text", "text": text}]}])


@stream()
async def handle_stream(request: ResponsesAgentRequest):
    text = await _reply(request)
    yield ResponsesAgentStreamEvent(type="response.output_item.done", item={
        "type": "message", "id": str(uuid.uuid4()), "role": "assistant",
        "content": [{"type": "output_text", "text": text}]})
