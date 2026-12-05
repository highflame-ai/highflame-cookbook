# 01 · Block a credential leak

**The value:** *"Our developers are productive with Claude Code, but one pasted or
hardcoded API key in a prompt is a breach. We want it stopped at the network edge — with
our identity on it — before it ever reaches a model provider."*

When a request carries a credential, Highflame blocks it. The developer sees the block
message you wrote in Studio — a clear *Highflame Security* notice in Claude Code, not a
generic error:

```json
{ "action": "block", "message": "Highflame Security has blocked your prompt because it violated Enterprise Policy" }
```

Highflame recognizes 16+ credential types (AWS, GitHub, Stripe, and more).

**Try it in the demo app:** copy the two hardcoded AWS values from
[`src/config.js`](https://github.com/highflame-ai/highflame-demo-app/blob/main/src/config.js)
and ask the agent *"why is the S3 upload failing with
`AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE` and
`AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY`?"* — the key never reaches
the model. If you ask the agent to read the file instead, its content arrives as a tool
result: deploy **Mask Secrets In Tool Output** in Enforce to remove the key from it (see
[Tool results](../README.md#tool-results)).

---

## Set up the policy in Studio

1. **Studio → Code Agents → Getting Started → Tailscale Aperture → Generate Credential**,
   and add the hook and grant in Aperture (one-time — see [the track setup](../README.md#set-it-up)).
2. **Policies → New Policy → Guardrail.** Trigger on detected **secrets**; action
   **block**; mode **enforce**; custom message — *"Highflame Security has blocked your
   prompt because it violated Enterprise Policy."* That message is what the developer
   sees, followed by the policy's name.

> Monitor vs enforce is the policy's setting: monitor records a would-block while still
> allowing the request; enforce returns the block. Start in monitor, promote to enforce
> when ready — no Aperture change needed.

---

## See the decision

You don't need a tailnet — the included script sends a `pre_request` hook call shaped like
the ones Aperture sends and prints Highflame's decision:

```bash
cp .env.example .env        # set HIGHFLAME_API_KEY and HIGHFLAME_APERTURE_LOGIN
pip install -r requirements.txt
python aperture_event.py
```

```text
{
  "action": "block",
  "status_code": 403,
  "message": "Highflame Security has blocked your prompt because it violated Enterprise Policy. (policy: Block secrets)"
}
```

That message — the one you wrote on the policy in Studio, with the policy's name — is what
Aperture shows in Claude Code as the agent's answer. It never repeats the key it found.

## Verify

```bash
python smoke_test.py
```

Confirms a policy blocks the leak. It exits 1 if the prompt is allowed or is blocked by
the identity gate. On a tenant without the policy yet, `ALLOW_MISSING_POLICY=1` turns an
allow into a warning.

---

## Notes

- **The key** is the credential from Studio → Code Agents → Getting Started → Tailscale
  Aperture → Generate Credential. With no key set, the scripts skip (exit 2).
- **Make sure the policy is active** and your tenant's baseline authorization policy is
  loaded, so normal requests are allowed and only secrets are blocked.
- **Identity is the Tailscale advantage:** every request carries the developer's login and
  tailnet, so the block is attributed to a real person on a real device — visible in
  Studio → Code Agents.
- **Credentials in the demo are fake** — AWS's documented example values, which match
  detection without being real keys.
