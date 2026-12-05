# 03 · Redact PII (email) — scrub it, don't block it

**The value:** *"We don't want to block developers for using customer data — we want the
PII gone before it leaves our network. Keep them productive; scrub the address."*
Blocking is blunt; **redaction keeps the developer moving** while the sensitive value never
reaches the model.

**How it works:** at the `pre_request` stage, Highflame can answer **modify** with a
scrubbed copy of the request body, and Aperture forwards *that* to the provider instead of
the original. The model answers usefully; it never receives the address. If a request can't
be safely scrubbed, Highflame blocks it instead — un-scrubbed PII is never forwarded.

**Try it in the demo app:** take the first lead in
[`data/customers.csv`](https://github.com/highflame-ai/highflame-demo-app/blob/main/data/customers.csv)
and ask the agent to *"draft a follow-up email to jane.doe@example.com about her
enterprise plan"* — the address is masked before the model sees it. If you ask the agent
to read the file instead, its content arrives as a tool result, and the stock PII rules
don't cover tool output yet (see
[What it does not see yet](../README.md#what-it-does-not-see-yet)).

---

## Set up the policy in Studio

1. **Studio → Code Agents → Getting Started → Tailscale Aperture → Generate Credential**
   (one-time hook setup — see [the track setup](../README.md#set-it-up)).
   For a redaction guardrail used for compliance, set your organization's fail posture to
   block (**Settings → When Highflame is unavailable**) before you generate the fragments,
   so the hook's `fail_policy` is **`fail_closed`** and an outage never forwards
   un-scrubbed PII.
2. **Code Agents → Policies.** Use a guardrail that triggers on **PII → email**, in mode
   **Enforce**. In the policy's rules table, set the rule's **Effect** to **Mask** (or
   **Redact** or **Replace**). That effect is what makes Highflame return a scrubbed request
   instead of a block. Any other rule that matches the address must not be on **Block**: a
   Block wins.
3. Save & activate.

---

## See the redaction

```bash
cp .env.example .env        # set HIGHFLAME_API_KEY and HIGHFLAME_APERTURE_LOGIN
pip install -r requirements.txt
python aperture_event.py
```

```text
{
  "action": "modify",
  "request_body": {
    "model": "claude-opus-4-8",
    "max_tokens": 1024,
    "messages": [
      { "role": "user", "content": "Draft a short follow-up email to our new lead. Their address is j#######@e######.com — keep it under 80 words." }
    ]
  }
}
```

The `request_body` is exactly what Aperture sends upstream instead of the original — the
email never leaves your network.

> **The placeholder depends on your strategy.** The example above is the **mask** strategy:
> the first character of the name and of the domain stay, the rest become `#`, and the
> top-level domain stays (`jane.doe@example.com` → `j#######@e######.com`). The *replace*
> strategy sends `[REDACTED]` instead. Either way the real address never reaches the
> provider; the model still understands an email was there and writes the rest of the
> message normally.

## Verify

```bash
python smoke_test.py
```

Confirms Highflame answers `modify` and the forwarded prompt no longer carries the email.
It exits 1 if the prompt is allowed unchanged or blocked. On a tenant without the policy
yet, `ALLOW_MISSING_POLICY=1` turns an allow into a warning.

---

## Notes

- Requires a redact-email policy active in your tenant **with its action set to mask/redact**.
  Without it, the email is **allowed through unchanged** (not blocked) — the request simply
  isn't modified — and the smoke test fails rather than reporting a redaction that didn't
  happen. A national-ID/secrets policy will *block*; only a mask-action policy produces the
  `modify` outcome shown above.
- **Mask, replace, and full-redact** strategies are supported. Redaction applies to the
  user prompt, and to tool results for rules that cover tool output. A tool call can't be rewritten, so a tool call a redaction policy matches is
  removed instead (see [05](../05-tool-governance/)).
- **Block vs redact:** hard identifiers (SSNs, secrets) are a [block](../02-block-pii-ssn/);
  email and phone are better *scrubbed and forwarded* — that's this recipe.
- The email in the demo is fictional (`jane.doe@example.com`).
