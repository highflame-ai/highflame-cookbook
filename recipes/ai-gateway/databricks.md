# Databricks with Highflame AI Gateway

## Overview

This guide routes the model calls of a Databricks app or agent through the **Highflame AI Gateway**.
Every request is inspected, recorded and attributed before it reaches Databricks, and your guardrail
policies apply to it.

Nothing changes on the Databricks side. The app keeps its OpenAI client and its Databricks
credential, and changes two settings: the base URL and the model name.

To guard an agent's prompts and tool calls inside its own code instead, see
[Shield in Databricks agents](../sdk/databricks-agents.md).

```text
Databricks app or agent
        │  OpenAI API
        ▼
Highflame AI Gateway      inspects, records, enforces policy
        │
        ▼
Databricks (Unity Gateway or Model Serving)
```

You need:

- A Databricks workspace and a Databricks credential the app already uses (a personal access token,
  or a service principal's OAuth token).
- Access to **Highflame Studio** as a project admin, and a Highflame API key for that project.

---

# 1. Choose the Databricks base URL

Databricks serves models from two places. Pick the one your app calls today; if it calls both, you
add two providers in step 2. New foundation models are added to Unity Gateway; the older
`databricks-*` endpoints on Model Serving keep working where your workspace still offers them.

| Your app calls | Base URL | Model name sent to Databricks |
| --- | --- | --- |
| Databricks-hosted foundation models (Llama, GPT OSS, Qwen, and others) through **Unity Gateway** | `https://<workspace>/ai-gateway/mlflow/v1` | The Unity Catalog name, for example `system.ai.gpt-oss-20b` |
| An agent or custom model you deployed to **Model Serving**, or a built-in `databricks-*` foundation model endpoint | `https://<workspace>/serving-endpoints` | The serving endpoint's name, for example `agents_main-default-my_agent` or `databricks-gpt-oss-20b` |

`<workspace>` is your workspace host, for example `dbc-1234abcd-5678.cloud.databricks.com`.

To see which foundation models your workspace offers, list them with the credential your app uses:

```bash
curl -s https://<workspace>/ai-gateway/mlflow/v1/models \
  -H "Authorization: Bearer $DATABRICKS_TOKEN" | python3 -c \
  "import json,sys; print([m['id'] for m in json.load(sys.stdin)['data']])"
```

> **Note:** The models available differ between workspaces, regions and editions; Claude, for
> example, is not offered on every workspace. Use a name from this list, not one from an example.

---

# 2. Add Databricks as a provider in Studio

1. Open [Highflame Studio](https://studio.highflame.ai) and select your project.
2. Open **AI Gateway → LLM Providers**.
3. Find **Custom (OpenAI-compatible)** at the bottom of the list and click **Add**.
4. Fill in:

   | Field | Value |
   | --- | --- |
   | Provider Name | `databricks` |
   | Base URL | The base URL from step 1 |
   | Credential mode | **BYOK — callers send their own key** |

5. Click **Save**. The provider appears as **Enabled**.

The provider name becomes the prefix of the model name your app sends: a provider named
`databricks` is called as `databricks/<model>`.

If your app uses both Unity Gateway and Model Serving, add a second custom provider for the other
base URL, with its own name (for example `databricks-serving`).

While you are on this page, copy the **LLM Base URL** shown at the top of the Providers page, for
example `https://gateway.highflame.ai/llm/v1`. Your app uses it in the next step.

---

# 3. Point your app at the gateway

Change the base URL to the Highflame LLM Base URL and prefix the model with the provider name.
Keep sending your Databricks credential in `Authorization`, and add your Highflame API key in the
`X-Highflame-APIKey` header.

```python
import os
from openai import OpenAI

client = OpenAI(
    base_url="https://gateway.highflame.ai/llm/v1",
    api_key=os.environ["DATABRICKS_TOKEN"],                     # sent upstream to Databricks
    default_headers={"X-Highflame-APIKey": os.environ["HIGHFLAME_API_KEY"]},
)

resp = client.chat.completions.create(
    model="databricks/system.ai.gpt-oss-20b",
    messages=[{"role": "user", "content": "Reply with the single word: hello"}],
)
print(resp.choices[0].message.content)
```

The same request with `curl`:

```bash
curl -s https://gateway.highflame.ai/llm/v1/chat/completions \
  -H "X-Highflame-APIKey: $HIGHFLAME_API_KEY" \
  -H "Authorization: Bearer $DATABRICKS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"model":"databricks/system.ai.gpt-oss-20b",
       "messages":[{"role":"user","content":"Reply with the single word: hello"}]}'
```

Streaming (`stream=True`) works the same way.

## Calling an agent on Model Serving

An agent built with MLflow's `ResponsesAgent` (what `databricks.agents.deploy()` serves) speaks the
**Responses API** only; it refuses chat completions. Call it through the provider whose base URL is
`/serving-endpoints`, with the endpoint name as the model:

```python
resp = client.responses.create(
    model="databricks-serving/agents_main-default-my_agent",
    input=[{"role": "user", "content": "What changed in last week's pipeline runs?"}],
)
print(resp.output_text)
```

> **Important:** Keep the Highflame key in `X-Highflame-APIKey`. The gateway forwards
> `Authorization` to Databricks and adds no Databricks credential of its own, so if the Highflame
> key takes the bearer, Databricks receives no credential and refuses the request.

## Inside a Databricks App

A Databricks App runs as its own service principal. Build the client once, and send the
service principal's short-lived token from the Databricks SDK with each call:

```python
from databricks.sdk import WorkspaceClient

w = WorkspaceClient()                                         # refreshes its own token
client = OpenAI(
    base_url="https://gateway.highflame.ai/llm/v1",
    api_key="unused",                                         # replaced per call below
    default_headers={"X-Highflame-APIKey": os.environ["HIGHFLAME_API_KEY"]},
)

resp = client.chat.completions.create(
    model="databricks/system.ai.gpt-oss-20b",
    messages=[...],
    extra_headers=w.config.authenticate(),                    # {"Authorization": "Bearer ..."}
)
```

Give the App each serving endpoint it calls as a **serving endpoint** resource (Can Query), and
its Highflame key as a **secret** resource mapped to `HIGHFLAME_API_KEY` in `app.yaml` (see
[Give the App the key](../sdk/databricks-agents.md#give-the-app-the-key)).

> **Important:** Use a credential that can leave Databricks. In a Databricks **job or notebook**,
> `authenticate()` returns a built-in credential that Databricks accepts only from inside its own
> network: sent through the gateway, it is refused with `403 Invalid request`. There, authenticate
> as a service principal (its OAuth client ID and secret, kept in a secret scope) or send a token
> you stored as a secret.

## Inside a Model Serving agent

An agent deployed with `databricks.agents.deploy()` gets a Databricks credential from the serving
container, and it works through the gateway. It covers only the resources you declared when you
logged the model, so call those endpoints through the provider whose base URL is
`/serving-endpoints`:

```python
mlflow.pyfunc.log_model(
    ...,
    resources=[DatabricksServingEndpoint(endpoint_name="databricks-gpt-oss-20b")],
)
```

`log_model` checks the model by calling `predict` once in the notebook, so set `HIGHFLAME_API_KEY`
there first, as in [Model Serving](../sdk/databricks-agents.md#3-model-serving).

Build `w` and `client` as in the App, on the first request (serving injects environment variables
at run time), and send `extra_headers=w.config.authenticate()` with each call:

```python
client.chat.completions.create(
    model="databricks-serving/databricks-gpt-oss-20b",
    messages=[...],
    extra_headers=w.config.authenticate(),
)
```

A model you did not declare is refused. A Unity Gateway model such as `system.ai.gpt-oss-20b`, for
example, returns 404 `does not exist`. To reach models you can't declare, give the agent a service
principal's OAuth client ID and secret through `environment_vars` (the secret as
`{{secrets/<scope>/<key>}}`) and authenticate as that service principal, as in a job.

## In an Agent Bricks agent

An Agent Bricks agent (`agentbricks init --framework langgraph`) is a Databricks App, so it works the
same way. The template's model is a `ChatDatabricks` built in `create_agent_graph` in
`agent/agent.py`. Swap it for an OpenAI-compatible client pointed at the gateway (add
`langchain-openai` to `pyproject.toml`):

```python
from langchain_openai import ChatOpenAI


def _gateway_model(endpoint: str) -> ChatOpenAI:
    # The graph is rebuilt every turn, so each turn gets a fresh App token.
    bearer = _app_workspace_client().config.authenticate()["Authorization"].removeprefix("Bearer ")
    return ChatOpenAI(
        base_url="https://gateway.highflame.ai/llm/v1",
        api_key=bearer,
        default_headers={"X-Highflame-APIKey": os.environ["HIGHFLAME_API_KEY"]},
        model=f"databricks/{endpoint}",  # for example databricks/system.ai.gpt-oss-120b
    )
```

Pass `model=_gateway_model(endpoint)` to `create_agent` in place of the template's
`_RoutedChatDatabricks(...)`. Give the App its Highflame key as a secret resource, as above.

The template's MCP servers are listed in `agent/mcps.py`. To reach a server through the MCP gateway
(step 4), return it as an `MCPServer` with the proxy URL and your Highflame key:

```python
import os

from databricks_langchain import MCPServer


def build_mcp_servers():
    return [
        MCPServer(
            name="deepwiki",
            url="<the server's Proxy URL from Studio>",
            headers={"x-highflame-apikey": os.environ["HIGHFLAME_API_KEY"]},
        )
    ]
```

---

# 4. Route the agent's MCP tool calls through the gateway

The **MCP gateway** does for tool calls what the AI gateway does for model calls. Databricks
serverless compute, where your agents and apps run, can reach it directly. If your workspace
restricts outbound traffic from serverless compute (a network policy), allow the Highflame gateway
host.

1. In Studio, open **AI Gateway → MCP Servers → Register MCP Server**.
2. Enter a name and the server's URL, choose the transport (usually **Streamable HTTP**) and the
   auth mode the server needs, for example **No Auth** for a public server such as DeepWiki
   (`https://mcp.deepwiki.com/mcp`). Click **Register Server**.
3. Open the server, go to **Tools**, and enable the tools the agent may use. **A new server's
   tools start turned off**, and the gateway lists only the ones you enable.
4. Point the agent's MCP client at the server's **Proxy URL** (shown on its Overview tab), with your
   Highflame API key in the `x-highflame-apikey` header. The server's **Connect** panel has a
   ready-made snippet for a custom Python agent.

Check it from a terminal:

```bash
curl -s "$HIGHFLAME_MCP_URL" \
  -H "x-highflame-apikey: $HIGHFLAME_API_KEY" \
  -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

The reply lists the tools you enabled.

## Databricks' own MCP servers

Databricks' managed MCP servers can sit behind the gateway too:

| Server | URL |
| --- | --- |
| Sandbox (run Python or shell code) | `https://<workspace>/ai-gateway/mcp-services/system.ai.sandbox` |
| Genie space | `https://<workspace>/api/2.0/mcp/genie/<space-id>` |
| Unity Catalog functions in a schema | `https://<workspace>/api/2.0/mcp/functions/<catalog>/<schema>` |

Register each as in steps 1 to 3 with **Bearer Token** auth. Under **Custom Headers**, the
`Authorization` value is `Bearer <token>`. The gateway uses that token to discover the server's
tools and to call them.

> [!WARNING]
> Databricks endpoints also advertise OAuth, and when you enter one Studio switches the form to
> **OAuth** by itself when you leave the endpoint field. Enter the endpoint first, then choose
> **Bearer Token** and enter the token, and check it is still selected before you save. If the
> server page says *"This target needs a per-user identity"*, it was saved as OAuth: change it to
> **Bearer Token** on the server's **Settings** tab and enter the token.

Then enable the tools agents may use (step 3).

> [!IMPORTANT]
> With Bearer Token auth, every call through the server runs as the token's owner in Databricks.
> Use a **service principal** with only the grants the agent needs, not a person's token.

A service principal's OAuth token expires after an hour, so it can't be stored in a registration.
Create a personal access token on behalf of the service principal instead, with a lifetime you
rotate before it ends:

> On a workspace where nobody has created a personal access token yet, `update_permissions` fails
> with `RESOURCE_DOES_NOT_EXIST: tokens tokens does not exist`, and `create_obo_token` then fails
> with "does not have permission to use tokens", even with tokens enabled. Create one personal
> access token as a workspace admin first (User settings → Developer → Access tokens), then delete
> it. After that, both calls work.

```python
from databricks.sdk import WorkspaceClient
from databricks.sdk.service import settings

w = WorkspaceClient()   # as a workspace admin
w.token_management.update_permissions(access_control_list=[settings.TokenAccessControlRequest(
    service_principal_name="<sp-application-id>",
    permission_level=settings.TokenPermissionLevel.CAN_USE)])
token = w.token_management.create_obo_token(
    application_id="<sp-application-id>", lifetime_seconds=30 * 86400).token_value
```

The service principal needs the `workspace-access` and `databricks-sql-access` entitlements
(without them every MCP call is refused with 403), plus what each server reads:

- **Genie:** **Can Run** on the space, **Can Use** on its SQL warehouse, and `SELECT` on the
  space's tables.
- **Unity Catalog functions:** `USE CATALOG`, `USE SCHEMA` and `EXECUTE` on the functions.

The gateway checks tool arguments before they reach Databricks. With **Secrets Detection** on, a
key in the code an agent sends to `run_code` is replaced with `[REDACTED]` before it runs.

---

# 5. Verify

1. Send the request from step 3. You get the model's reply, exactly as you would from Databricks.
2. Open **Observatory** in Studio. The request appears, attributed to your Highflame API key.
3. To see a guardrail act, attach a policy such as **Secrets Detection** under
   **AI Gateway → Policies** and send a prompt that contains a test secret:

   ```text
   Store these: aws_access_key_id=AKIAIOSFODNN7EXAMPLE aws_secret_access_key=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY
   ```

   With the policy set to `enforce`, Highflame refuses or redacts the request before it reaches
   Databricks, depending on the policy's action.

---

# 6. Set up a team: one project per workspace, one key per agent

When each team has its own Databricks workspace, give each workspace its own Highflame project.
Set up steps 2 and 4 there: the providers, the MCP servers and the policies.

Give **each agent its own Highflame API key**, not a key shared by the whole team. The gateway
and Shield then attribute every call to that agent, and you can stop one agent without stopping
the rest (step 7). Register the agent in the team's project with the Python SDK, using a key that
may register agents:

```python
from highflame.zeroid import ZeroIDClient

z = ZeroIDClient(api_key=os.environ["HIGHFLAME_API_KEY"])
registered = z.agents.register(name="triage-agent", external_id="triage-agent")
agent_id = registered.agent.id
api_key = registered.api_key  # shown once: store it straight away
```

Store the key in the workspace's secret scope and give it only to that agent: as an App secret
resource for an App or Agent Bricks agent, or through `environment_vars` for a Model Serving
agent (see [Shield in Databricks agents](../sdk/databricks-agents.md)). The agent sends it in
`X-Highflame-APIKey` and to Shield, exactly as above.

---

# 7. Stop an agent

Deactivate the agent's identity:

```python
z.agents.deactivate(agent_id)
```

- **Shield** refuses the agent within seconds.
- **The gateway** refuses it within seconds: it checks its cached token for the key against
  the revocation feed. A gateway older than highflame-ai/highflame-firehog#808 refuses it only
  once that cached token expires, **up to 14 minutes** later.
- Deactivation revokes the key. To bring the agent back, use `z.agents.reactivate(agent_id)`,
  which issues a new key, and store that.

> [!IMPORTANT]
> Deactivating stops what goes through Highflame. With the gateway in bring-your-own-key mode,
> the agent still holds its Databricks credential and can call Databricks directly. To stop it
> completely, also stop the App or serving endpoint in Databricks, or remove its grants.

---

# 8. What changes next

> [!NOTE]
> Not available yet. This section describes the next phase
> ([ADR 0062](https://github.com/highflame-ai/highflame-architecture/pull/554)); the steps above are
> what works today.

For agents on Databricks Apps and Agent Bricks:

- **No Highflame key to store.** The agent signs in to Highflame with its App's own Databricks
  identity. It is registered on first sign-in, in the workspace's project, under that project's
  policy.
- **A short-lived session token.** The agent acts on a token that lasts minutes, and the SDK renews
  it. Stopping the agent in Highflame refuses its next sign-in, and the gateway and Shield refuse
  its token within seconds.
- **The gateway holds the Databricks credential.** The agent needs no Databricks grants for the
  models and MCP servers it reaches through Highflame, so stopping it in Highflame stops those calls
  too.
- **One setup script per workspace** creates the project, the trust for the workspace, the
  providers and the MCP servers.

Model Serving agents keep one key per agent (step 6) for now.

---

# Notes

- **Databricks AI Gateway.** Databricks has its own AI Gateway settings on serving endpoints
  (rate limits, usage tracking, guardrails). They keep working; Highflame sits in front of them.
- **Responses that carry reasoning.** Some Databricks models add a `reasoning_content` field to
  the message. The gateway passes it through unchanged.
