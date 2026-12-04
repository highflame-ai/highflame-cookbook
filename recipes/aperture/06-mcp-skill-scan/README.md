# 06 · MCP scan & SKILL scan (pre-runtime)

**The value:** *"Before our developers connect an MCP server or install an agent skill, we
want to know it isn't poisoned — tool shadowing, hidden prompt injection, a tool that
quietly exfiltrates secrets."*

Unlike recipes 01–05 (which act at request time), this one runs *before* anything is used —
you scan what a developer is about to plug in.

> **This recipe does not go through Aperture.** It is a `ramparts` scan you run yourself (or
> that Highflame's native IDE integration runs). No Aperture hook, grant, or credential is
> involved, and nothing here depends on the Aperture setup.

Two surfaces:

| Surface | How | Catches |
| --- | --- | --- |
| **MCP scan** | the [`ramparts`](https://github.com/highflame-ai/ramparts) CLI | tool poisoning, tool shadowing, prompt injection, SQL injection, auth bypass, sensitive-data / PII exposure in an MCP server's tools and resources |
| **SKILL scan** | the same `ramparts` CLI (it scans agent **skill files** too — Claude Code commands, agentskills.io bundles), plus Highflame's native IDE integration | malicious or risky agent **skills**, reported as findings |

Both feed **Studio → Code Agents**, so security teams get an org-wide inventory and findings.

---

## MCP scan — `ramparts`

**Install** — `cargo install ramparts`, or download a prebuilt binary (e.g.
`ramparts-linux-x86_64`) from the [releases](https://github.com/highflame-ai/ramparts/releases):

```bash
# Scan the MCP servers your coding agent is configured to reach
# (~/.cursor/mcp.json, Claude, Windsurf, …):
ramparts scan-config --format json

# Or scan a single MCP server directly:
ramparts scan http://localhost:3000 --format table
```

See [`scan.sh`](scan.sh) for the runnable version. `ramparts` checks each tool and resource a
server exposes against its security rule set and reports findings per server.

---

## SKILL scan

Highflame's native IDE integration (the same install that powers request-time enforcement)
scans the **skills** configured in a developer's IDE and reports risky ones. Findings appear
in **Studio → Code Agents** alongside MCP scans — no separate tool to run.

---

## Verify

```bash
python smoke_test.py
```

Confirms the `ramparts` CLI is installed and callable. (A full scan runs against a live MCP
server or your IDE's configured servers; the check skips if `ramparts` isn't installed.)

---

## Notes

- **Install ramparts**: `cargo install ramparts`, or grab a prebuilt binary from the
  [releases](https://github.com/highflame-ai/ramparts/releases). Source + docs:
  [highflame-ai/ramparts](https://github.com/highflame-ai/ramparts).
- **This is the supply-chain layer**, complementary to the request-time recipes: scan
  *before* you connect (here), enforce *at request time* (01–05).
- Results appear in Studio → Code Agents for org-wide visibility.
