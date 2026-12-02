"""Smoke test for the agent-identity recipe: no AWS needed, only HIGHFLAME_API_KEY.

Registers a throwaway orchestrator and specialist, guards a prompt as the specialist
under a delegated credential, checks the credential both ways, gives a keyless agent its key with
agents.update() and signs it in with that key, deactivates the orchestrator and
confirms the delegated credential is then refused, and cleans up.
Exit 0 on success, 1 on failure, 2 when the key is absent (skip).

The static checks at the top need no credentials, so they run on every PR even
when the canary secrets are unset. They guard sdk#162: a notebook must not use
tokens.verify() as the gate at a trust boundary, because a local signature check
cannot see a revocation.
"""

import ast
import os
import pathlib
import re
import sys
import uuid

from dotenv import load_dotenv

RECIPE_DIR = pathlib.Path(__file__).parent


def _notebook_code(path: pathlib.Path) -> str:
    """Every code cell in a notebook, concatenated and parseable as Python.

    IPython magics (`%pip install ...`) and shell escapes (`!ls`) are valid in a
    notebook and a SyntaxError to ast.parse, so drop those lines.
    """
    import json

    nb = json.loads(path.read_text(encoding="utf-8"))
    lines: list[str] = []
    for cell in nb["cells"]:
        if cell.get("cell_type") != "code":
            continue
        for line in "".join(cell["source"]).splitlines():
            if line.lstrip().startswith(("%", "!")):
                continue
            lines.append(line)
        lines.append("")
    return "\n".join(lines)


def _static_checks() -> None:
    """Assert no recipe gates a trust boundary on the revocation-blind call.

    The A2A front door in the swarm notebook is the trust boundary in this
    recipe: it decides whether to serve a request from a credential a caller
    handed over. It must call verify_active(). Reading claims for telemetry with
    verify() afterwards is fine, and is left alone.
    """
    swarm = RECIPE_DIR / "strands_swarm_a2a_agent_identity.ipynb"
    code = _notebook_code(swarm)

    # Locate the middleware class rather than grepping the whole file, so a
    # telemetry cell that legitimately calls verify() cannot mask a regression
    # here, and cannot trip this check either.
    tree = ast.parse(code)
    door = next(
        (
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.ClassDef) and n.name == "RequireHighflameCredential"
        ),
        None,
    )
    assert door is not None, "the A2A front-door middleware is gone from the swarm notebook"
    door_src = ast.unparse(door)

    assert "verify_active" in door_src, (
        "the A2A front door must gate on tokens.verify_active(). verify() is a local "
        "signature-and-claims check and cannot see a revocation, so a credential from a "
        "deactivated agent would be served (sdk#162)."
    )
    assert "tokens.verify(" not in door_src, (
        "the A2A front door still calls tokens.verify(). That is the unsafe pattern "
        "sdk#162 reported."
    )
    assert "TokenRevokedError" in door_src, (
        "the front door should distinguish a revoked credential from a malformed one, "
        "so an operator's revocation is visible in the logs (sdk#162)."
    )

    # The floor has to carry the calls the notebooks make, or they import a
    # version without them and fail at runtime instead of at install time.
    # 0.6.0 adds current_actor() and prior_actors(), HighflameIntervention,
    # agents.update(public_key_pem=...) and the person grants. 0.12.1 lets
    # verify_active() run with no scope (sdk#177), which the swarm notebook's
    # front door relies on. 0.13.0 lets a delegation name no scope, which every
    # notebook does. 0.14.0 registers agents with the identity's own key and
    # asks for no Highflame scope, so the identity's credential policy lists none.
    reqs = (RECIPE_DIR / "requirements.txt").read_text(encoding="utf-8")
    assert "highflame[strands,langgraph]>=0.14.0" in reqs, (
        "the highflame floor must be at least 0.14.0: the notebooks call "
        "current_actor(), prior_actors() and HighflameIntervention, delegate without "
        "naming a scope, and register agents with a key whose credential policy lists "
        "no scope. Older versions ask for a scope that policy does not list."
    )

    # The front door needs no scope. verify_active() reads the chain with the
    # agent's own token (sdk#177), so the remote refunds agent is registered
    # with no scopes at all, and none of the made-up domain scopes the
    # notebooks used to teach.
    refunds_line = next(
        (
            line
            for line in code.splitlines()
            if line.lstrip().startswith("refunds = register_specialist(")
        ),
        None,
    )
    assert refunds_line is not None, "the swarm notebook no longer registers the refunds agent"
    assert ":" not in refunds_line.split("(", 1)[1], (
        "the swarm notebook registers its remote refunds agent with a scope. verify_active() "
        "needs none; register it with no scopes."
    )
    register = next(
        (
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.FunctionDef) and n.name == "register_specialist"
        ),
        None,
    )
    assert register is not None, "the swarm notebook no longer defines register_specialist()"
    passed = {kw.arg for n in ast.walk(register) if isinstance(n, ast.Call) for kw in n.keywords}
    assert "allowed_scopes" not in passed, (
        "the swarm notebook registers its specialists with allowed_scopes. They need none: "
        "what each may do is decided per call by policy, and the front door checks no scope."
    )

    # From 0.6.0 step_up and defer come back as decisions, not errors. A gate on
    # `denied` alone lets them through, so the interventions notebook, which
    # teaches the branch, must not gate on it.
    interventions = _notebook_code(RECIPE_DIR / "strands_interventions_and_agent_keys.ipynb")
    assert "interventions=[HighflameIntervention(" in interventions, (
        "the interventions notebook no longer builds its agent with HighflameIntervention"
    )
    assert "if resp.denied" not in interventions and "if not resp.denied" not in interventions, (
        "the interventions notebook gates on resp.denied, which lets step_up and defer through. "
        "Gate on resp.allowed."
    )

    # The LangGraph notebook used to claim a deactivated agent's issued
    # credentials "age out within its own lifetime". They do not; deactivation
    # cascade-revokes the delegated subtree at once.
    lg = (RECIPE_DIR / "langgraph_agent_identity.ipynb").read_text(encoding="utf-8")
    assert "ages out within its own" not in lg, (
        "the LangGraph notebook claims a deactivated agent's credentials age out. "
        "Deactivation cascade-revokes them immediately."
    )

    # Shield no longer checks the tools:* scopes, and the SDK is removing
    # ToolScope. A notebook that imports it breaks on that release. Nor may a
    # notebook name one of Highflame's own scopes: the identity's credential
    # policy lists none (README, setup step 1), so a check or request for one fails.
    for notebook in sorted(RECIPE_DIR.glob("*.ipynb")):
        assert "ToolScope" not in _notebook_code(notebook), (
            f"{notebook.name} uses ToolScope. Shield no longer checks the tools:* scopes it names, "
            "and the recipe requests no scopes."
        )
        text = notebook.read_text(encoding="utf-8")
        for scope in ("nhi:manage", "credentials:manage", "ciba:approve"):
            assert scope not in text, (
                f"{notebook.name} names {scope}. The recipe asks for no Highflame scope, and the "
                "identity's credential policy lists none."
            )

    print(
        "OK: static checks passed (trust-boundary call, version floor, door holds no scopes, "
        "revocation claim, allowed gate, no ToolScope, no Highflame scope)"
    )


try:
    _static_checks()
except AssertionError as exc:
    print(f"FAIL: {exc}")
    sys.exit(1)
except Exception as exc:  # noqa: BLE001 — a broken check must red the build, not traceback
    print(f"FAIL: static checks could not run: {type(exc).__name__}: {exc}")
    sys.exit(1)

load_dotenv()
api_key = os.environ.get("HIGHFLAME_API_KEY")
if not api_key:
    print("SKIP: HIGHFLAME_API_KEY is not set (static checks above still ran)")
    sys.exit(2)

# The live half runs on the identity from README setup step 1, whose credential
# policy lists no scope. An SDK older than 0.14.0 asks for an admin scope that
# the policy does not list.
from importlib.metadata import version

installed = version("highflame")
if tuple(int(n) for n in re.findall(r"\d+", installed)[:3]) < (0, 14, 0):
    print(f"FAIL: highflame {installed} is older than 0.14.0. Run: pip install -r requirements.txt")
    sys.exit(1)

from highflame import Highflame
from highflame.zeroid import generate_keypair
from highflame.zeroid.assertions import build_actor_assertion
from highflame.zeroid.errors import TokenRevokedError

# Imported, not used: this is what makes CI fail when the LangGraph notebook's
# dependencies break, since CI runs this file and never runs the notebooks.
from highflame.integrations.langgraph import HighflameMiddleware  # noqa: F401
from highflame.integrations.strands import HighflameIntervention

# The deployment: the hosted service unless HIGHFLAME_BASE_URL and
# HIGHFLAME_IDENTITY_URL point elsewhere, as the README's "Which deployment?"
# says. The SDK reads no environment variables itself, so pass them in.
deployment = {}
if os.environ.get("HIGHFLAME_BASE_URL"):
    deployment["base_url"] = os.environ["HIGHFLAME_BASE_URL"]
if os.environ.get("HIGHFLAME_IDENTITY_URL"):
    deployment["identity_base_url"] = os.environ["HIGHFLAME_IDENTITY_URL"]
    deployment["token_url"] = os.environ.get(
        "HIGHFLAME_TOKEN_URL", os.environ["HIGHFLAME_IDENTITY_URL"].rstrip("/") + "/oauth2/token"
    )
elif os.environ.get("HIGHFLAME_TOKEN_URL"):
    deployment["token_url"] = os.environ["HIGHFLAME_TOKEN_URL"]


def client(**credentials):
    return Highflame(**deployment, **credentials)


admin = client(api_key=api_key)
# Built, not used: it raises ImportError when Strands has no interventions API,
# which the interventions notebook needs and a bare import does not check.
HighflameIntervention(admin)
run_id = uuid.uuid4().hex[:6]
common = dict(
    identity_type="agent",
    trust_level="first_party",
    framework="strands",
    description="cookbook smoke test, safe to delete",
)
created = []
try:
    orchestrator = admin.agents.register(
        name="Smoke Orchestrator",
        external_id=f"smoke-orchestrator-{run_id}",
        sub_type="orchestrator",
        **common,
    )
    created.append(orchestrator.agent.id)
    private_key_pem, public_key_pem = generate_keypair()
    specialist = admin.agents.register(
        name="Smoke Specialist",
        external_id=f"smoke-specialist-{run_id}",
        sub_type="tool_agent",
        capabilities=["lookup_order"],
        public_key_pem=public_key_pem,
        **common,
    )
    created.append(specialist.agent.id)

    orchestrator_client = client(api_key=orchestrator.api_key)
    delegated = orchestrator_client.tokens.delegate_to(
        wimse_uri=specialist.agent.wimse_uri,
        private_key_pem=private_key_pem,
    )
    verified = orchestrator_client.tokens.verify(delegated.access_token)
    assert verified.is_delegated(), "credential is not marked as delegated"
    assert verified.external_id == specialist.agent.external_id, "credential names the wrong agent"
    assert verified.current_actor() == specialist.agent.wimse_uri, "the specialist is not the acting party"

    decision = client(access_token=delegated.access_token).guard.evaluate_prompt(
        "What's the status of order 1042?", session_id=f"smoke-{run_id}"
    )
    attributed = decision.agent_identity.external_id if decision.agent_identity else None
    assert attributed == specialist.agent.external_id, f"decision attributed to {attributed!r}"
    # verify_active() agrees with verify() while the chain is live, and returns
    # the same identity, so it is a drop-in at a trust boundary.
    active = orchestrator_client.tokens.verify_active(delegated.access_token)
    assert active.jti == verified.jti, "verify_active() named a different credential"

    print(
        f"OK: decision={decision.decision} attributed to {attributed}, acting as {verified.current_actor()}, prior actors {verified.prior_actors()}"
    )

    # SDK 0.6.0: the key that registered a keyless agent gives it its
    # delegation key, and the agent can then authenticate with it (jwt-bearer,
    # which the credential policy it got from that key must allow).
    keyless = admin.agents.register(
        name="Smoke Keyless", external_id=f"smoke-keyless-{run_id}", sub_type="tool_agent", **common
    )
    created.append(keyless.agent.id)
    keyless_private, keyless_public = generate_keypair()
    admin.agents.update(keyless.agent.id, public_key_pem=keyless_public)
    bearer = admin.tokens.issue_jwt_bearer(
        build_actor_assertion(
            wimse_uri=keyless.agent.wimse_uri,
            private_key_pem=keyless_private,
            audience=admin.whoami()["issuer"],
        )
    )
    signed_in_as = admin.tokens.verify(bearer.access_token).external_id
    assert signed_in_as == keyless.agent.external_id, f"jwt-bearer token names {signed_in_as!r}"
    print(f"OK: agents.update(public_key_pem=...) let {signed_in_as} authenticate with its own key")

    # sdk#162: deactivating the orchestrator must kill the credential it
    # delegated, and both enforcement points must agree that it is dead.
    # Deactivate here rather than in the finally block so the cleanup below
    # stays idempotent.
    admin.agents.delete(orchestrator.agent.id)
    created.remove(orchestrator.agent.id)

    # The local check still passes. That is correct for a local check, and it is
    # the behavior #162 reported — asserted here so a future change that makes
    # verify() do a network call does not pass unnoticed.
    still_verifies = orchestrator_client.tokens.verify(delegated.access_token)
    assert still_verifies.jti == verified.jti

    # The live check runs as a caller that is still active, as a trust boundary
    # does: the README identity. The orchestrator's own client cannot make it,
    # because its credential was revoked with it, and AuthN refuses that caller
    # (401) before it looks at the credential being checked.
    try:
        admin.tokens.verify_active(delegated.access_token)
    except TokenRevokedError as exc:
        print(
            "OK: after deactivating the orchestrator, verify_active() refused the "
            f"delegated credential (revoked {exc.revoked_jti or 'credential'}, "
            f"reason {exc.revoke_reason or 'unset'}) while verify() still passed"
        )
    else:
        raise AssertionError(
            "verify_active() accepted a credential delegated from a deactivated agent. "
            "That is the sdk#162 regression."
        )
except Exception as exc:  # noqa: BLE001
    print(f"FAIL: {type(exc).__name__}: {exc}")
    sys.exit(1)
finally:
    for identity_id in created:
        try:
            admin.agents.delete(identity_id)
        except Exception as exc:  # noqa: BLE001
            print(f"cleanup skipped for {identity_id}: {exc}")
