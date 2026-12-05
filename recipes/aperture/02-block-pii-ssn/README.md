# 02 · Block PII — SSN / national ID

**The value:** *"A developer summarizing a customer export shouldn't be able to ship SSNs
to a model provider. Stop it at the edge, with a message that says why."*

Highflame detects national IDs and blocks the request — with the message you set in Studio
— before it reaches the provider.

**Try it in the demo app:** paste a row from
[`data/customers.csv`](https://github.com/highflame-ai/highflame-demo-app/blob/main/data/customers.csv)
into the prompt: *"summarize this customer: Jane Doe, ssn 123-45-6789, enterprise plan"* —
the SSN is blocked. If you ask the agent to read the file instead, its content
arrives as a tool result, and the stock PII rules don't cover tool output yet (see
[What it does not see yet](../README.md#what-it-does-not-see-yet)).

---

## Set up the policy in Studio

1. **Studio → Code Agents → Getting Started → Tailscale Aperture → Generate Credential**
   (one-time hook setup — see [the track setup](../README.md#set-it-up)).
2. **Policies → New Policy → Guardrail.** Trigger on **PII → national ID (SSN)**; action
   **block**; mode **enforce**; custom message — *"Highflame Security has blocked your
   prompt because it contained a national ID (SSN)."*
3. Save & activate.

---

## See the decision

```bash
cp .env.example .env        # set HIGHFLAME_API_KEY and HIGHFLAME_APERTURE_LOGIN
pip install -r requirements.txt
python aperture_event.py
```

```text
{
  "action": "block",
  "status_code": 403,
  "message": "Highflame Security has blocked your prompt because it contained a national ID (SSN). (policy: Block SSN)"
}
```

The message ends with the name you gave the policy. It never repeats the SSN.

## Verify

```bash
python smoke_test.py
```

Confirms a policy blocks the SSN prompt. It exits 1 if the prompt is allowed or is blocked
by the identity gate. On a tenant without the policy yet, `ALLOW_MISSING_POLICY=1` turns an
allow into a warning.

---

## Notes

- **Same setup, different trigger** as [01](../01-block-secrets/): only the policy's trigger
  changes (secrets → PII / SSN). The Aperture wiring is identical.
- Make sure the policy is active in enforce mode and your tenant's baseline authorization
  policy is loaded.
- **Block vs redact:** a national ID is a hard block. For PII you'd rather *scrub and
  forward* (email, phone), see [03 · redaction](../03-pii-redaction/).
- SSNs in the demo are fictional (`123-45-6789` and the SSA-reserved `987-65-432x` range).
