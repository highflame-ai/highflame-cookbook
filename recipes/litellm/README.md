# Highflame + LiteLLM (compose, don't replace)

You already run **LiteLLM**. You like it — it does routing, fallbacks, budgets, retries.
You do **not** want to rip it out to adopt Highflame. Good: you shouldn't have to.

This recipe shows the two honest ways to add Highflame's guardrails, policy enforcement,
and identity/observability to a stack that already has LiteLLM in it — and exactly when
to pick each.

> **Why not "just set LiteLLM's base URL to Highflame"?** Because that makes *us* do the
> routing and turns LiteLLM into a pass-through — i.e. it asks you to replace LiteLLM.
> That's the wrong ask for an existing LiteLLM user. The two modes below keep LiteLLM
> doing its job.

| | **Mode A — Firehog upstream** | **Mode B — Shield guardrail hook** |
| --- | --- | --- |
| **Idea** | Add Highflame's gateway as *one more provider* in your `model_list`. Route the traffic you want secured through it. | Keep LiteLLM calling every provider directly. Add a guardrail that consults Highflame Shield pre/post. |
| **You keep LiteLLM doing** | routing, fallbacks, budgets — across all providers, including the Highflame one | routing, fallbacks, budgets, *and* all provider calls |
| **Highflame sees** | full request/response for routed traffic → enforce + redact + traces + identity | prompts, responses (incl. streamed), tool calls, and MCP tool calls/results → allow/deny/redact |
| **Code** | **zero** — pure LiteLLM config | a small `CustomGuardrail` class (uses the SDK to mint its JWT) |
| **Pick when** | you're happy to send the secured routes through the gateway (recommended default) | you can't/won't reroute provider traffic and only want a policy verdict |

Both satisfy the same goal — *"if LiteLLM's already in use, integrate Shield, that's it."*
Mode A integrates Shield **transparently**; Mode B integrates it as an **explicit hook**.

---

## Prerequisites

```bash
cp .env.example .env      # fill in your keys
pip install -r requirements.txt
```

> **Detection ≠ blocking — read this before you conclude "nothing is blocked."**
> Shield's detectors always run and always emit signals, but whether a detection
> *blocks* is decided by your tenant's policies. A fresh/eval tenant often ships with
> a permissive baseline or the injection policy in **monitor** mode, so an injection
> comes back `decision="allow"` **with** critical signals and a `policy_reason` naming
> the policy that fired — detection is working; enforcement just isn't on. To make it
> block, set the relevant policy to **enforce** mode in Studio → Custom Agents → Policies
> (or confirm mode with the guard response's `effective_mode` / `actual_decision`
> fields). Every "blocked" example below assumes enforce-mode policies.

You need:

- `HIGHFLAME_API_KEY` — an AI Gateway key (`zid_sk_…`). In Studio, open **Access Keys** near the
  bottom of the sidebar, click **Create Access Key**, and attach it to **AI Gateway**.
- A provider key you already use, e.g. `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`.

Endpoints default to prod/SaaS:

| Var | Default | What |
| --- | --- | --- |
| `HIGHFLAME_GATEWAY_URL` | `https://gateway.highflame.ai/llm/v1` | Firehog LLM dispatch, OpenAI-compatible |
| `HIGHFLAME_BASE_URL` | `https://api.highflame.ai` | Shield/SDK base (guard at `/v1/shield/guard`) |
| `HIGHFLAME_TOKEN_URL` | `https://auth.highflame.ai/oauth2/token` | AuthN key→JWT exchange (Mode B) |

> **Note the `/llm` in the gateway URL.** Firehog serves its OpenAI-compatible LLM
> dispatch under `/llm/{*rest}` — your SDK's base URL is `<host>/llm/v1`, and the SDK
> appends `/chat/completions` etc. Pointing at `<host>/v1` returns 404.
> If you override `HIGHFLAME_BASE_URL` to a non-SaaS environment (dev, self-hosted),
> you must also override `HIGHFLAME_TOKEN_URL` — the SDK does not derive it.

---

## Mode A — Firehog as an upstream provider

### The one gotcha: double the provider prefix

Firehog routes by a **`{provider}/{model}`** model string and strips the prefix before
calling upstream (e.g. `openai/gpt-4o` → calls OpenAI with `gpt-4o`).

LiteLLM *also* uses a leading `provider/` to pick its transport, and **strips its own
prefix** before sending the body. So if you write `model: openai/gpt-4o`, LiteLLM sends
the body `model: gpt-4o` and Firehog no longer knows the provider.

**Fix: double-prefix.** Write `openai/openai/gpt-4o`:

```
openai/ openai/gpt-4o
└─┬──┘ └────┬───────┘
  │         └─ what LiteLLM puts in the request body → Firehog sees "openai/gpt-4o" ✓
  └─ tells LiteLLM "use the OpenAI-compatible transport to api_base"
```

For Anthropic *through* Firehog: `openai/anthropic/claude-opus-4-8` (LiteLLM speaks
OpenAI to Firehog; Firehog translates to the Anthropic Messages API).

### Two providers in one `model_list` (LiteLLM proxy)

See [`mode_a_litellm_proxy_config.yaml`](mode_a_litellm_proxy_config.yaml). Start it with:

```bash
litellm --config mode_a_litellm_proxy_config.yaml
# your apps now call gpt-4o-secured / claude-secured on localhost:4000,
# LiteLLM routes them through Firehog, Shield enforces inline.
```

### Or the LiteLLM SDK directly

See [`mode_a_firehog_upstream.py`](mode_a_firehog_upstream.py) for a runnable demo that
sends a benign prompt (passes) and a prompt-injection attempt (blocked by policy at the
gateway). Run it:

```bash
python mode_a_firehog_upstream.py
```

The key call:

```python
import litellm, os

resp = litellm.completion(
    model="openai/openai/gpt-4o",                       # double-prefix (see above)
    api_base=os.environ["HIGHFLAME_GATEWAY_URL"],       # https://gateway.highflame.ai/llm/v1
    api_key=os.environ["OPENAI_API_KEY"],               # rides through to OpenAI as the provider key
    extra_headers={"X-Highflame-APIKey": os.environ["HIGHFLAME_API_KEY"]},  # tenant + policy
    messages=[{"role": "user", "content": "Hello!"}],
)
```

A policy **deny** does not raise. The gateway returns it as an ordinary HTTP 200
completion whose text gives the reason (`Highflame Security: Prompt blocked: …`), so an
agent shows the reason instead of crashing. Two markers tell a block from a model answer,
and both reach LiteLLM SDK callers and LiteLLM proxy clients:

| Marker | LiteLLM SDK | LiteLLM proxy client |
| --- | --- | --- |
| `x-highflame-policy-decision: deny` | `resp._hidden_params["additional_headers"]["llm_provider-x-highflame-policy-decision"]` | response header `llm_provider-x-highflame-policy-decision: deny` |
| completion id that starts with `chatcmpl-blocked-`, or `chatcmpl-validation-error-` when the gateway could not validate the request | `resp.id` | `id` in the JSON body |

The demo's `blocked_by_highflame(resp)` checks both. Only a policy rule that sets
`@reject_status` turns a deny into an HTTP error, which LiteLLM raises as an exception.

---

## Mode B — Shield as a LiteLLM guardrail hook

> **Deploying this into a LiteLLM proxy you already run?** Work through
> [`mode_b_deploy_and_test.ipynb`](mode_b_deploy_and_test.ipynb). It builds the gateway image,
> wires the config, proves the guardrail is actually consulted, and runs twelve attack scenarios
> (injection, multi-turn jailbreak, poisoned tool definition, leaked tool result, streaming) against
> the running proxy.

When you want LiteLLM to keep making every provider call itself and only ask Highflame
*"is this allowed?"*, register a guardrail. Shield's guard endpoint takes a **JWT**, not a
raw API key — so the hook uses the Highflame SDK, which mints and refreshes the JWT from
your `HIGHFLAME_API_KEY` automatically.

See [`mode_b_shield_guardrail.py`](mode_b_shield_guardrail.py). It defines
`HighflameGuardrail(CustomGuardrail)` implementing LiteLLM's **unified
`apply_guardrail` interface** (litellm ≥ 1.96) — one method that LiteLLM invokes
with the extracted texts and tool calls from every endpoint shape, so the same
class covers all four inspection points of an existing LiteLLM deployment:

| LiteLLM `mode:` | Traffic inspected | Shield evaluation |
| --- | --- | --- |
| `pre_call` | prompt text sent to the LLM — including the **results of locally-executed agent tools** (`role: "tool"` messages) — and the **tool definitions** (`tools=[...]`) | `process_prompt` per text segment; `call_tool` per unique tool definition (poisoning check, hash-deduped) |
| `post_call` | response text — **streaming included** — and the tool calls the model wants to make | `process_prompt` on the response; `call_tool` per tool call |
| `pre_mcp_call` | MCP tool name + arguments, before execution | `call_tool` |
| `post_mcp_call` | MCP tool result text, before it reaches the client | `process_prompt` (response) |

Decision mapping: `allow` proceeds; `modify` writes Shield's PII-redacted text back
(LiteLLM logs it as a mask); `deny` / `step_up` / `defer` reject the call with a 400.

### Local (client-executed) agent tools

Coding agents execute their tools — shell commands, file edits — on the client, not
in the proxy. Both halves of that loop still transit LiteLLM, and both are covered:

1. **Before execution**: the model *proposes* the tool call in its response. `post_call`
   evaluates it (`call_tool`) — a deny rejects the response, so the agent never
   receives the call. For streams, LiteLLM runs a mandatory end-of-stream block
   inspection over the assembled tool calls; note the raw tool-call deltas have
   already reached a streaming client by then, so this blocks agents that (correctly)
   wait for the stream to finish before executing.
2. **After execution**: the tool's output rides back in the next request's
   `role: "tool"` messages — `pre_call` scans it, so secrets or poisoned content a
   tool pulled in are caught before they reach the model.

Historical `tool_calls` in the resent conversation are *not* re-evaluated each turn
(they were checked when proposed). For the text side of that same problem, enable
**incremental session scanning** — coding agents resend the whole conversation every
turn, and this skips segments already scanned in the session:

```yaml
guardrails:
  - guardrail_name: highflame
    litellm_params:
      guardrail: mode_b_shield_guardrail.HighflameGuardrail
      mode: [pre_call, post_call, pre_mcp_call, post_mcp_call]
      only_scan_new_messages: true   # needs a session id on requests
                                     # (litellm_session_id or metadata.session_id);
                                     # skips Shield redaction write-back by design
```

Wire it into the LiteLLM proxy:

```yaml
# mode_b_litellm_proxy_config.yaml
guardrails:
  - guardrail_name: highflame
    litellm_params:
      guardrail: mode_b_shield_guardrail.HighflameGuardrail
      mode: [pre_call, post_call, pre_mcp_call, post_mcp_call]
      default_on: true   # ⚠️ REQUIRED — see below
```

> **⚠️ `default_on: true` is mandatory for always-on enforcement.** LiteLLM guardrails
> are opt-in *per request* by default: without `default_on`, a guardrail runs **only**
> when the caller adds `"guardrails": ["highflame"]` to the request body — every other
> request passes through **unguarded and silently**. A proxy that omits this looks
> guarded (the guardrail loads and logs) but enforces nothing. Verify with a control
> test: point `HIGHFLAME_TOKEN_URL` at an unreachable host and confirm a plain request
> *fails* (guardrail consulted) rather than sailing through to the provider.
>
> Start the proxy **from this directory** so `mode_b_shield_guardrail` and `.env`
> resolve. The proxy extra (`pip install 'litellm[proxy]'`) currently needs
> `fastapi<0.140` alongside litellm 1.96.x — a newer fastapi raises
> `ImportError: get_flat_dependant` on startup.

If the proxy also fronts MCP servers via LiteLLM's MCP gateway (`mcp_servers:` in the
same config), the `*_mcp_call` modes inspect that traffic with no extra code.

> **Note — MCP tools are inspected at two points by design.** With all four modes on,
> an MCP tool call is evaluated twice: once when the model *proposes* it (`post_call`,
> blocking the proposal before the client acts) and again when it *executes* through
> the MCP gateway (`pre_mcp_call`, the authoritative gate — it also catches calls the
> model never proposed). Likewise the tool result is scanned at `post_mcp_call` and
> again on the next turn's `pre_call` when it re-enters the conversation as a
> `role: "tool"` message. This is defense-in-depth, at the cost of one extra Shield
> round-trip (~50–100 ms) per MCP call and result. If your tools *all* route through
> the MCP gateway and you prefer single-point enforcement, drop `post_call` down to
> response-text-only by removing it — but keep it if any agents execute tools locally,
> since local tools never reach the `*_mcp_call` hooks.

### Who the traffic is attributed to

Your proxy holds one `HIGHFLAME_API_KEY`, so Highflame sees every call as coming from the gateway.
Without help, Studio shows a single caller for every developer and agent behind it.

LiteLLM already knows who called. `HighflameGuardrail` reads that out of `request_data["metadata"]`
and sends it to Highflame with the request, and Studio shows it as the event's **User**. The
`session_id` is LiteLLM's own, unchanged, so a Highflame event lines up with the same conversation
in your LiteLLM logs and spend records.

| Source | Needs the LiteLLM DB |
| --- | --- |
| `x-litellm-end-user-id` / `x-litellm-customer-id` header — always checked, no config | no |
| the OpenAI-standard `user` body field | no |
| the virtual key's owner/team/org (`user_api_key_user_id`, `user_api_key_team_id`, …) | yes |

A different header? Map it with `general_settings.user_header_mappings`. Nothing supplied? The
caller becomes `unattributed`. Set `HIGHFLAME_LOG_CALLER=1` to log what each request resolved to.

What Highflame does with it:

| Studio field | Where it comes from | Can the gateway set it? |
| --- | --- | --- |
| **Session** | the `session_id` sent with the request | **yes** — LiteLLM's session id, unchanged, and included in the signed record |
| **Framework** | `metadata["source"]` | **yes** — the guardrail sends `litellm-gateway` |
| **User** (the name you see) | `metadata["user_name"]` | **yes**, while the gateway key names no user of its own |
| **User** (the id it groups by) | the credential the gateway signs in with | **no** |
| **Owner** | the credential the gateway signs in with | **no** |

> **The user name is a label, not a grouping key.** Explore shows the caller, but the event still
> belongs to the gateway's own credential — so filtering by user groups your whole gateway
> together. Filter by **Session** to follow one conversation. Setting the name also stops Studio
> looking it up in your directory, so the second line with the email address is replaced by the
> caller string.

> **⚠️ This says who the caller claims to be. It does not prove it.** A client sets the header, so
> anyone who can reach the proxy directly can put someone else's name in it. Trust it only behind
> an ingress that sets the header and removes the client's copy. For a caller identity that cannot
> be claimed by someone else, give each caller its own Highflame credential
> (`highflame.agents.register` → a per-agent key) — Highflame then names that caller as the agent
> on the event. Note this still does **not** move the **User** id or **Owner**: both stay with the
> account that registered the credential.

…or, for the pure SDK (no proxy), call the same guard inline around your `completion()` —
the file includes a `guarded_completion()` helper that does exactly that.

---

## Cost Controls: a per-project AI budget

A Highflame project can carry a daily and a monthly budget in US dollars
([`../cost-controls/`](../cost-controls/)). Both modes can run under it:

- **Mode A** needs nothing. The gateway reports every call it forwards, and refuses new prompts
  once the budget is used up. Deploy the budget template on the **AI Gateway** page.
- **Mode B** needs one line: `report_usage: true` under the guardrail's `litellm_params` (or
  `HIGHFLAME_REPORT_USAGE=1`). The guardrail then reports each successful call's token counts after
  the client has its answer, and its `pre_call` check refuses the next prompt once the budget is used
  up. Deploy the budget template on the **Custom Agents** page. Needs `highflame>=0.7.0`.

The guardrail skips calls routed through the Highflame gateway, so a proxy that mixes both modes
counts each call once. [`../cost-controls/03-litellm/`](../cost-controls/03-litellm/) runs Mode B
end to end against a $0.05 budget.

---

## Verify against prod

```bash
python smoke_test.py
```

Sends a benign and a malicious prompt through Mode A and asserts: benign returns the
model's answer, not a block; malicious is blocked. This is what this repo's CI runs on a schedule against a canary
tenant — green means the recipe still works against live prod.

---

## Notes & honesty

- **`mode_a_firehog_upstream.py` and `smoke_test.py` need real keys** and reach prod. With
  no keys they exit early with a clear message rather than pretending to pass.
- **Response-side Cedar action.** Shield's actions are `process_prompt`, `call_tool`,
  `read_file`, `write_file`, `connect_server`. Post-call response checks reuse
  `content_type="response"`; tune the action to match the policies you author.
- **Provider coverage.** Firehog's `{provider}/` prefixes (openai, anthropic, azure,
  gemini, groq, mistral, ollama, together, deepseek, …) are listed in its README and
  driven by `providers.json` — add the ones you route.
