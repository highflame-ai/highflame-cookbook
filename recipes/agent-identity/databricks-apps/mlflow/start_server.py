"""Serve agent.py with MLflow's agent server (POST /invocations and /responses)."""

from mlflow.genai.agent_server import AgentServer

import agent  # noqa: F401  (registers the @invoke and @stream handlers)

agent_server = AgentServer("ResponsesAgent")
app = agent_server.app

if __name__ == "__main__":
    agent_server.run(app_import_string="start_server:app")
