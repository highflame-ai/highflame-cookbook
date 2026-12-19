# Route Databricks model and tool calls through the Highflame AI gateway

This guide sends the model calls and MCP tool calls of a Databricks app or agent through the
Highflame AI gateway. The gateway inspects each request, records it, attributes it to the agent
that made it, and applies your guardrail policies before the request reaches Databricks.

Your code keeps its OpenAI-compatible client. It changes the base URL and the model name.

```text
Databricks app or agent
        │  OpenAI API / MCP
        ▼
Highflame AI gateway      inspects, records, enforces policy
        │
        ▼
Databricks (Unity Gateway, Model Serving, managed MCP servers)
```

To check an agent's prompts and tool calls inside its own code as well, see
[Guardrails in Databricks agents](../sdk/databricks-agents.md).

## Choose a path

| Where your code runs | How it signs in | Section |
| --- | --- | --- |
| A **Databricks App**, including Agent Bricks agents (recommended) | Keyless: the App's own service principal. No Highflame API key and no Databricks token to manage. | [Databricks Apps](#databricks-apps-keyless) |
| A **Model Serving** agent, a **job**, a **notebook**, or an app **outside Databricks** | A Highflame API key per agent, plus the code's own Databricks credential (pass-through credentials) | [Everything else](#model-serving-jobs-notebooks-and-external-apps-api-key) |

---

# Databricks Apps (keyless)

A Databricks App already has an identity: the service principal Databricks creates for it, whose
OAuth credentials Databricks injects as `DATABRICKS_HOST`, `DATABRICKS_CLIENT_ID` and
`DATABRICKS_CLIENT_SECRET`. The Highflame SDK signs in with that identity. The gateway then
calls Databricks as your team's service principal, so the App holds no Highflame key and needs no
Databricks access to the models it calls.

**Requirements**

- `highflame>=1.2.0` in the App's dependencies, plus `langchain-openai` for `chat_model` or
  `databricks-langchain` and `mcp<2` for `mcp_server`.
- The workspace connected to Highflame, with a service principal per team. The
  [Terraform module](../agent-identity/databricks-terraform/) creates the Databricks side.
- A keyless Databricks provider in your team's Highflame project. Ask Highflame to add it to your
  project. Your code calls its models as `databricks/<model>`.

**Call a model and an MCP server**

```python
from highflame.integrations.databricks import chat_model, mcp_server

llm = chat_model("databricks/system.ai.gpt-oss-120b")   # through the AI gateway
print(llm.invoke("Reply with the single word: hello").content)

servers = [mcp_server("deepwiki")]   # an MCP server registered in your project, by name
```

`chat_model` returns a LangChain `ChatOpenAI`, and `mcp_server` returns a `databricks_langchain`
`MCPServer`. For any other HTTP client, such as OpenAI's, pass
`default_signin().auth()` as the `httpx` auth.

**Approve the App.** The App's first sign-in registers it for approval, and until then the SDK
raises `AgentNotAdoptedError` ("waiting for approval"). In Highflame Studio, open
**Registry → Unmanaged**, approve the App into your team's project (Studio's **Adopt** action), and
activate it. The SDK tries again a minute later. See
[Approve the agent](../agent-identity/databricks-apps/README.md#step-4-approve-the-agent).

For the full walkthrough, including the Agent Bricks template edits and a complete MLflow App, see
[Govern Databricks Apps agents without API keys](../agent-identity/databricks-apps/README.md).

---

# Model Serving, jobs, notebooks and external apps (API key)

Code that does not run as a Databricks App sends two credentials: its own Databricks token in
`Authorization`, which the gateway passes through to Databricks, and the agent's Highflame API key
in `X-Highflame-APIKey`.

**Requirements**

- A Databricks workspace and the Databricks credential your code already uses: a service
  principal's OAuth token or a personal access token.
- Access to [Highflame Studio](https://studio.highflame.ai) as a project admin.
- A Highflame API key for the agent, stored in a Databricks secret (step 6).

## Step 1. Choose the Databricks base URL

Databricks serves models from two places. Pick the one your code calls; if it calls both, add two
providers in step 2.

| Your code calls | Base URL | Model name sent to Databricks |
| --- | --- | --- |
| Databricks-hosted foundation models (Llama, GPT OSS, Qwen and others) through **Unity Gateway** | `https://<workspace>/ai-gateway/mlflow/v1` | The Unity Catalog name, for example `system.ai.gpt-oss-20b` |
| An agent or custom model you deployed to **Model Serving**, or a built-in `databricks-*` foundation model endpoint | `https://<workspace>/serving-endpoints` | The serving endpoint's name, for example `agents_main-default-my_agent` or `databricks-gpt-oss-20b` |

`<workspace>` is your workspace host, for example `dbc-1234abcd-5678.cloud.databricks.com`.

The models on offer differ between workspaces, regions and editions. List the ones yours offers
with the credential your code uses:

```bash
curl -s https://<workspace>/ai-gateway/mlflow/v1/models \
  -H "Authorization: Bearer $DATABRICKS_TOKEN" | python3 -c \
  "import json,sys; print([m['id'] for m in json.load(sys.stdin)['data']])"
```

## Step 2. Add Databricks as a provider in Studio

1. Open [Highflame Studio](https://studio.highflame.ai) and select your project.
2. Open **AI Gateway → LLM Providers**.
3. Find **Custom (OpenAI-compatible)** at the bottom of the list and click **Add**.
4. Fill in:

   | Field | Value |
   | --- | --- |
   | Provider Name | `databricks` |
   | Base URL | The base URL from step 1 |
   | Credential mode | **BYOK — callers send their own key** (pass-through credentials) |

5. Click **Save**. The provider appears as **Enabled**.

The provider name is the prefix of the model name your code sends: a provider named `databricks`
is called as `databricks/<model>`. If your code uses both base URLs, add a second provider with its
own name, for example `databricks-serving`.

Copy the **LLM Base URL** shown at the top of the page, for example
`https://gateway.highflame.ai/llm/v1`.

## Step 3. Point your code at the gateway

Set the base URL to the LLM Base URL and prefix the model with the provider name. Keep sending your
Databricks token as the API key, and add the Highflame key as a header:

```python
import os
from openai import OpenAI

client = OpenAI(
    base_url="https://gateway.highflame.ai/llm/v1",
    api_key=os.environ["DATABRICKS_TOKEN"],          # passed through to Databricks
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

> **Important:** Keep the Highflame key in `X-Highflame-APIKey`, not in `Authorization`. The
> gateway forwards `Authorization` to Databricks and adds no Databricks credential of its own.

### Call an agent deployed with `databricks.agents.deploy()`

An agent built with MLflow's `ResponsesAgent` speaks the **Responses API** only and refuses chat
completions. Call it through the provider whose base URL is `/serving-endpoints`, with the endpoint
name as the model:

```python
resp = client.responses.create(
    model="databricks-serving/agents_main-default-my_agent",
    input=[{"role": "user", "content": "What changed in last week's pipeline runs?"}],
)
print(resp.output_text)
```

### In a job or notebook

Authenticate as a service principal, with its OAuth client ID and secret kept in a secret scope, or
send a token you stored as a secret. The notebook's built-in credential is accepted only from
inside Databricks, so through the gateway it is refused with `403 Invalid request`.

```python
from databricks.sdk import WorkspaceClient

w = WorkspaceClient(
    host=dbutils.secrets.get("highflame", "databricks-host"),
    client_id=dbutils.secrets.get("highflame", "sp-client-id"),
    client_secret=dbutils.secrets.get("highflame", "sp-client-secret"),
)
client = OpenAI(
    base_url="https://gateway.highflame.ai/llm/v1",
    api_key="unused",                                 # replaced per call below
    default_headers={"X-Highflame-APIKey": dbutils.secrets.get("highflame", "agent-key")},
)

resp = client.chat.completions.create(
    model="databricks/system.ai.gpt-oss-20b",
    messages=[{"role": "user", "content": "Reply with the single word: hello"}],
    extra_headers=w.config.authenticate(),            # {"Authorization": "Bearer ..."}, refreshed
)
```

### In a Model Serving agent

An agent deployed with `databricks.agents.deploy()` gets a Databricks credential from the serving
container, and it works through the gateway. It covers only the resources you declared when you
logged the model, so call those endpoints through the `/serving-endpoints` provider:

```python
mlflow.pyfunc.log_model(
    ...,
    resources=[DatabricksServingEndpoint(endpoint_name="databricks-gpt-oss-20b")],
)
```

`log_model` calls `predict` once in the notebook, so set `HIGHFLAME_API_KEY` there first. Pass the
key to the endpoint through `environment_vars` as `{{secrets/<scope>/<key>}}`.

Serving sets environment variables at run time, so build the client on the first request, and send
the container's current credential with each call:

```python
w = WorkspaceClient()
client = OpenAI(
    base_url="https://gateway.highflame.ai/llm/v1",
    api_key="unused",
    default_headers={"X-Highflame-APIKey": os.environ["HIGHFLAME_API_KEY"]},
)

client.chat.completions.create(
    model="databricks-serving/databricks-gpt-oss-20b",
    messages=[...],
    extra_headers=w.config.authenticate(),
)
```

A model you did not declare is refused; a Unity Gateway model such as `system.ai.gpt-oss-20b`
returns 404 `does not exist`. To reach models you can't declare, give the agent a service
principal's OAuth client ID and secret through `environment_vars` and authenticate as that service
principal, as in a job.

## Step 4. Route MCP tool calls through the gateway

The MCP gateway does for tool calls what the AI gateway does for model calls. Databricks serverless
compute can reach it directly; if your workspace restricts outbound traffic from serverless compute
with a network policy, allow the Highflame gateway host.

1. In Studio, open **AI Gateway → MCP Servers → Register MCP Server**.
2. Enter a name and the server's URL, choose the transport (usually **Streamable HTTP**) and the
   auth mode the server needs, for example **No Auth** for a public server such as DeepWiki
   (`https://mcp.deepwiki.com/mcp`). Click **Register Server**.
3. Open the server, go to **Tools**, and enable the tools agents may use. A new server's tools
   start turned off, and the gateway lists only the ones you enable.
4. Point the agent's MCP client at the server's **Proxy URL** (on its **Overview** tab), with the
   Highflame API key in the `x-highflame-apikey` header. The server's **Connect** panel has a
   ready-made snippet.

Check it from a terminal:

```bash
curl -s "$HIGHFLAME_MCP_URL" \
  -H "x-highflame-apikey: $HIGHFLAME_API_KEY" \
  -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

The reply lists the tools you enabled. A tool call that a guardrail blocks returns an MCP error
result.

### Databricks managed MCP servers

Databricks' managed MCP servers can sit behind the gateway too:

| Server | URL |
| --- | --- |
| Sandbox (run Python or shell code) | `https://<workspace>/ai-gateway/mcp-services/system.ai.sandbox` |
| Genie space | `https://<workspace>/api/2.0/mcp/genie/<space-id>` |
| Unity Catalog functions in a schema | `https://<workspace>/api/2.0/mcp/functions/<catalog>/<schema>` |

Register each as above with **Bearer Token** auth; under **Custom Headers**, set `Authorization`
to `Bearer <token>`. The gateway uses that token to list the server's tools and call them.
Databricks endpoints also advertise OAuth, so enter the URL first, then choose **Bearer Token**, and
check that it is still selected before you save. If the server page later says it needs a per-user
identity, change it to **Bearer Token** on the server's **Settings** tab.

Every call through the server runs as the token's owner, so use a **service principal** with only
the grants agents need. Its OAuth token expires after an hour, so create a personal access token on
its behalf, with a lifetime you rotate before it ends:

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

> **Note:** On a workspace where no personal access token has been created yet, create one as a
> workspace admin first (**Settings → Developer → Access tokens**), then delete it. The two calls
> above then succeed.

The service principal needs the `workspace-access` and `databricks-sql-access` entitlements, plus
what each server reads:

- **Genie:** **Can Run** on the space, **Can Use** on its SQL warehouse, and `SELECT` on the
  space's tables.
- **Unity Catalog functions:** `USE CATALOG`, `USE SCHEMA` and `EXECUTE` on the functions.

The gateway checks tool arguments before they reach Databricks. With **Secrets Detection** on, a
key in the code an agent sends to the sandbox's `run_code` is replaced with `[REDACTED]` before it
runs.

## Step 5. Verify

1. Send the request from step 3. You get the model's reply, as you would from Databricks.
2. Open **Observatory** in Studio. The request appears, attributed to the agent's key.
3. To see a guardrail act, attach a policy such as **Secrets Detection** under
   **AI Gateway → Policies**, set it to `enforce`, and send a prompt that contains a sample secret:

   ```text
   Store these: aws_access_key_id=AKIAIOSFODNN7EXAMPLE aws_secret_access_key=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY
   ```

   The request does not reach Databricks. The gateway answers with HTTP 200 and a refusal message
   that names the policy.

## Step 6. One project per team and environment, one key per agent

Give each team its own Highflame project per environment (for example dev, staging and prod), and
set up steps 2 and 4 there: the providers, the MCP servers and the policies.

Give **each agent its own Highflame API key** rather than one key for the whole team. Every call is
then attributed to that agent, and you can turn one agent off without stopping the rest. Register
the agent in the team's project with the Python SDK, using a key that may register agents:

```python
import os

from highflame.zeroid import ZeroIDClient

identity = ZeroIDClient(api_key=os.environ["HIGHFLAME_API_KEY"])
registered = identity.agents.register(name="triage-agent", external_id="triage-agent")
agent_id = registered.agent.id
api_key = registered.api_key  # shown once: store it straight away
```

Store the key in the workspace's secret scope and give it only to that agent: through
`environment_vars` for a Model Serving agent, or read it with `dbutils.secrets.get` in a job or
notebook. [Guardrails in Databricks agents](../sdk/databricks-agents.md) shows the Model Serving
setup.

## Step 7. Turn an agent off

In Studio, open the agent and click **Deactivate**, or use the SDK:

```python
identity.agents.deactivate(agent_id)
```

The gateway and the guardrails API refuse the agent's calls within seconds. Deactivation revokes
the key; to bring the agent back, call `identity.agents.reactivate(agent_id)`, which issues a new
key, and store that.

> **Important:** Deactivating stops what goes through Highflame. With pass-through credentials the
> agent still holds its Databricks credential and can call Databricks directly. To stop it
> completely, also stop the serving endpoint or job in Databricks, or remove its grants.

---

# Notes

- **Databricks AI Gateway settings.** Rate limits, usage tracking and guardrails you set on
  Databricks serving endpoints keep working; Highflame sits in front of them.
- **Responses that carry reasoning.** Some Databricks models add a `reasoning_content` field to the
  message. The gateway passes it through unchanged.

# Next steps

- [Govern Databricks Apps agents without API keys](../agent-identity/databricks-apps/README.md):
  the keyless walkthrough, with the Agent Bricks and MLflow examples.
- [Guardrails in Databricks agents](../sdk/databricks-agents.md): check prompts and tool calls
  inside the agent's code.
- [Terraform for the Databricks side](../agent-identity/databricks-terraform/): team service
  principals and an optional limit on outbound traffic.
