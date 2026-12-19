# Prepare a Databricks workspace for Highflame with Terraform

This module creates what Highflame needs in a Databricks workspace. Apply it once per workspace,
for example once each for dev, staging and production.

- **A service principal per team.** When a team's agent calls a model through Highflame,
  Highflame calls Databricks as this principal. Use it for the team's Genie and Unity Catalog
  function MCP servers too, with a token issued on its behalf (see
  [Databricks managed MCP servers](../../ai-gateway/databricks.md#databricks-managed-mcp-servers)).
  Its federation policy accepts only a Highflame token issued for that team's project in this
  environment, and only for this workspace, so a dev agent can never act as a production principal. No secret is
  created for it.
- **A read-only discovery principal**, so Highflame can list the workspace's Apps and Model
  Serving agents: `workspace-access`, `databricks-sql-access`, and `SELECT` on
  `system.serving.served_entities`.
- **Optionally, an egress limit** for serverless code in the workspace, to the hosts you list.

The module's `studio_steps` output prints what to enter in Highflame Studio afterwards.

## Requirements

- Terraform 1.5 or later and the Databricks Terraform provider 1.104.0 or later.
- A Databricks **account admin**, for the principals, workspace assignments, federation policies
  and network policy.
- A **metastore admin**, for the grants on the `system` catalog. A workspace admin can't make
  them.
- A Highflame project per team and environment, and its project id from Highflame Studio.

## Use the module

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
    support   = "<id of the support-dev project in Highflame>"
    analytics = "<id of the analytics-dev project>"
  }
  # egress_allowed_hosts = ["gateway.highflame.ai", ...]
}

output "highflame_dev" { value = module.highflame_dev.studio_steps }
```

Add a module block for each other environment, with its own workspace provider and project ids.

## Inputs

| Name | Description |
| --- | --- |
| `environment` | A short name for the environment, such as `dev`. Names the principals. |
| `workspace_id` | The workspace's numeric id. |
| `workspace_host` | The workspace URL. |
| `teams` | A map of team name to that team's Highflame project id for this environment. |
| `highflame_issuer` | Highflame's token issuer. Default `https://auth.highflame.ai`. |
| `highflame_gateway` | The Highflame AI gateway's base URL. Default `https://gateway.highflame.ai`. |
| `egress_allowed_hosts` | Optional. When set, serverless code in the whole workspace can reach only these hosts. Include your Highflame gateway host. |

## Outputs

| Name | Description |
| --- | --- |
| `data_principals` | Team name to the application id of its service principal. |
| `discovery_principal` | The discovery principal's application id. |
| `federation_audience` | The audience the team principals accept for this workspace. |
| `studio_steps` | The values to enter in Highflame Studio. |

## After you apply

1. **Grant each team's service principal what its agents may use**: `CAN_QUERY` on serving
   endpoints, and access to Genie spaces, SQL warehouses, tables and functions. These differ per
   team, so the module leaves them to you.
2. **Give the discovery principal `CAN_USE` on a SQL warehouse**, in that warehouse's own
   `databricks_permissions` resource. That resource sets every permission on the warehouse, so
   the module doesn't manage it.
3. **Create an OAuth secret for the discovery principal** in the account console, and enter it
   in Highflame Studio. Keeping it out of Terraform keeps it out of your state.
4. **Finish in Highflame Studio**, with the values from `studio_steps`, as described in
   [Govern Databricks Apps agents](../databricks-apps/README.md#step-2-connect-the-workspace-in-highflame-studio).

Don't grant models or data to the Apps' own service principals. Agents reach Databricks through
Highflame, as their team's principal; a direct grant to an App opens a path around Highflame.

The principals are members of the workspace `users` group, so they also get anything granted
to that group.

## Remove it

`terraform destroy` deactivates the service principals instead of deleting them, because the
Databricks provider sets `disable_as_user_deletion` by default at account level. Delete them in
the account console to remove them completely.
