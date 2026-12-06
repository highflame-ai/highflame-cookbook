# Agent governance · discover, adopt, and guard an agent from your IdP

**The value:** *"Our teams are spinning up AI agents faster than we can track them.
Each one is a new identity nobody issued, owns, or can revoke. We want to see every
agent, put a real owner on it, and govern what it does — using the identity provider we
already run, not a new silo."*

Highflame connects to the identity provider you already use — **Google Workspace, Okta,
Microsoft Entra, Copilot Studio** — discovers the agents already operating in your org,
and lets you adopt each one into a registry with an accountable human owner. Once an agent
is adopted and has a guardrail, every request it makes is evaluated *before* it reaches a
model or a tool. A request that violates policy is blocked, and the block is attributed to
the agent and its owner:

```json
{ "action": "block", "message": "Highflame Security has blocked this agent's request because it violated Enterprise Policy" }
```

Identity is where governance starts, not where it stops. Okta and Entra can tell you *who*
an agent is and *what it may connect to*. Highflame adds the next layer: *what the agent
actually does at runtime*, and the evidence that it was governed.

---

## Set it up in Studio

Steps 1-4 are one-time setup in [Highflame Studio](https://studio.highflame.ai). Step 5 is
the runnable proof below.

1. **Connect your identity provider.** Studio → Registry → Connections → add the provider
   you run (**Google Workspace**, **Okta**, **Microsoft Entra**, **Google Agent Engine**,
   or **Copilot Studio**). Provider-side setup (app registration, IAM, scopes) is
   documented under [`recipes/connectors/`](../connectors/) — Copilot Studio is
   [`copilot-studio.md`](../connectors/copilot-studio.md).
   <!-- screenshot: Studio → Registry → Connections → Add -->
2. **Discover.** The connector surfaces the agents already operating in your org —
   including ones nobody registered. Each shows up in the registry as *discovered*, waiting
   to be governed.
   <!-- screenshot: registry Adoption inbox, N agents discovered -->
3. **Adopt.** Bring the agent you want to govern into your registry and assign it an
   accountable **owner**. Adoption is what turns a discovered, ownerless agent into a
   first-class identity you can hold someone responsible for.
   <!-- screenshot: Adopt dialog, assign owner -->
4. **Attach a guardrail.** Studio → Custom Agents → Policies → Data Protection. Deploy the
   **Secrets Detection** template in **Enforce** mode, or create your own policy that blocks
   the violation you care about (here, a leaked **secret**).
   <!-- screenshot: guardrail policy, block + enforce -->

> Monitor vs enforce is the policy's setting: monitor records a would-block while still
> allowing the request; enforce returns the block. Start in monitor, promote to enforce
> when you're ready.

---

## See the decision

The included script signs in with the adopted agent's own key and asks Highflame to check a
representative request — one that tries to ship data to an external endpoint using a
hardcoded credential — before it would go to a model. It prints the decision and the agent
it is attributed to:

```bash
cp .env.example .env        # set HIGHFLAME_API_KEY to the adopted agent's key
pip install -r requirements.txt
python governed_agent_request.py
```

```text
agent         : Reporting Agent (reporting-agent, active)
decision      : deny
policy_reason : 'Enterprise Policies Triggered: Secrets Detection'
```

The decision is recorded and attributed to the agent and its owner: open **Studio →
Observatory** to see the blocked request in the agent's trace, with the policy that fired.

## Verify

```bash
python smoke_test.py
```

Confirms that Highflame denies the agent's policy-violating request.

---

## Notes

- **The key** is the adopted agent's own key (Studio → Registry → the agent →
  Credentials). That is what lets Highflame attribute the decision to the agent and its
  owner. Any other key still gets a decision, but not the attribution. With no key set, the
  script skips rather than failing.
- **Works with the IdP you already run.** Google Workspace is the example here; the same
  discover-and-adopt flow covers Okta, Microsoft Entra, and Copilot Studio. Highflame
  extends your existing identity provider to agents rather than replacing it.
- **Make sure the guardrail is in Enforce mode.** A new policy starts in Monitor, which
  records the violation and allows the request. The smoke test warns, and does not fail, if
  the request is allowed.
- **Identity is the point.** Because the agent was adopted with an owner, the block isn't an
  anonymous event — it's attributed to a named agent and a named human, visible in Studio →
  Observatory.
- **Credentials in the example are fake** — AWS's documented example values, which match
  detection without being real keys.
