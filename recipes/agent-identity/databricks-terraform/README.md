# Databricks: the Databricks side of Highflame, as a Terraform module

> **Not yet run against a real Databricks account.** It passes `terraform validate`.
> Phase 2 pieces it points at are not released yet (see [What is not ready](#what-is-not-ready)).

One call per workspace (dev, stg, prod) creates what Highflame needs in Databricks
([ADR 0062](https://github.com/highflame-ai/highflame-architecture/blob/main/adrs/0062-databricks-integration.md)):

- **A data principal per team**, assigned to this workspace only. Its federation policy
  lets a Highflame token become it only when the token names that team's Highflame project
  for this environment (`subject_claim = project_id`). The Highflame gateway exchanges the
  agent's token for it when the agent calls a model, Genie or a Unity Catalog function, and
  never hands the Databricks token to the agent.
- **A discovery principal**, read-only: `workspace-access`, `databricks-sql-access`, and
  `SELECT` on `system.serving.served_entities`.
- **Optionally, a serverless egress policy** that lets the workspace reach only the hosts
  you list. It applies to every team's serverless code in the workspace.

The Highflame side (issuer row, discovery connector, providers) is set in Studio. The
`studio_steps` output prints the values to enter. The Highflame Terraform provider
(`terraform-provider-highflame`) manages policies today, not these.

## Use

```hcl
terraform {
  required_providers {
    databricks = { source = "databricks/databricks" }
  }
}

provider "databricks" {
  alias      = "account"
  host       = "https://accounts.cloud.databricks.com"
  account_id = var.databricks_account_id
}

provider "databricks" {
  alias = "dev"
  host  = "https://<dev-workspace>.cloud.databricks.com"
}

module "highflame_dev" {
  source = "github.com/highflame-ai/highflame-cookbook//recipes/agent-identity/databricks-terraform"
  providers = {
    databricks.account   = databricks.account
    databricks.workspace = databricks.dev
  }

  environment    = "dev"
  workspace_id   = 1234567890123456
  workspace_host = "https://<dev-workspace>.cloud.databricks.com"
  teams = {
    oncology = "<id of the oncology-dev project in Highflame>"
    chem     = "<id of the chem-dev project>"
  }
  # egress_allowed_hosts = ["<your Highflame gateway host>", ...]
}

output "highflame_dev" { value = module.highflame_dev.studio_steps }
```

Repeat the module block for stg and prod with their own workspace provider and project ids.
A team has a Highflame project per environment, so a dev agent's token never becomes a prod
principal.

Who runs it: an account admin (principals, assignments, federation and network policies)
and a metastore admin (the `system` grants).

## What you add yourself

- **The data principals' grants.** Grant each `data_principals` id what that team's agents may
  use: `CAN_QUERY` on serving endpoints, Genie spaces, warehouses, tables, functions. They
  differ per team, so the module leaves them to you.
- **`CAN_USE` on a SQL warehouse** for the `discovery_principal` id, in the warehouse's own
  `databricks_permissions`. That resource replaces every grant on the warehouse, so this module
  does not manage it.
- **An OAuth secret for the discovery principal**, made in the account console and entered in
  Studio. Keeping it out of Terraform keeps it out of your state.
- **No grants on Apps' own service principals.** Agents reach Databricks only through Highflame
  (ADR 0062 D9). A grant on an App's principal, or an App resource, opens a route around it.

The principals are in the workspace `users` group, so they also get whatever that group holds.

## What is not ready

- **Turning the issuer row on.** Studio enables a workload issuer, and lets it register agents
  on first contact, only after it answers a token challenge for an audience Highflame picks.
  A Databricks token's audience is always the workspace id, so it cannot answer. The fix is a
  proof with a fresh workspace token (zeroid#559, highflame-admin#1581, highflame-studio#2030).
- **Direct exchange at Databricks.** The federation policy here admits any Highflame token for
  the team's project, so an agent could exchange its own token at the workspace and skip the
  gateway. The fix is an audience only the gateway's exchange at ZeroID can mint (zeroid#560,
  firehog#814); the policy's `audiences` changes to it. Do not apply the data principals until then.
- **The issuer row's accepted audience.** ZeroID accepts the workspace id as the audience on
  one row (zeroid#557, not released). Admin and Studio do not have the field yet
  (highflame-admin#1580, highflame-studio#2030).
- **Federated providers.** The gateway's Databricks token exchange is firehog#814 (a draft).
- **Agent sign-in** is `highflame.integrations.databricks` (highflame-sdk#279, in review).

Until then, run Databricks agents as in [`ai-gateway/databricks.md`](../../ai-gateway/databricks.md)
and [`sdk/databricks-agents.md`](../../sdk/databricks-agents.md): per-agent keys and BYOK.
