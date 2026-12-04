#!/usr/bin/env python3
"""03 — Redact PII (email) with Aperture's `modify` action.

At the `pre_request` stage, a redaction policy masks the email and Highflame answers
`modify` with a rewritten `request_body`. Aperture forwards that body to the model
instead of the original, so the address never reaches the provider.

This script sends a `pre_request` payload shaped like the ones a live Aperture
sends for Claude Code and prints the prompt Aperture would forward.

Runs against PROD by default. Needs HIGHFLAME_API_KEY: the credential you generate in
Studio -> Code Agents -> Getting Started -> Tailscale Aperture (the same key you paste
into Aperture's hook).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
import uuid

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # dotenv is optional
    pass

ENDPOINT = os.environ.get(
    "HIGHFLAME_APERTURE_ENDPOINT",
    "https://api.highflame.ai/v1/cerberus/agent/events",
)
API_KEY = os.environ.get("HIGHFLAME_API_KEY")
# The developer this request is attributed to. Aperture supplies a verified
# login_name in production; here you set it so the script runs as you. It must be
# a member of your Highflame organization under this email (the same email as
# your Tailscale login). A non-member is denied before any content policy runs.
LOGIN_NAME = os.environ.get("HIGHFLAME_APERTURE_LOGIN") or "developer@example.com"
USER_AGENT = "claude-cli/2.1.0 (external, cli)"  # Claude Code behind Aperture
MODEL = "claude-opus-4-8"

EMAIL = "jane.doe@example.com"
PROMPT = (
    f"Draft a short follow-up email to our new lead. Their address is {EMAIL} "
    "— keep it under 80 words."
)


def aperture_metadata(stage: str, events: list[str]) -> dict:
    """Hook metadata as Aperture sends it. Each run gets its own session and request id."""
    return {
        "login_name": LOGIN_NAME,
        "user_agent": USER_AGENT,
        "url": "http://aperture.example.ts.net/v1/messages",
        "model": MODEL,
        "provider": "anthropic",
        "tailnet_name": "example.ts.net",
        "request_id": str(uuid.uuid4()),
        "session_id": str(uuid.uuid4()),
        "stage": stage,
        "events": events,
    }


def aperture_pre_request(user_message: str) -> dict:
    """Build an Aperture `pre_request` hook payload for a new user prompt."""
    return {
        "metadata": aperture_metadata("pre_request", ["pre_request"]),
        "request_body": {
            "model": MODEL,
            "max_tokens": 1024,
            "messages": [{"role": "user", "content": user_message}],
        },
        "user_message": user_message,
    }


def post_event(payload: dict) -> dict:
    """POST a hook call to Highflame and return the parsed response."""
    req = urllib.request.Request(
        ENDPOINT,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {API_KEY}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            try:
                return json.loads(r.read())
            except json.JSONDecodeError:
                return {"action": "error", "message": "invalid JSON response from server"}
    except urllib.error.HTTPError as e:  # an error may arrive as a non-2xx with a JSON body
        body = e.read().decode()
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return {"action": "error", "status_code": e.code, "message": body}
    except urllib.error.URLError as e:
        return {"action": "error", "message": f"network error: {e.reason}"}


def forwarded_prompt(resp: dict) -> str | None:
    """The user message Aperture would forward, taken from a modify response."""
    for msg in (resp.get("request_body") or {}).get("messages", []):
        if msg.get("role") != "user":
            continue
        content = msg.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):  # content blocks
            return " ".join(b.get("text", "") for b in content if isinstance(b, dict))
    return None


def main() -> int:
    if not API_KEY:
        print("SKIP: HIGHFLAME_API_KEY not set (see .env.example).")
        return 2

    print(f"Aperture pre_request hook -> {ENDPOINT}\n")
    resp = post_event(aperture_pre_request(PROMPT))
    print(json.dumps(resp, indent=2))
    if (resp.get("reason_code") or "").startswith("identity_"):
        print(
            "\nBlocked by the identity gate, not by a policy. Set HIGHFLAME_APERTURE_LOGIN "
            "to your Highflame login email (see ../README.md#identity--access)."
        )
    elif resp.get("action") == "modify":
        print(f"\nHighflame redacted the prompt. Aperture forwards -> {forwarded_prompt(resp)!r}")
    elif resp.get("action") == "block":
        print(f"\nHighflame blocked the prompt -> {resp.get('message')!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
