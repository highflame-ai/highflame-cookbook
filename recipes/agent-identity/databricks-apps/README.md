# Govern Databricks Apps agents without API keys

This guide shows how to put an agent that runs as a Databricks App, including an Agent Bricks
agent, under Highflame: its model calls, its tool calls and the steps inside the agent. The agent
uses the identity Databricks already gives every App, its service principal, to sign in to
Highflame. There is no Highflame API key to store, and the App holds no Databricks token for its
models.

```text
Databricks App (runs as its own service principal)
   │
   ├─ 1. signs in to Highflame with its Databricks identity ──► a short-lived Highflame token
   ├─ 2. model calls ──► Highflame AI gateway ──► Databricks model, called as the team's
   │                     (policies, guardrails)    service principal
   ├─ 3. tool calls  ──► Highflame MCP gateway ──► Genie, Unity Catalog functions, other MCP servers
   └─ 4. guardrails check each step inside the agent (LangGraph middleware)
```

Each App becomes its own agent in Highflame Studio. You approve it into a team's project, its
policies apply to every call it makes, and you can turn it off from Studio at any time.

## Requirements

- A Databricks workspace with Databricks Apps, and the
  [Databricks CLI](https://docs.databricks.com/aws/en/dev-tools/cli/install).
- A Highflame organization, with a project for the team that owns the agent. You need to be a
  project admin, and an organization admin for step 2 (the organization owner, on Admin images that
  predate ADR 0044 release 6's role migration).
- Python 3.11 or later and `highflame>=1.2.0`.

## Step 1: Prepare the workspace

Apply the [`databricks-terraform`](../databricks-terraform/) module once per workspace. It creates:

- **A service principal per team.** Highflame calls Databricks as this principal on behalf of the
  team's agents. Grant it the models, Genie spaces and functions those agents may use.
- **A read-only discovery principal**, so Highflame can list the workspace's agents.

The module's `studio_steps` output prints the values for the next step.

## Step 2: Connect the workspace in Highflame Studio

1. **Connect discovery.** In [Highflame Studio](https://studio.highflame.ai), open **Settings →
   Identity providers → Connect provider → Databricks** and enter the discovery principal's
   client id and an OAuth secret for it. The first sync lists the workspace's Apps under
   **Registry → Unmanaged**.
2. **Trust the workspace's identities** (organization admin; the organization owner, on Admin images
   that predate ADR 0044 release 6's role migration). The sync also adds the workspace
   to **Trusted issuers**, turned off. Open it, click **Verify** to turn it on, and set
   **First contact** to **Discover**. An App that signs in for the first time is then registered
   for your approval instead of being refused outright.
3. **Add a keyless Databricks provider** to the team's project. It exchanges the agent's
   Highflame token for the team's service principal, so no Databricks credential is stored. Ask
   Highflame to add it, with these values:

   | Setting | Value |
   | --- | --- |
   | Base URL | `https://<workspace>/ai-gateway/mlflow/v1` for `system.ai.*` models, or `https://<workspace>/serving-endpoints` for serving endpoints |
   | Token endpoint | `https://<workspace>/oidc/v1/token` |
   | Client id | the team's service principal, from the module's `data_principals` output |

   Agents then call its models as `databricks/<model>`, for example
   `databricks/system.ai.gpt-oss-120b`.
   A keyless App sends no provider key, so it can use only providers that Highflame signs in to
   for it, such as this one. Models on Amazon Bedrock are not available to keyless Apps yet.
4. **Register the MCP servers** the agents may use under **MCP Gateway** in the project. Agents
   refer to them by name. For Genie and Unity Catalog functions, see
   [Databricks managed MCP servers](../../ai-gateway/databricks.md#databricks-managed-mcp-servers).
5. **Turn on guardrails.** Under **AI Gateway → Policies** and **Custom Agents → Policies**,
   enable at least prompt-injection and secrets detection, in **Enforce** mode.

## Step 3: Build the agent

The agent needs only the Highflame SDK. Databricks Apps injects `DATABRICKS_HOST`,
`DATABRICKS_CLIENT_ID` and `DATABRICKS_CLIENT_SECRET`, which the SDK uses to sign in. Follow one
of these:

- [**An Agent Bricks agent**](agent-bricks/): change Databricks' LangGraph template in five
  places, then deploy with `agentbricks deploy`.
- [**An MLflow agent**](mlflow/): a complete App, ready to deploy with `databricks apps deploy`.

## Step 4: Approve the agent

The App's first sign-in registers it in Highflame, and it answers every request with *This agent
is waiting for approval in Highflame.* until you approve it:

1. In Studio, open **Registry → Unmanaged**. A new App is listed by its service principal's
   application id until discovery next syncs its name. To look it up:

   ```bash
   databricks apps get <app-name> -o json | jq -r .service_principal_client_id
   ```

2. Adopt it into the team's project, and activate it.

The SDK signs in again a minute later, and the agent answers normally from then on.

## Step 5: Verify

Send the agent a request. For an Agent Bricks agent:

```bash
agentbricks endpoint invoke <app-name> --path /api/invocations --json \
  '{"id":"'$(uuidgen)'","session_id":"'$(uuidgen)'","input":[{"role":"user","content":"hi"}]}'
```

For the MLflow agent, `POST` to `https://<app-url>/invocations` with a Databricks token:

```bash
curl -s https://<app-url>/invocations \
  -H "Authorization: Bearer $(databricks auth token | jq -r .access_token)" \
  -H "Content-Type: application/json" \
  -d '{"input":[{"role":"user","content":"hi"}]}'
```

Then check:

| Try | Expect |
| --- | --- |
| A normal question | An answer. The call appears in Studio under the agent, with its model and tokens |
| A question that needs a tool | The agent calls the tool through the MCP gateway; the call appears in Studio |
| A prompt-injection attempt, or a secret in the prompt | A refusal. Agent Bricks: *Blocked by Highflame (request …)*. MLflow agent: the gateway's refusal, naming the policy |

## Turn an agent off

In Studio, open the agent under **Registry** and click **Deactivate**. Its calls are refused
straight away and it can't sign in again; it answers *Blocked by Highflame (HTTP 401).* or
*Highflame refused this agent's sign-in.* Click **Activate** to turn it back on. Nothing changes
in Databricks.

## Close the direct path to models

Highflame governs the calls that go through it. Because the gateway calls Databricks as the
team's service principal, the App's own principal doesn't need access to models. Remove its
workspace entitlements and grant it nothing in Unity Catalog:

```bash
SP_ID=$(databricks service-principals list -o json \
  --filter "applicationId eq \"$(databricks apps get <app-name> -o json | jq -r .service_principal_client_id)\"" \
  | jq -r '.[0].id')
databricks service-principals patch "$SP_ID" --json '{
  "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
  "Operations": [
    {"op": "remove", "path": "entitlements[value eq \"workspace-access\"]"},
    {"op": "remove", "path": "entitlements[value eq \"databricks-sql-access\"]"}
  ]}'
```

Databricks then refuses the App's direct model calls with `403`, while its calls through
Highflame keep working. This fits Apps that use no other Databricks APIs, such as the MLflow
agent. An Agent Bricks agent keeps its entitlements, because its memory, session store and
tracing call Databricks as the App.

To limit which internet hosts serverless code can reach, such as external model providers, use
the module's `egress_allowed_hosts` setting.

## Clean up

```bash
agentbricks deployments delete <app-name> --delete-source   # Agent Bricks
databricks apps delete my-mlflow-agent                         # MLflow agent
```

Then deactivate the agent in Studio.

## Next steps

- [Route model calls through the AI gateway](../../ai-gateway/databricks.md), including code that
  doesn't run as a Databricks App.
- [Guardrails inside Databricks agents](../../sdk/databricks-agents.md), including Model Serving.
- [The Databricks Terraform module](../databricks-terraform/).
