# Agent identity · agents with their own identity, authorization, guardrails and telemetry

**The value:** *"Our agents all run on one shared service key. When something goes wrong we
can't tell which agent did it, we can't give one agent less access than another, and we
can't revoke one without revoking all of them."*

This recipe gives an agent four things from Highflame, then scales the same model to a team of
agents. It ships for two toolkits, [LangGraph](https://langchain-ai.github.io/langgraph/) and
[AWS Strands](https://strandsagents.com), and the LangGraph version comes in two forms: the SDK
middleware inside the agent, or the AI gateway in front of the model. Pick the one you already
use; the four pillars below are identical in all of them.

1. **Agent identity.** Each agent is registered with Highflame and runs on its own key.
   Every decision Highflame makes is recorded against *that agent*.
2. **Agent authorization.** Your policies decide what each agent may do, per call and per tool,
   and each refusal names the policy that made it. A credential handed to another agent says
   who acts and for whom; it does not carry permissions of its own.
3. **Agent runtime guardrails.** Each user prompt, tool call, tool result and model reply goes
   to Highflame before it proceeds, so prompt injection, data leaks and unsafe replies are
   stopped in flight.
4. **Agent telemetry.** Your OpenTelemetry spans and Highflame's decisions share one trace.
   Each decision carries a request ID, the policies that decided it, the signals that fired
   and, when the request asks for them, every detector that ran.

The **Multi-Agent** half turns the agent into an orchestrator that issues each specialist a
short-lived credential of its own. Every decision is attributed to the specialist that caused
it, and revoking the orchestrator revokes the whole team.

---

## Which deployment?

Any of them. These notebooks talk to a Highflame deployment over its public API, so the hosted
service, your own dev or production deployment, and a self-hosted stack are all the same to
them — you point at one by setting `HIGHFLAME_BASE_URL` and `HIGHFLAME_IDENTITY_URL`, and
everything below is unchanged. The recipe is run against both a hosted tenant and a self-hosted
deployment.

On a self-hosted deployment, these notebooks need AuthN v1.25.0 or later. Earlier versions
default to older scope rules, which refuse a delegation that names no scope.

---

## Set it up in Studio

1. **Register an identity in Studio, and copy its key.** [Highflame Studio](https://studio.highflame.ai)
   → **Registry** → **Agents** → **Inventory** → **Register Identity**. The key starts with
   `zid_sk_` and is shown once, on creation, so copy it then.

   An identity's authority ceiling is the **credential policy** attached to it at registration.
   Create the policy first (**Registry** → **Policies** → **Create Policy**), then pick it when
   you register the identity. One identity serves every notebook:

   | Setting | Value |
   | --- | --- |
   | Type and sub type | `agent`, `orchestrator` |
   | Trust level | **First Party** |
   | Credential policy: grant types | **API Key**, **Client Credentials**, **JWT Bearer**, **Token Exchange** |
   | Credential policy: scopes | none; leave the field empty |

   This identity **is** the orchestrator: its own key registers the specialists and delegates to
   them. The registrations are attributed to this identity rather than to a shared key, which is
   the same principle the rest of the recipe demonstrates. The agents it registers get its
   credential policy and cannot be registered above its trust level, and that sets the rest:

   - **First Party**, because the notebooks register their specialists as First Party. With
     Unverified, the first registration fails with
     `422 trust_level first_party is above the parent's unverified`.
   - **Token Exchange and JWT Bearer**, because the specialists receive delegated credentials and
     the interventions notebook signs an agent in with its own key. A new policy allows only API
     Key and Client Credentials, and the first delegation then fails with
     `grant type token_exchange is not permitted by policy`.
   - **No scopes**, because nothing in the recipe asks for one (see *Delegation names no scope*
     below).
2. **Deploy the guardrail policy templates from Studio.** Highflame ships its guardrails as
   templates and enforces nothing until you deploy them. In Studio → **Guardrails** →
   **Policies**, deploy from the template catalog:

   | Template | Mode | Why |
   | --- | --- | --- |
   | **Structural PII** (`privacy.defaults`) | enforce | The blocked-prompt step in the LangGraph and Strands notebooks leaks a card number and a national ID. PII of that shape is matched by deterministic pattern detectors, which run on every deployment. |
   | **Secrets Detection** (`data-protection.defaults`) | monitor | The telemetry step in the LangGraph and Strands notebooks leaks an API key. In monitor mode it is observed and recorded, not blocked, which is what that step demonstrates. |

   The gateway notebook is decided by the **AI Gateway** product's policies instead: deploy the
   same two from Studio → **AI Gateway** → **Policies** (its Secrets Detection template is
   `data-protection.secrets`). Policies belong to a product, so the Guardrails set does not
   apply to gateway traffic and this set does not apply to the middleware path.

   Leave the **Default Behavior** strip at the top of Custom Agents → Policies at *Allow by
   default*. Tool results and model replies are permitted by that setting rather than by any
   template, so with it switched to Fail Close the first guarded turn is refused with no policy
   named. For the gateway notebook, open AI Gateway → Policies in Studio once before the first
   run; if the setup cell's first model call is refused as `Security policy violation`, that page
   has not been opened for this project yet.

   Deploy from the UI rather than seeding by script: the deployment is then recorded, attributed
   and reversible like any other policy change. None of the notebooks relies on Injection &
   Jailbreak Detection: it is a model, so a deployment without the detector model servers allows
   the attempt through and a step built on it demonstrates nothing.
3. **Allow-list what the agent may do.** Open the identity in Studio's Registry, go to
   its **Policies** page, switch **Access** to **Enforcing**, and add two grants: **Send prompts →
   Allow** with an expiry date past your last planned run, and **Call tool →** `lookup_order`, `search_kb`, `ask_orders_specialist`,
   `ask_kb_specialist` (leave the MCP server field empty — these are local tools). Every action is
   locked once enforcement is on, so this ledger is the complete list of what the agent may do;
   `delete_order` is deliberately not on it, and that is what refuses it in the authorization step.
   Send prompts is the grant people forget: without it the first turn is refused. Studio refuses a
   Send prompts allow with no expiry or condition, because it would allow every prompt; once the
   expiry passes, every prompt is refused again.
   It also warns that with no **Connect to MCP server** rule no MCP server can be opened; these
   notebooks use only local tools, so leave that rule out. Only this agent
   is switched to Enforcing; the specialists registered from code keep the default Access
   setting, so they are unaffected. Skip this step and the authorization cell reports the other
   state honestly — the tool ran, and it says so. In the Strands Swarm notebook the Studio identity
   only delegates and needs no grants; the notebook lists the optional grants for each specialist it
   registers, including `handoff_to_agent`.

## Set up a model

**LangGraph notebooks.** Two notebooks, two places for the model call.

| Notebook | What you set | What you get |
| --- | --- | --- |
| `langgraph_agent_identity`, straight to the provider | `OPENAI_API_KEY` (and `OPENAI_BASE_URL` for any OpenAI-compatible server), `MODEL_ID` | The four pillars, from the SDK middleware inside the agent. The model call itself is not governed. |
| `langgraph_gateway_agent_identity`, through the gateway | `HIGHFLAME_GATEWAY_BASE_URL`, `PROVIDER_API_KEY`, `GATEWAY_MODEL_ID` | The four pillars, from the gateway in front of the model, with no Highflame code in the agent. The model call is inspected and recorded too, attributed to the calling agent; whether it can be *refused* depends on the policies attached to the AI Gateway product. |

The gateway needs no key of its own. Two credentials travel in two headers and are not
interchangeable. `X-Highflame-APIKey` says who is calling, and the notebook fills it with the
**acting agent's** key — or `X-Highflame-Token` when the acting agent holds a delegated
credential — so the gateway's record of the model call names the same agent as the guardrail
decisions. `Authorization: Bearer` is forwarded upstream, so it carries `PROVIDER_API_KEY` and
never a Highflame credential.

The gateway is bring-your-own-key for OpenAI-compatible providers: it injects no provider key of
its own, so `PROVIDER_API_KEY` is required. Omit it and the provider answers
`401 You didn't provide an API key`. A model inside your network that takes no key still needs
a value there; any non-empty string will do.

The gateway speaks the OpenAI API, so the same variables point the notebook at a model served
inside your own network, which is what makes the recipe work with no internet access.
`GATEWAY_MODEL_ID` names the model as the gateway does, `provider/model`, and defaults to
`openai/gpt-4o-mini`; a model behind an OpenAI-compatible server is `openai/<its name>`.

**Strands notebooks, on AWS Bedrock.**

- Credentials that can call Amazon Bedrock, through the normal boto3 chain. An SSO profile
  works: `aws sso login --profile <name>` and set `AWS_PROFILE=<name>`.
- Model access for Strands' default Bedrock model in your region, or set `BEDROCK_MODEL_ID`.
- *Optional:* an IAM role with Bedrock invoke permissions that your principal may assume.
  With `AGENT_ROLE_ARN` set, each agent assumes it under its own identity name, so
  CloudTrail attributes model calls to the same agent Highflame does.
- *Optional:* an S3 bucket for `SESSION_BUCKET`, to persist the multi-agent conversation
  under the same id Highflame uses for its decisions.

## On Databricks Apps, with no API keys

[`databricks-apps/`](databricks-apps/) puts Agent Bricks and MLflow agents running as Databricks Apps under Highflame. Each App signs in with the service principal Databricks gives it, calls its model through the AI gateway and its tools through the MCP gateway, and is approved, governed and turned off per agent in Highflame Studio. [`databricks-terraform/`](databricks-terraform/) prepares the workspace.

## On Amazon Bedrock AgentCore, with no Highflame code

[`agentcore-config-only/`](agentcore-config-only/) deploys an ordinary Strands agent to AgentCore and governs it through configuration alone: AgentCore Identity gets the agent's Highflame token with the runtime's own AWS role, and the agent imports nothing from Highflame. It shows discovery and adoption, first contact, a guardrail block, a tool-policy block and Observatory attribution, with a smoke test.

## Five notebooks

| Notebook | Toolkit | Pattern | What it adds |
| --- | --- | --- | --- |
| [`langgraph_agent_identity.ipynb`](langgraph_agent_identity.ipynb) | LangGraph | One agent, then an orchestrator calling specialists as tools | The four pillars on a single agent; delegated credentials per specialist. Runs against a self-hosted deployment and your own model by setting three variables |
| [`langgraph_gateway_agent_identity.ipynb`](langgraph_gateway_agent_identity.ipynb) | LangGraph + AI gateway | The same two patterns, with every model call routed through the Highflame AI gateway | No Highflame code in the agent. The gateway checks the prompt, each tool call, each tool result and the reply, and the model call itself; each specialist presents its delegated credential to the gateway, so attribution stays exact |
| [`strands_bedrock_agent_identity.ipynb`](strands_bedrock_agent_identity.ipynb) | Strands | `langgraph_agent_identity`, section for section, on Amazon Bedrock with Strands hooks | The same Studio identity and setup. Per-agent IAM roles, so CloudTrail attributes the model calls to the same agent Highflame does |
| [`strands_swarm_a2a_agent_identity.ipynb`](strands_swarm_a2a_agent_identity.ipynb) | Strands | A [Swarm](https://strandsagents.com/docs/user-guide/concepts/multi-agent/swarm/) of specialists that hand off to each other, plus a remote agent served over [A2A](https://strandsagents.com/docs/user-guide/concepts/multi-agent/agent-to-agent/) | The Studio identity as team lead. Hand-offs pass the same hooks as tool calls; the remote agent verifies the caller's Highflame credential at its front door (`401` without a live one) and runs its own guardrails as itself |
| [`strands_interventions_and_agent_keys.ipynb`](strands_interventions_and_agent_keys.ipynb) | Strands | One agent under Strands' native `HighflameIntervention`, plus the decisions and key calls of SDK 0.6.0 | A prompt, a tool call and a tool result refused without an exception; a real `defer` returned as a decision (one Cedar policy to paste); `step_up` explained; `agents.update(public_key_pem=...)` gives a keyless agent its delegation key; the person grants `exchange_id_token` and `redeem_id_jag`, which skip on the hosted service |

Read the row that matches your toolkit. The Strands notebooks are in order: the second and third
assume the first.

## Run the proof

```bash
cd recipes/agent-identity
cp .env.example .env            # a model credential: OPENAI_API_KEY, or the gateway variables;
                                # AWS_PROFILE for Strands. Every notebook prompts for
                                # HIGHFLAME_API_KEY when unset, so the key stays out of its saved
                                # output; set it here to skip the prompt.
pip install -r requirements.txt
jupyter lab                     # open any of the five notebooks
```

Run the cells top to bottom. What you'll see:

| Step | What happens |
| --- | --- |
| Connect as the agent | The Studio-registered agent, nothing registered from code; `whoami()` shows the agent acting as itself. The Strands notebooks first check the AWS credentials |
| Ask about an order | The agent answers through its tools; every check is allowed |
| Ask it to delete an order | Refused by the allow-list before the tool body runs: `Authorization Grants — call_tool`. Without the allow-list the cell says the tool ran, and whether it actually did |
| Leak a card number | Refused before the model is called, naming the policy: `Refused by Highflame: Enterprise Policies Triggered: privacy.defaults` |
| Telemetry | One line per span; one decision's request ID, the policies that decided it, the signals that fired, and its attribution |
| Multi-agent | The orchestrator delegates to two specialists; the delegated credential is verified and its claims shown. Optionally, deactivate a specialist in Studio and watch its still-valid credential be refused |
| Clean up | The identities created by this run are deactivated; the Studio-registered agent is left alone |

In the gateway notebook a refusal arrives as the model's reply — a completion whose id starts
with `chatcmpl-blocked-` and whose text names the policy — rather than as a raised
`BlockedError`, so an unmodified OpenAI client keeps working; a refused tool call is the reply
that asked for it, so the tool never runs. Its telemetry step reads the decisions back from
Observatory, one row per check, instead of printing one decision inline.

The A2A server in the second notebook listens on `127.0.0.1:9910`; set `A2A_PORT` in `.env` to change it.

The smoke test covers the Highflame half without AWS:

```bash
python smoke_test.py            # registers, delegates, guards, verifies, sets a key, cleans up
```

## Notes

- **Sessions.** Each step uses its own `session_id`. Highflame scores risk across the turns
  of a conversation, so an injection attempt should not share a session with the ordinary
  requests that follow it. Through the gateway each request is recorded under a session of its
  own: the LangGraph `thread_id` is not forwarded, so decisions and transcript are joined by
  agent and time rather than by one identifier.
- **`await` in the notebook.** Cells call `await agent.invoke_async(...)` (Strands) or
  `await agent.ainvoke(...)` (LangGraph) because Jupyter already runs an event loop.
- **One conversation per Strands agent.** A Strands `Agent` keeps its conversation for as long as
  the object lives, so the Strands notebooks build a fresh agent (or swarm) for each conversation,
  the way a LangGraph `thread_id` separates them.
- **LangGraph guards from every entrypoint, but pick the one that suits your caller.**
  `invoke`, `stream` and `batch` guard the same as `ainvoke` and `astream` (fixed in
  `highflame` 0.3.25; before that the synchronous ones raised
  `InvalidUpdateError: Expected dict, got <coroutine object>` and guarded nothing, see
  highflame-ai/highflame-sdk#161). The synchronous ones make blocking calls, so use
  `ainvoke` from an async service and inside a notebook, where a loop is already running.
- **List `HighflameMiddleware` last.** With other LangGraph middleware, put it last in
  `middleware=[...]` so retry and fallback middleware wrap it and each model call is checked under
  the model that actually runs (this matters from `highflame` 0.8, where the guards run inside the
  model call).
- **Cost in an agent loop.** A turn that uses one tool calls the model twice, so the prompt is
  evaluated twice. Pass `optimize=True` to the middleware or hooks to run only the detectors your
  active policies reference. The notebooks leave it off so every detector shows up in the
  telemetry section.
- **Delegation names no scope.** The specialists are registered without scopes and the
  orchestrator requests none. The delegated credential carries who acts and for whom (the actor
  chain), and what each agent may do is decided per call by the project's guardrail policies.
- **Bedrock Guardrails** can run alongside Highflame. They filter model input and output;
  Highflame decides per agent identity and also covers tool calls and results. The notebook
  leaves them off so every block you see comes from one place.
