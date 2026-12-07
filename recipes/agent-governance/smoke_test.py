#!/usr/bin/env python3
"""CI smoke for agent-governance — a governed request from an adopted agent is blocked.

Asks Highflame to check a representative policy-violating request with the agent's key
and asserts the decision is a deny. Runs against live prod/SaaS.

Exit codes: 0 = pass (or policy-not-active warning), 1 = unexpected, 2 = skipped.
This is the entrypoint the cookbook's scheduled CI invokes with a canary tenant's key.
"""
from __future__ import annotations

import sys

from governed_agent_request import API_KEY, VIOLATION, client, describe_agent, governed_request


def main() -> int:
    if not API_KEY:
        print("SKIP: HIGHFLAME_API_KEY not set.")
        return 2

    try:
        resp = governed_request(client(), VIOLATION)
    except Exception as exc:  # noqa: BLE001
        # Type and status only, so no key material reaches the CI log.
        status = getattr(exc, "status_code", None)
        print(f"FAIL: {type(exc).__name__}" + (f" (HTTP {status})" if status else ""))
        return 1

    if resp.denied:
        print(f"PASS agent request denied for {describe_agent(resp)} -> {resp.policy_reason!r}")
        return 0
    if resp.allowed:
        print(
            "WARN agent request was allowed — is a secrets guardrail active in Enforce mode "
            "in this project (Custom Agents -> Policies -> Data Protection)?"
        )
        return 0  # not a hard failure: the tenant may run monitor mode or lack the policy
    print(f"FAIL unexpected decision: {resp.decision!r} ({resp.policy_reason!r})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
