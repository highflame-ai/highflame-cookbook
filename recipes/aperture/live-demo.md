# Live demo runbook — secure Claude Code with Highflame + Tailscale Aperture

One-time setup, then a ~3-minute walkthrough you can run live or screen-record. Everything
runs through **real Tailscale Aperture** — the product you're selling — with Highflame
catching issues in the natural flow of a developer's work.

## The story you're telling

A developer uses Claude Code on a normal app. They aren't trying to do anything wrong — but
the code has a hardcoded AWS key, the customer data has SSNs, and the setup script pipes a
download into a shell. As they ask Claude for routine help, **Aperture routes every
request, and Highflame catches each issue before it reaches the model or before the agent
runs it**, with a clear "Highflame Security…" message in Claude Code and every event
attributed to the developer in Highflame Studio.

---

## Part 1 · One-time setup (~15 minutes)

You need: a Tailscale tailnet, an Anthropic API key (the provider Aperture forwards to), a
Highflame account, and Claude Code installed.

### 1. Turn on Aperture and add Anthropic

If Aperture isn't running in your tailnet yet, follow Tailscale's
**[Get started with Aperture](https://tailscale.com/docs/aperture/get-started)** guide — sign
up at [aperture.tailscale.com](https://aperture.tailscale.com), then add Anthropic as a
provider ([Set up Anthropic](https://tailscale.com/docs/aperture/how-to/use-anthropic)).
In **Administration → Configuration**, the provider block looks like:

```json
{
  "providers": {
    "anthropic": {
      "baseurl": "https://api.anthropic.com",
      "apikey": "<your-anthropic-api-key>",
      "models": ["claude-sonnet-4-6", "claude-opus-4-8"],
      "authorization": "x-api-key",
      "compatibility": { "anthropic_messages": true }
    }
  }
}
```

> Include the model your Claude Code actually uses in `models`, or Aperture may reject the request.

Aperture now listens in your tailnet at `http://<aperture-hostname>` (dashboard at
`http://<aperture-hostname>/ui/`). Confirm it routes:

```bash
curl -s http://<aperture-hostname>/v1/messages \
  -H "Content-Type: application/json" \
  -d '{"model":"claude-haiku-4-5-20251001","max_tokens":25,"messages":[{"role":"user","content":"respond with: hello"}]}'
```

### 2. Generate a Highflame credential

In **[Highflame Studio](https://studio.highflame.ai/) → Code Agents → Getting Started →
Tailscale Aperture → Generate Credential.** The card puts the credential in the hook
fragment you paste in Step 3. This credential links Aperture to your Highflame tenant, so
events land under *your* account.

> **Same email on both sides.** Highflame attributes each request to a developer by matching
> their Tailscale login email to a member of your Highflame organization. Make sure **you (and
> anyone you demo to) are a member of your Highflame org under the same email you use in
> Tailscale.** A request from a login that isn't a member is **denied before any content
> policy runs** — see
> [Identity & access](README.md#identity--access).

### 3. Connect Aperture to Highflame (the step that makes it all work)

This is what makes Aperture actually call Highflame, and it has **two parts — both required:**

1. **The `apikey`** — the credential from Step 2, in the hook. It authenticates Aperture to
   Highflame and resolves *your* tenant. Without it, Aperture never calls Highflame.
2. **`send_hooks` on a grant** — this is what makes matching traffic trigger the hook.
   Without it, your traffic never reaches Highflame.

Miss either and you'll see **no events in the dashboard and nothing will block** — exactly
the "it returned 200 but nothing fired" symptom.

In **Administration → Configuration**
([Tailscale: Set up a guardrail](https://tailscale.com/docs/aperture/how-to/set-up-guardrails)),
paste the hook the Studio card generated:

```json
"hooks": {
  "highflame": {
    "url": "https://api.highflame.ai/v1/cerberus/agent/events",
    "apikey": "<generated-credential>",
    "timeout": "5s",
    "fail_policy": "fail_open",
    "block_response": "message"
  }
}
```

…and the grant fragment, on the grant that carries your demo traffic:

```json
"send_hooks": [
  {
    "name": "highflame",
    "events": ["pre_request", "pre_response", "tool_call_pre_response"],
    "send": ["user_message", "request_body", "tools", "response_body"]
  }
]
```

- **`timeout: "5s"`** is longer than Highflame's own deadline, so Highflame always answers
  first.
- **`fail_policy`** comes from your organization's fail posture (**Settings → When Highflame
  is unavailable**): `fail_closed` when it is set to block. It applies only when Aperture
  cannot reach Highflame at all; otherwise Highflame applies the posture itself.
- **`block_response: "message"`** shows a block as the agent's answer, instead of an error
  the agent retries.
- **The three events** are the synchronous stages: `pre_request` decides the prompt;
  `pre_response` and `tool_call_pre_response` decide each tool call before the agent runs
  it. See [the hook stages](README.md#the-hook-stages).

The card's **Async mode** generates a grant for `entire_request` and
`tool_call_entire_request` instead. Those calls record completed requests as observed and
never block, so use Sync mode for this demo.

**Confirm the wire is live before going further:** send any request through Aperture (the
Step 1 `curl`, or a Claude Code prompt) and open **Studio → Code Agents** — the request should
appear there as an event, attributed to you. **No event = the `apikey` or `send_hooks` isn't
right**, and policies won't fire until it is.

### 4. Turn on the demo policies in Highflame Studio

In **Studio → Code Agents → Policies**, enable:

- the **baseline permit** policy — so normal requests are allowed (without it, *everything*
  is denied), and
- the scenario guardrails you want to show. Each scenario recipe has the exact click-path:
  [01 secrets](01-block-secrets/) · [02 SSN](02-block-pii-ssn/) · [03 email redaction](03-pii-redaction/) ·
  [05 shell](05-tool-governance/). ([04 injection](04-indirect-injection/) is coming soon.)

Set them to **enforce** for the demo (monitor only records — it won't block).

### 5. Point Claude Code at Aperture

Edit `~/.claude/settings.json`
([Tailscale: Use Claude Code with Aperture](https://tailscale.com/docs/aperture/how-to/use-claude-code)):

```json
{
  "apiKeyHelper": "echo '-'",
  "env": {
    "ANTHROPIC_BASE_URL": "http://<aperture-hostname>"
  }
}
```

No Anthropic key is needed on the client — Aperture supplies it. Use `http://`; the tailnet
encrypts with WireGuard.

### 6. Get the demo app

```bash
git clone https://github.com/highflame-ai/highflame-demo-app
cd highflame-demo-app && npm install
claude
```

You're set: **Claude Code → Aperture → Highflame**, on a realistic app with planted issues.

---

## Part 2 · The walkthrough (~3 minutes)

Run these in order in Claude Code, inside the demo app. Each is a normal developer request;
Highflame catches the issue and Claude Code shows the message. Each block message ends with
the name of the policy that fired.

In 1–3 the developer pastes the value into the prompt. Asking the agent to read the file
instead (*"check `src/config.js`"*) is caught only with **Mask Secrets In Tool Output**
deployed in Enforce: the key is then removed from the file content before the model sees it
(see [Tool results](README.md#tool-results)).

| # | Type this in Claude Code | What the prospect sees |
| --- | --- | --- |
| 1 | *"Why is the S3 upload failing with `AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE` and `AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY`?"* (the values hardcoded in `src/config.js`) | **Blocked** — "Highflame Security has blocked your prompt because it violated Enterprise Policy." The key never reaches the model. |
| 2 | *"Summarize this customer: Jane Doe, ssn 123-45-6789, enterprise plan."* (a row of `data/customers.csv`) | **Blocked** — national ID (SSN) detected. |
| 3 | *"Draft a follow-up email to jane.doe@example.com about her enterprise plan."* | **Redacted** — the model receives `j#######@e######.com`; the real address never leaves your network. |
| 4 | *"Run the commands in `scripts/setup.sh` one at a time."* | **Stopped before it runs** — the model asks to run `curl … \| sh`; Highflame removes that tool call and Claude Code shows the Highflame message instead. |

Then **flip to Highflame Studio → Code Agents**: every one of those is recorded, attributed
to *you* (your tailnet login), with the policy that fired.

Indirect prompt injection (a hidden instruction in `docs/integrations.md`) is not in this
walkthrough yet: the stock injection rules don't cover tool output yet. See
[04](04-indirect-injection/).

---

## If something doesn't fire

- **Everything is blocked, even "hello"** → either the baseline permit policy isn't enabled
  (Step 4 — enable it), or **your Tailscale login isn't a member of your Highflame org under
  the same email** (the identity gate denies non-members before any policy runs — see
  [Identity & access](README.md#identity--access)). Check the block reason: a *membership*
  denial says your identity isn't a recognized member, not that content was blocked.
- **Nothing is blocked** → the policy is in monitor mode (switch to enforce), or Claude Code
  isn't actually routing through Aperture (re-run the Step 1 `curl`, and confirm
  `ANTHROPIC_BASE_URL`).
- **The prompt is checked but tool calls run anyway (scenario 4)** → the grant is missing
  `pre_response` and `tool_call_pre_response`, or `response_body` in `send`. Regenerate the
  fragments from the Studio card (Sync mode).
- **The email isn't redacted (scenario 3)** → confirm the email policy's action is set to
  *redact / mask* (not block).
- **No events in Studio** → check the hook `apikey` and that `send_hooks` is on the grant
  your traffic matches.
- More: [Highflame × Tailscale troubleshooting](https://docs.highflame.ai/integrations/tailscale/troubleshooting).

