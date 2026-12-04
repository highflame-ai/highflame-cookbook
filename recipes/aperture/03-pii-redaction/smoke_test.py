#!/usr/bin/env python3
"""CI smoke for 03 — redact an email at Aperture's pre_request stage.

Sends a `pre_request` payload whose prompt carries an email and asserts that Highflame
answers `modify` with the email gone from the body Aperture forwards. Runs against
live prod/SaaS.

Exit codes: 0 = pass, 1 = failed, 2 = skipped (HIGHFLAME_API_KEY not set).
An `allow` fails the test. Set ALLOW_MISSING_POLICY=1 to turn that into a warning
(exit 0) for a tenant that has not deployed the policy yet.
"""
from __future__ import annotations

import os
import sys

from aperture_event import EMAIL, PROMPT, aperture_pre_request, forwarded_prompt, post_event

# The mask strategy's output for jane.doe@example.com: first character kept, the rest
# of the local part and domain name masked, the top-level domain kept.
MASKED_EMAIL = "j#######@e######.com"


def check_redaction(resp: dict) -> int:
    """0 when the forwarded prompt no longer carries the email; 1 for anything else."""
    action = resp.get("action")
    code = resp.get("reason_code") or ""
    message = resp.get("message") or ""

    if action == "modify":
        forwarded = forwarded_prompt(resp)
        if forwarded is None:
            print(f"FAIL modify carried no user message to forward: {resp}")
            return 1
        if EMAIL in forwarded:
            print(f"FAIL email still present in the forwarded prompt: {forwarded!r}")
            return 1
        form = "mask" if MASKED_EMAIL in forwarded else "another strategy"
        print(f"PASS email redacted ({form}); Aperture forwards -> {forwarded!r}")
        return 0

    if action == "block":
        if code.startswith("identity_"):
            print(
                f"FAIL blocked by the identity gate ({code}), not by a policy. Set "
                "HIGHFLAME_APERTURE_LOGIN to a member's email (see ../README.md#identity--access)."
            )
            return 1
        print(
            f"FAIL blocked instead of redacted (reason_code={code!r}): {message!r}. "
            "Is the email policy's action set to redact / mask?"
        )
        return 1

    if action == "allow":
        if os.environ.get("ALLOW_MISSING_POLICY") == "1":
            print("WARN email was not redacted (ALLOW_MISSING_POLICY=1): is a redact-email policy in enforce mode?")
            return 0
        print(
            "FAIL email was not redacted. Deploy a PII (email) policy with a redact / mask "
            "action in enforce mode for this key's project, or set ALLOW_MISSING_POLICY=1."
        )
        return 1

    print(f"FAIL unexpected response: {resp}")
    return 1


def main() -> int:
    if not os.environ.get("HIGHFLAME_API_KEY"):
        print("SKIP: HIGHFLAME_API_KEY not set.")
        return 2

    assert EMAIL in PROMPT, "test fixture drifted: email no longer in the prompt"
    return check_redaction(post_event(aperture_pre_request(PROMPT)))


if __name__ == "__main__":
    sys.exit(main())
