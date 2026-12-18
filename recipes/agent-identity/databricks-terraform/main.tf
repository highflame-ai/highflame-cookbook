# Highflame's Databricks side of one workspace (ADR 0062): a data principal per team,
# which only that team's Highflame tokens can become, and a read-only discovery principal.
# Call it once per workspace (dev, stg, prod). The Highflame side is set in Studio:
# see the studio_steps output.

terraform {
  required_version = ">= 1.5"
  required_providers {
    databricks = {
      source                = "databricks/databricks"
      version               = ">= 1.104.0" # service principal federation and network policies
      configuration_aliases = [databricks.account, databricks.workspace]
    }
  }
}

variable "environment" {
  type        = string
  description = "dev, stg or prod. Names the principals."
}

variable "workspace_id" {
  type        = number
  description = "The workspace's numeric id."
}

variable "workspace_host" {
  type        = string
  description = "The workspace URL, https://<workspace>.cloud.databricks.com."
}

variable "teams" {
  type        = map(string)
  description = "Team name => the id of the team's Highflame project for this environment."
}

variable "highflame_issuer" {
  type        = string
  default     = "https://auth.highflame.ai"
  description = "Highflame's token issuer (ZeroID). Databricks reads its /.well-known/openid-configuration when the policy is created."
}

variable "highflame_gateway" {
  type        = string
  default     = "https://api.highflame.ai"
  description = "The Highflame gateway's base URL. The data principals accept only this workspace's audience under it (see the federation_audience output)."
}

variable "egress_allowed_hosts" {
  type        = list(string)
  default     = null
  description = "If set, serverless egress of the whole workspace is limited to these hosts (include the Highflame gateway host). Every team's serverless code is affected."
}

locals {
  host = trimsuffix(var.workspace_host, "/")
  # The only audience the data principals accept: ZeroID mints audiences under the
  # gateway's federated/ namespace only on the gateway's on-behalf exchange (ADR 0062 D9,
  # zeroid#560), so an agent's own token never carries it. The gateway derives the same
  # string from the provider's workspace host: lowercased, no scheme, no :443, no trailing dot.
  workspace_hostname  = trimsuffix(trimsuffix(lower(trimprefix(local.host, "https://")), ":443"), ".")
  federation_audience = "${trimsuffix(var.highflame_gateway, "/")}/v1/ai-gateway/federated/databricks/${local.workspace_hostname}"
}

# --- Data principals: one per team, the only Databricks identity its agents act through ---

resource "databricks_service_principal" "data" {
  provider     = databricks.account
  for_each     = var.teams
  display_name = "highflame-data-${each.key}-${var.environment}"
}

# Assigned to this workspace only, so it cannot act in another environment's workspace.
resource "databricks_mws_permission_assignment" "data" {
  provider     = databricks.account
  for_each     = var.teams
  workspace_id = var.workspace_id
  principal_id = databricks_service_principal.data[each.key].id
  permissions  = ["USER"]
}

# A Highflame token becomes this principal only if it names this team's project for this
# environment. No account-wide policy trusts Highflame.
resource "databricks_service_principal_federation_policy" "data" {
  provider             = databricks.account
  for_each             = var.teams
  service_principal_id = tonumber(databricks_service_principal.data[each.key].id)
  policy_id            = "highflame"
  oidc_policy = {
    issuer        = var.highflame_issuer
    audiences     = [local.federation_audience]
    subject_claim = "project_id"
    subject       = each.value
  }
}

# Managed Genie and Unity Catalog function MCP servers refuse a principal without these.
resource "databricks_entitlements" "data" {
  provider              = databricks.workspace
  for_each              = var.teams
  service_principal_id  = databricks_service_principal.data[each.key].id
  workspace_access      = true
  databricks_sql_access = true
  depends_on            = [databricks_mws_permission_assignment.data]
}

# --- Discovery principal: reads Apps and Model Serving agents, never a workspace admin ---

resource "databricks_service_principal" "discovery" {
  provider     = databricks.account
  display_name = "highflame-discovery-${var.environment}"
}

resource "databricks_mws_permission_assignment" "discovery" {
  provider     = databricks.account
  workspace_id = var.workspace_id
  principal_id = databricks_service_principal.discovery.id
  permissions  = ["USER"]
}

resource "databricks_entitlements" "discovery" {
  provider              = databricks.workspace
  service_principal_id  = databricks_service_principal.discovery.id
  workspace_access      = true
  databricks_sql_access = true
  depends_on            = [databricks_mws_permission_assignment.discovery]
}

# Unity Catalog grants need a metastore admin to apply. databricks_grant manages only this
# principal's grants, never anyone else's on the same object.
resource "databricks_grant" "discovery_system" {
  provider   = databricks.workspace
  catalog    = "system"
  principal  = databricks_service_principal.discovery.application_id
  privileges = ["USE_CATALOG"]
}

resource "databricks_grant" "discovery_serving" {
  provider   = databricks.workspace
  schema     = "system.serving"
  principal  = databricks_service_principal.discovery.application_id
  privileges = ["USE_SCHEMA"]
}

resource "databricks_grant" "discovery_served_entities" {
  provider   = databricks.workspace
  table      = "system.serving.served_entities"
  principal  = databricks_service_principal.discovery.application_id
  privileges = ["SELECT"]
}

# --- Optional: serverless egress limited to the listed hosts ---

resource "databricks_account_network_policy" "egress" {
  provider          = databricks.account
  count             = var.egress_allowed_hosts == null ? 0 : 1
  network_policy_id = "highflame-${var.environment}"
  egress = {
    network_access = {
      restriction_mode = "RESTRICTED_ACCESS"
      allowed_internet_destinations = [for h in var.egress_allowed_hosts : {
        destination               = h
        internet_destination_type = "DNS_NAME"
      }]
      policy_enforcement = { enforcement_mode = "ENFORCED" }
    }
  }
}

resource "databricks_workspace_network_option" "egress" {
  provider          = databricks.account
  count             = var.egress_allowed_hosts == null ? 0 : 1
  workspace_id      = var.workspace_id
  network_policy_id = databricks_account_network_policy.egress[0].network_policy_id
}

# --- Outputs ---

output "data_principals" {
  description = "Team => its data principal's application id. Grant it what the team's agents may touch in this workspace."
  value       = { for t, sp in databricks_service_principal.data : t => sp.application_id }
}

output "discovery_principal" {
  description = "Add CAN_USE for this application id to the SQL warehouse discovery reads through."
  value       = databricks_service_principal.discovery.application_id
}

output "federation_audience" {
  description = "The audience this workspace's data principals accept; the gateway requests it for this workspace."
  value       = local.federation_audience
}

output "studio_steps" {
  description = "What to set in Highflame Studio for this workspace."
  value       = <<-EOT
    Workspace ${var.environment} (${local.host}):

    1. Discovery, Databricks connector:
         host       ${local.host}
         client id  ${databricks_service_principal.discovery.application_id}
         secret     an OAuth secret you create for that principal in the account console
    2. Trusted issuers (organization owner): after the connector's first sync, the row for
       ${local.host}/oidc is there, turned off (accepted audience ${var.workspace_id}).
       Turn it on: Verify, with a fresh token for any principal of the workspace.
    3. Each team's project for ${var.environment}, a Databricks provider per serving surface,
       credential mode federated:
         token endpoint  ${local.host}/oidc/v1/token
    %{for t, sp in databricks_service_principal.data~}
     ${t}: client id ${sp.application_id}
    %{endfor~}
  EOT
}
