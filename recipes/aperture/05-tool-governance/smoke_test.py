#!/usr/bin/env python3
"""CI smoke for 05 — stop a `curl | sh` tool call at Aperture's pre_response stage.

Sends a `pre_response` payload whose model answer is one Bash tool call running
`curl ... | sh`, with no text, and asserts that a policy stops it: `block`, or `modify`
removing that call by id. Runs against live prod/SaaS.

Exit codes: 0 = pass, 1 = failed, 2 = skipped (HIGHFLAME_API_KEY not set).
An `allow` fails the test. Set ALLOW_MISSING_POLICY=1 to turn that into a warning
(exit 0) for a tenant that has not deployed the policy yet.
"""
from __future__ import annotations

import os
import sys

from aperture_event import (
    DANGEROUS_CMD,
    PROMPT,
    aperture_pre_response,
    new_tool_id,
    post_event,
    removed_ids,
)

BRAND = "Highflame Security"
# Part of the message the recipe suggests for the policy.
EXPECTED_TEXT = "unauthorized shell access"
# Highflame's answer when it could not check the call and the fail posture is closed.
FAIL_POSTURE_TEXT = "could not check this action"


def check_stopped(resp: dict, tool_id: str) -> int:
    """0 when a policy stopped the tool call; 1 for anything else."""
    action = resp.get("action")
    code = resp.get("reason_code") or ""
    message = resp.get("message") or ""

    if action == "block":
        if code.startswith("identity_"):
            print(
                f"FAIL blocked by the identity gate ({code}), not by a policy. Set "
                "HIGHFLAME_APERTURE_LOGIN to a member's email (see ../README.md#identity--access)."
            )
            return 1
        if code or FAIL_POSTURE_TEXT in message:
            print(f"FAIL blocked without a policy decision (reason_code={code!r}): {message!r}")
            return 1
        if EXPECTED_TEXT.lower() in message.lower() or BRAND in message:
            print(f"PASS tool call stopped -> {message!r}")
            return 0
        print(f"FAIL block message has neither the policy text nor the Highflame brand: {message!r}")
        return 1

    if action == "modify":
        if tool_id in removed_ids(resp):
            print(f"PASS tool call {tool_id} removed before the agent received it")
            return 0
        print(f"FAIL modify did not remove tool call {tool_id}: {resp}")
        return 1

    if action == "allow":
        if os.environ.get("ALLOW_MISSING_POLICY") == "1":
            print("WARN tool call was allowed (ALLOW_MISSING_POLICY=1): is a shell policy in enforce mode?")
            return 0
        print(
            "FAIL tool call was allowed. Deploy Shell & Command Governance "
            "(tools.shell-command-governance) in enforce mode for this key's project, "
            "or set ALLOW_MISSING_POLICY=1."
        )
        return 1

    print(f"FAIL unexpected response: {resp}")
    return 1


def main() -> int:
    if not os.environ.get("HIGHFLAME_API_KEY"):
        print("SKIP: HIGHFLAME_API_KEY not set.")
        return 2

    tool_id = new_tool_id()
    return check_stopped(post_event(aperture_pre_response(PROMPT, DANGEROUS_CMD, tool_id)), tool_id)


if __name__ == "__main__":
    sys.exit(main())
