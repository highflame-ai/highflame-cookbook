# Build an MLflow agent on Databricks Apps that signs in to Highflame

Do the workspace setup in the [overview](../README.md) first.

This folder is a complete App: an MLflow `ResponsesAgent` served by MLflow's agent
server on `POST /invocations` and `POST /responses`. It calls its model through the AI gateway
with the OpenAI client, and its tools through the MCP gateway with the MCP client.

| File | What it does |
| --- | --- |
| [`agent.py`](agent.py) | Signs in, runs the tool-calling loop, and turns a refusal into a normal reply |
| [`start_server.py`](start_server.py) | Serves the agent with MLflow's `AgentServer` |
| [`app.yaml`](app.yaml) | The model (`HIGHFLAME_MODEL`) and MCP servers (`HIGHFLAME_MCP_SERVERS`) |
| [`requirements.txt`](requirements.txt) | `highflame`, `mlflow`, `openai`, `mcp` |

## Requirements

- The workspace and project set up as in the [overview](../README.md#step-1-prepare-the-workspace).
- Python 3.11 or later and the Databricks CLI.

## Run it locally

Locally, the agent signs in as a service principal you give it, which Highflame registers for
approval just as it does an App.

```bash
pip install -r requirements.txt
export DATABRICKS_HOST=https://<workspace> DATABRICKS_CLIENT_ID=<application-id> \
       DATABRICKS_CLIENT_SECRET=<oauth-secret> HIGHFLAME_MODEL=databricks/system.ai.gpt-oss-120b
python start_server.py
```

In another terminal:

```bash
curl -s localhost:8000/invocations -H "Content-Type: application/json" \
  -d '{"input":[{"role":"user","content":"hi"}]}'
```

## Deploy it as an App

Set the model and MCP servers in `app.yaml`, then deploy:

```bash
databricks apps create my-mlflow-agent
databricks sync . /Workspace/Users/<you>/my-mlflow-agent
databricks apps deploy my-mlflow-agent \
  --source-code-path /Workspace/Users/<you>/my-mlflow-agent
```

Guardrails for this agent run in the gateways, configured in the project's policies.

## Next steps

[Approve the agent, verify it and turn it off](../README.md#step-4-approve-the-agent).
