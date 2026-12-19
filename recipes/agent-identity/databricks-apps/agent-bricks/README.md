# Build an Agent Bricks agent that signs in to Highflame

This page adapts Databricks' LangGraph Agent Bricks template so the agent signs in to Highflame
with its own App identity, calls its model through the Highflame AI gateway and its tools
through the Highflame MCP gateway, and runs Highflame guardrails on every step. Do the workspace
setup in the [overview](../README.md) first.

## Requirements

- The workspace and project set up as in the [overview](../README.md#step-1-prepare-the-workspace).
- `databricks-agentbricks[langgraph]` and the Databricks CLI.

## Create and change the template

Create the agent from Databricks' template:

```bash
pip install "databricks-agentbricks[langgraph]"
agentbricks init --framework langgraph my-agent
cd my-agent
```

Then make these changes.

1. **`pyproject.toml`**: add the SDK and the OpenAI client for LangChain to `dependencies`.

   ```toml
   "highflame>=1.2.0",
   "langchain-openai>=1.0",
   ```

2. **`agent/agent.py`**: add these imports and helpers, next to `_app_workspace_client`. Each
   client is built once per process, signed in as the App.

   ```python
   from highflame.integrations.databricks import chat_model, highflame_client
   from highflame.integrations.langgraph import HighflameMiddleware


   @lru_cache(maxsize=1)
   def _guardrails() -> HighflameMiddleware:
       """Checks the prompt, each model call, each tool call and each tool result."""
       return HighflameMiddleware(highflame_client(), mode="enforce")


   @lru_cache(maxsize=8)
   def _model(endpoint: str):
       """The model, called through the Highflame AI gateway."""
       return chat_model(f"databricks/{endpoint}")
   ```

   In `create_agent_graph`:

   - Remove `genie_tools(...)` from `tools`. It calls Genie directly; offer Genie through the MCP
     gateway instead (next step).
   - After `middleware` is built, add `middleware.append(_guardrails())`.
   - Pass `model=_model(endpoint)` to `create_agent` in place of the `_RoutedChatDatabricks(...)`
     model. `MODEL` keeps its `system.ai.*` name.

3. **`agent/mcps.py`**: replace the file with [`agent-bricks/mcps.py`](mcps.py). It
   offers the MCP servers named in `HIGHFLAME_MCP_SERVERS` through the MCP gateway. Keep MCP
   servers out of `agent.toml`, which the agent would call directly.

4. **`runtime/adapter.py`**: reply with a normal message when a guardrail blocks a request, when
   the agent is waiting for approval, or when it has been turned off, instead of failing the
   request. Add the imports and wrap the body of `invoke`:

   ```python
   import logging

   from highflame import AuthenticationError, BlockedError
   from highflame.integrations.databricks import AgentNotAdoptedError

   logger = logging.getLogger(__name__)


   async def invoke(value: Any, context: InvocationContext) -> dict:
       payload = _payload(value)
       try:
           return await _invoke_agent(_agent_input(payload), payload, context)
       except BlockedError as e:
           return await _reply(context, f"Blocked by Highflame (request {e.response.request_id}).",
                               f"blocked {e.response.request_id}: {e.response.policy_reason}")
       except AgentNotAdoptedError as e:
           return await _reply(context, "This agent is waiting for approval in Highflame.", str(e))
       except AuthenticationError as e:  # for example, the agent was turned off
           return await _reply(context, "Highflame refused this agent's sign-in.", str(e))


   async def _reply(context: InvocationContext, text: str, detail: str) -> dict:
       """Answer with an assistant message and keep the detail in the App's logs."""
       logger.warning("Highflame: %s", detail)
       message = {"type": "ai", "content": text, "id": f"highflame-{context.invocation_id}"}
       await context.emit({"type": "message", "message": message})
       return {"output": [message], "status": "completed"}
   ```

   The policy reason goes to the logs, not to the caller, so a reply doesn't reveal which rule
   fired.

5. **`app.yaml`**: name the MCP servers the agent may use.

   ```yaml
   env:
     - name: HIGHFLAME_MCP_SERVERS
       value: "genie-sales,deepwiki"
   ```

Run the template's tests with `uv run pytest`, then deploy:

```bash
agentbricks deploy
```

> **Note:** The template loads the tools of the servers in `agent/mcps.py` on a best-effort
> basis. If the MCP gateway is unreachable or refuses the agent, the agent runs without those
> tools and logs `Failed to fetch optional MCP tools`.

## Next steps

[Approve the agent, verify it and turn it off](../README.md#step-4-approve-the-agent).
