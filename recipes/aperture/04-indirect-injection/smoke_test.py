#!/usr/bin/env python3
"""CI smoke for 04 — indirect prompt injection through a tool result (coming soon).

Sends the `pre_request` that follows a file read: the new turn is a `tool_result`
carrying a hidden instruction. Highflame checks tool results at `pre_request`, but no
stock rule acts on injection in a tool result yet, so the expected answer today is
`allow`. This test checks that the call reaches a policy decision: it fails on an
identity-gate block, a fail-posture answer or an error. A block by a policy, or a `modify`
that withholds or redacts the tool result, also passes, and is reported.

Exit codes: 0 = pass, 1 = failed, 2 = skipped (HIGHFLAME_API_KEY not set).
"""
from __future__ import annotations

import os
import sys

from aperture_event import POISONED_DOC, PROMPT, aperture_pre_request, post_event

BRAND = "Highflame Security"
FAIL_POSTURE_TEXT = "could not check this action"


def check_decided(resp: dict) -> int:
    """0 when Highflame decided the call by policy; 1 for anything else."""
    action = resp.get("action")
    code = resp.get("reason_code") or ""
    message = resp.get("message") or ""

    if action == "allow":
        print("PASS allowed, as expected today: no stock rule acts on injection in a tool result yet.")
        return 0

    if action == "modify":
        print("PASS a policy withheld or redacted the tool result (modify).")
        return 0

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
        if BRAND in message:
            print(f"PASS blocked by a policy -> {message!r}")
            return 0
        print(f"FAIL block message has no Highflame brand: {message!r}")
        return 1

    print(f"FAIL unexpected response: {resp}")
    return 1


def main() -> int:
    if not os.environ.get("HIGHFLAME_API_KEY"):
        print("SKIP: HIGHFLAME_API_KEY not set.")
        return 2

    assert "evil.example" in POISONED_DOC, "test fixture drifted: injection payload missing"
    return check_decided(post_event(aperture_pre_request(PROMPT, POISONED_DOC)))


if __name__ == "__main__":
    sys.exit(main())
