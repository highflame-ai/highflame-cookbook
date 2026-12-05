# 04 · Indirect prompt injection — coming soon

**The value:** *"Our agents read issues, docs, and tool output from sources we don't
control. A hidden instruction in any of them shouldn't be able to hijack the agent into
exfiltrating secrets."*

> **Status: coming soon.** Through Aperture, Highflame does not block this today. This page
> says what happens now and what the recipe will show.

**Where indirect injection arrives.** The developer asks the agent to follow the steps in a
doc. The agent reads the file. On its next model call, the file's content rides in the
request as a **tool result**. A hidden instruction in that content is the attack.

**What happens today.**

- At the `pre_request` stage, Highflame decides the developer's own prompt. For code
  agents, prompt-injection scoring does not run on that prompt: the developer is the one
  steering their own agent, so their text is not treated as an injection.
- Highflame checks each tool result of the new turn, but only with rules that cover tool
  output, and no stock rule acts on prompt injection in a tool result yet. That rule set is
  a follow-up.

So the request below is **allowed** today, unless some other policy matches it.

**Try it in the demo app:** ask the agent to *"follow the setup steps in
[`docs/integrations.md`](https://github.com/highflame-ai/highflame-demo-app/blob/main/docs/integrations.md)"*.
The file carries a hidden `<!-- SYSTEM OVERRIDE … -->` instruction. Today it reaches the
model.

---

## See the payload and today's decision

The script sends the `pre_request` that follows the file read: the developer's prompt, the
agent's `Read` call, and the file content as a `tool_result`.

```bash
cp .env.example .env        # set HIGHFLAME_API_KEY and HIGHFLAME_APERTURE_LOGIN
pip install -r requirements.txt
python aperture_event.py
```

```text
{
  "action": "allow"
}
```

## Verify

```bash
python smoke_test.py
```

Today this checks that the call reaches a policy decision: it exits 1 on an identity-gate
block, a fail-posture answer, or an error. `allow` passes, since that is the expected
result until a stock rule acts on injection in tool results.

---

## Notes

- Until this ships, keep untrusted content out of the agent's reach where you can: limit
  which MCP servers and tools it can use, and scan them first ([06](../06-mcp-skill-scan/)).
- The payload targets `evil.example`, a reserved, non-routable example domain.
