# Self-managed recipes

These recipes need a **customer-managed Highflame deployment**. They do not run against
Highflame's hosted service yet.

They use features that a customer-managed deployment turns on:

- **Person federation.** Highflame links a person who signed in with your identity provider to a
  member of your organization, by a verified email on one of your claimed domains. That needs
  domain join, which a customer-managed deployment enables in Admin
  (`HIGHFLAME_DEPLOYMENT_MODEL=self_managed`, `HIGHFLAME_TENANCY_DOMAIN_JOIN_ENABLED=true`).
- **Roles your operator assigns.** A platform operator (Admin's `tenancy.bootstrap_operators`;
  the older `tenancy.bootstrap_super_admins` is still read as an alias, and is the only name
  Admin images before 1.57.0 read) claims your email domains. An admin of your organization
  trusts and verifies your identity provider; on Admin images that predate ADR 0044 release 6's
  role migration (highflame-admin#1594), that is your organization's owner.

| Recipe | What it shows | Format |
| --- | --- | --- |
| [User delegation](user-delegation/) | An agent acts for a person signed in with Okta: their ID token, or an Okta ID-JAG, for a Highflame token. The full example is a Strands agent on Amazon Bedrock AgentCore, behind the Highflame LLM and MCP gateways, with a gateway policy that blocks a tool on both paths. A second notebook governs the tool calls of an agent that calls its MCP servers directly, at the LLM gateway alone. | Notebooks and Python scripts |
