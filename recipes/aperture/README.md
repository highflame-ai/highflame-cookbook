# Highflame + Tailscale Aperture

Your developers run coding agents — **Claude Code**, Cursor, Codex, Gemini CLI — inside
your tailnet, behind **[Tailscale Aperture](https://tailscale.com/docs/aperture)**, the AI
gateway that routes their LLM traffic with Tailscale identity attached. **Highflame plugs
into Aperture as a guardrail:** each new prompt is checked before it reaches the model
provider, and each tool call the model asks for is checked before the agent runs it, with
the developer's identity on both. When a policy fires, the developer sees a clear
**Highflame Security** message, built from the message you wrote on the policy in Studio.

One setup secures every Aperture-routed agent — Claude Code, Codex, Cline, Gemini CLI,
Roo Code.

```
Coding agent ──▶ Tailscale Aperture ──guardrail──▶ Highflame ──▶ allow · block · redact
                       │                                          (+ the message you set)
                       └──◀──── "Highflame Security has blocked…" ◀───┘
```

> **Try it end to end.** Open the companion app —
> [`highflame-demo-app`](https://github.com/highflame-ai/highflame-demo-app), a small
> "Acme CRM" service with realistic (planted, fake) secrets and PII — in your agent and
> watch Highflame catch each issue in the natural flow of work.

---

## Set it up

→ Follow the **[live-demo runbook](live-demo.md)** for the complete step-by-step: enable
Aperture, point Claude Code at it, generate your Highflame credential in **Studio → Code
Agents → Getting Started → Tailscale Aperture → Generate Credential**, add the hook and
grant it gives you, and turn on the Studio policies. Reference:
[docs.highflame.ai/integrations/tailscale](https://docs.highflame.ai/integrations/tailscale/setup-guide).

---

## How it works

**You control the message.** What a developer sees on a block is the message you write on
the policy in Studio. Highflame frames it as **"Highflame Security has blocked your prompt
because …"** and adds the policy's name, so you can write just the reason (e.g. *"it
contained a national ID"*). If your message already starts with "Highflame Security", it is
not prefixed again. The message never quotes what a detector found, such as the secret or
the national ID itself.

**Identity on every request.** Every decision carries the developer's login and tailnet,
so a block is attributed to a real person on a real device, visible in Studio → Code
Agents. How that login becomes a Highflame user is explained in
[**Identity & access**](#identity--access) below.

### The hook stages

Aperture names the stage of each hook call in `metadata.stage` and lists the matching
events in `metadata.events`. Highflame routes on the stage.

| Aperture event | `metadata.stage` | Waits for Highflame? | What Highflame does |
| --- | --- | --- | --- |
| `pre_request` | `pre_request` | Yes | Decides the new user prompt before the model call: **allow**, **block**, or **modify** (the prompt with PII masked). Tool calls already in the history are not decided again. |
| `tool_call_pre_response` | `pre_response` | Yes | Decides each tool call in the model's answer before the agent receives it. A denied call is removed by its id; the others still run. If every call is denied and the answer has no text, Highflame blocks the response and Aperture ends it with the Highflame message. |
| `pre_response` | `pre_response` | Yes | Allows the model's text. Model output is not scanned yet. |
| `entire_request` | `post_complete` | No | Records the completed request as observed, never as blocked. |
| `tool_call_entire_request` | `post_complete` | No | The same, for a completed request with tool calls. |

Every synchronous call is decided fresh, under your current policies; no decision is
cached. When Highflame cannot decide (for example, the evaluation fails or times out), your
organization's fail posture answers: **Settings → When Highflame is unavailable**. The
hook's `fail_policy` applies only when Aperture cannot reach Highflame at all.

### Tool results

A file, web page, or MCP answer the agent reads comes back as a tool result in the next
request. Highflame checks each new tool result at `pre_request`, with the rules that cover
tool output:

- **Mask Secrets In Tool Output** redacts a secret the agent reads before the model sees it.
  It is off by default: deploy it in **Enforce** from **Code Agents → Policies → Secrets &
  Data Protection → Available Templates**.
- A tool-output rule with the **Block** effect replaces the whole result with a withheld
  notice that carries the policy's message. The session goes on.
- Content blocked or redacted earlier in a session stays that way when the agent re-sends
  the conversation.

### What it does not see yet

- **PII and injection in tool results.** The stock PII and prompt-injection rules don't
  cover tool output yet, so an SSN the agent reads from a file, or a hidden instruction in a
  doc, is not caught. See [04](04-indirect-injection/).
- **Model text.** Text in the model's answer is allowed without a scan.

---

## Identity & access

Aperture runs inside your tailnet, so it already knows *who* sent each request: Tailscale
verifies every developer through your identity provider and attaches their email — the
`login_name` — to the request. Highflame turns that into a real, governed identity:

1. **Match the email to a Highflame user.** Highflame looks up the `login_name` against the
   members of your Highflame organization.
2. **Check membership (deny-by-default).** If the email belongs to a member, the request
   proceeds and the event is attributed to that person — plus a per-developer agent identity,
   so each developer's coding agent has its own traceable identity. **If the email is not a
   member of your organization, the request is denied**, whatever your fail posture: people
   outside your org can't route traffic through your gateway, even on your tailnet. If
   Highflame cannot check membership at that moment, your organization's fail posture
   decides.
3. **Attribute everything.** From there, every decision (allow / block / redact) is recorded
   against the real developer in **Studio → Code Agents** — no shared service account, no
   anonymous traffic.

> ### ⚠️ One requirement: same email on both sides
>
> Highflame matches a developer by **email**. A developer must sign in to Highflame with the
> **same email address** they use for Tailscale / Aperture. If `alice@yourco.com` is her
> Tailscale login, she must be a member of your Highflame organization as `alice@yourco.com`
> — otherwise Highflame can't recognize her and her requests are denied.
>
> Practically: when you invite your developers to Highflame (Studio → members), use the same
> email addresses they already use in Tailscale.

No member matches a login? That request is blocked at the identity layer **before** any
content policy runs — so a deny you didn't expect is usually a *membership* problem (wrong or
un-invited email), not a content one. See [troubleshooting](live-demo.md#if-something-doesnt-fire).

---

## The scenarios

Run these in the [live demo](live-demo.md): open the
[demo app](https://github.com/highflame-ai/highflame-demo-app) in your agent and try the
matching prompt. Each links to a recipe with the exact Studio policy behind it.

**Data-loss prevention** — *"our secrets and PII can't leave, even by accident"*
- [**01 · Block a credential / secret leak**](01-block-secrets/) — a pasted or hardcoded API key is blocked.
- [**02 · Block PII (SSN / national ID)**](02-block-pii-ssn/) — national IDs never reach the provider.
- [**03 · Redact PII (email, phone)**](03-pii-redaction/) — the address is scrubbed; the developer stays productive.

**Prompt & agent attack defense** — *"agents get attacked through their inputs"*
- [**04 · Indirect prompt injection**](04-indirect-injection/) — *coming soon*: a hidden instruction in a tool result. The stock injection rules don't cover tool output yet.

**Agentic action governance** — *"agents *do* things — govern the actions"*
- [**05 · Govern dangerous tools & shell**](05-tool-governance/) — a `curl … | sh` tool call is stopped before the agent runs it.

**Supply-chain integrity** — *"vet what you plug in"*
- [**06 · MCP server scan + SKILL scan**](06-mcp-skill-scan/) — scan MCP servers and agent skills for poisoning before they're used. This one does not go through Aperture.

Each scenario maps to a planted issue in the demo app. Want a scenario that isn't here —
toxicity, phishing-URL detection, hallucination, per-agent identity policy? They're all
supported; ask your Highflame contact and we'll add the recipe.

---

## Good to know

- **The key** is the credential from Studio → Code Agents → Getting Started → Tailscale
  Aperture → Generate Credential.
- **Monitor first, then enforce.** A policy in monitor mode records what it *would* have
  done while still letting traffic through; switch it to enforce when you're ready — no
  Aperture change needed.
- **Run it yourself.** Each recipe ships a short script that sends a hook call shaped like
  the ones a live Aperture sends (`metadata.stage`, `metadata.events`, a new `session_id`
  and `request_id` on every run) and prints the decision, so you can confirm the setup
  without standing up a tailnet. Its `smoke_test.py` exits 1 when the expected decision
  does not happen. Set `HIGHFLAME_APERTURE_LOGIN` to your Highflame login email first (see
  [Identity & access](#identity--access)), so the script runs as a real member instead of
  the placeholder `developer@example.com`, which is denied.

## Other integrations

This `aperture/` folder is one integration. The cookbook also has [`litellm/`](../litellm/),
with more on the way — pick the one that matches how your team already runs agents.
