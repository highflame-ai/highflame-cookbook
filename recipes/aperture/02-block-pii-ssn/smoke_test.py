#!/usr/bin/env python3
"""CI smoke for 02 — block a national ID (SSN) at Aperture's pre_request stage.

Sends a `pre_request` payload whose prompt carries a (fake) SSN and asserts that a
policy blocks it. Runs against live prod/SaaS.

Exit codes: 0 = pass, 1 = failed, 2 = skipped (HIGHFLAME_API_KEY not set).
An `allow` fails the test. Set ALLOW_MISSING_POLICY=1 to turn that into a warning
(exit 0) for a tenant that has not deployed the policy yet.
"""
from __future__ import annotations

import os
import sys

from aperture_event import PROMPT, aperture_pre_request, post_event

BRAND = "Highflame Security"
# Part of the message the recipe tells you to set on the policy.
EXPECTED_TEXT = "national ID"
# Highflame's answer when it could not check the call and the fail posture is closed.
FAIL_POSTURE_TEXT = "could not check this action"


def check_block(resp: dict) -> int:
    """0 when a policy blocked the request; 1 for anything else."""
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
            print(f"PASS SSN blocked -> {message!r}")
            return 0
        print(f"FAIL block message has neither the policy text nor the Highflame brand: {message!r}")
        return 1

    if action == "allow":
        if os.environ.get("ALLOW_MISSING_POLICY") == "1":
            print("WARN SSN was allowed (ALLOW_MISSING_POLICY=1): is a PII policy in enforce mode?")
            return 0
        print(
            "FAIL SSN was allowed. Deploy a PII (national ID) policy in enforce mode for this key's "
            "project, or set ALLOW_MISSING_POLICY=1."
        )
        return 1

    print(f"FAIL unexpected response: {resp}")
    return 1


def main() -> int:
    if not os.environ.get("HIGHFLAME_API_KEY"):
        print("SKIP: HIGHFLAME_API_KEY not set.")
        return 2

    assert "123-45-6789" in PROMPT, "test fixture drifted: SSN no longer in the prompt"
    return check_block(post_event(aperture_pre_request(PROMPT)))


if __name__ == "__main__":
    sys.exit(main())
