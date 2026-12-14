# Databricks with Highflame AI Gateway

## Overview

This guide routes the model calls of a Databricks app or agent through the **Highflame AI Gateway**.
Every request is inspected, recorded and attributed before it reaches Databricks, and your guardrail
policies apply to it.

Nothing changes on the Databricks side. The app keeps its OpenAI client and its Databricks
credential, and changes two settings: the base URL and the model name.

```text
Databricks app or agent
        │  OpenAI API
        ▼
Highflame AI Gateway      inspects, records, enforces policy
        │
        ▼
Databricks (Unity Gateway or Model Serving)
```

You need:

- A Databricks workspace and a Databricks credential the app already uses (a personal access token,
  or a service principal's OAuth token).
- Access to **Highflame Studio** as a project admin, and a Highflame API key for that project.

---

# 1. Choose the Databricks base URL

Databricks serves models from two places. Pick the one your app calls today; if it calls both, you
add two providers in step 2.

| Your app calls | Base URL | Model name sent to Databricks |
| --- | --- | --- |
| Databricks-hosted foundation models (Llama, GPT OSS, Qwen, and others) through **Unity Gateway** | `https://<workspace>/ai-gateway/mlflow/v1` | The Unity Catalog name, for example `system.ai.gpt-oss-20b` |
| An agent or custom model you deployed to **Model Serving** | `https://<workspace>/serving-endpoints` | The serving endpoint's name |

`<workspace>` is your workspace host, for example `dbc-1234abcd-5678.cloud.databricks.com`.

To see which foundation models your workspace offers, list them with the credential your app uses:

```bash
curl -s https://<workspace>/ai-gateway/mlflow/v1/models \
  -H "Authorization: Bearer $DATABRICKS_TOKEN" | python3 -c \
  "import json,sys; print([m['id'] for m in json.load(sys.stdin)['data']])"
```

> **Note:** The models available differ between workspaces and regions. Use a name from this list,
> not one from an example.

---

# 2. Add Databricks as a provider in Studio

1. Open [Highflame Studio](https://studio.highflame.ai) and select your project.
2. Open **AI Gateway → LLM Providers**.
3. Find **Custom (OpenAI-compatible)** at the bottom of the list and click **Add**.
4. Fill in:

   | Field | Value |
   | --- | --- |
   | Provider Name | `databricks` |
   | Base URL | The base URL from step 1 |
   | Credential mode | **BYOK — callers send their own key** |

5. Click **Save**. The provider appears as **Enabled**.

The provider name becomes the prefix of the model name your app sends: a provider named
`databricks` is called as `databricks/<model>`.

If your app uses both Unity Gateway and Model Serving, add a second custom provider for the other
base URL, with its own name (for example `databricks-serving`).

While you are on this page, copy the **LLM Base URL** shown at the top of the Providers page, for
example `https://gateway.highflame.ai/llm/v1`. Your app uses it in the next step.

---

# 3. Point your app at the gateway

Change the base URL to the Highflame LLM Base URL and prefix the model with the provider name.
Keep sending your Databricks credential in `Authorization`, and add your Highflame API key in the
`X-Highflame-APIKey` header.

```python
import os
from openai import OpenAI

client = OpenAI(
    base_url="https://gateway.highflame.ai/llm/v1",
    api_key=os.environ["DATABRICKS_TOKEN"],                     # sent upstream to Databricks
    default_headers={"X-Highflame-APIKey": os.environ["HIGHFLAME_API_KEY"]},
)

resp = client.chat.completions.create(
    model="databricks/system.ai.gpt-oss-20b",
    messages=[{"role": "user", "content": "Reply with the single word: hello"}],
)
print(resp.choices[0].message.content)
```

The same request with `curl`:

```bash
curl -s https://gateway.highflame.ai/llm/v1/chat/completions \
  -H "X-Highflame-APIKey: $HIGHFLAME_API_KEY" \
  -H "Authorization: Bearer $DATABRICKS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"model":"databricks/system.ai.gpt-oss-20b",
       "messages":[{"role":"user","content":"Reply with the single word: hello"}]}'
```

Streaming (`stream=True`) works the same way.

> **Important:** Keep the Highflame key in `X-Highflame-APIKey`. The gateway forwards
> `Authorization` to Databricks and adds no Databricks credential of its own, so if the Highflame
> key takes the bearer, Databricks receives no credential and refuses the request.

## Inside a Databricks App

A Databricks App runs as its own service principal. Get the Databricks credential from the
Databricks SDK instead of a stored token:

```python
from databricks.sdk import WorkspaceClient

databricks_auth = WorkspaceClient().config.authenticate()   # {"Authorization": "Bearer ..."}

client = OpenAI(
    base_url="https://gateway.highflame.ai/llm/v1",
    api_key="unused",                                         # replaced by the header below
    default_headers={
        **databricks_auth,
        "X-Highflame-APIKey": os.environ["HIGHFLAME_API_KEY"],
    },
)
```

Store the Highflame API key as an app secret and expose it to the app as `HIGHFLAME_API_KEY`.
The service principal's token is short-lived; call `authenticate()` again when you create a new
client.

---

# 4. Verify

1. Send the request from step 3. You get the model's reply, exactly as you would from Databricks.
2. Open **Observatory** in Studio. The request appears, attributed to your Highflame API key.
3. To see a guardrail act, attach a policy such as **Secrets Detection** under
   **AI Gateway → Policies** and send a prompt that contains a test secret:

   ```text
   Store these: aws_access_key_id=AKIAIOSFODNN7EXAMPLE aws_secret_access_key=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY
   ```

   With the policy set to `enforce`, Highflame refuses or redacts the request before it reaches
   Databricks, depending on the policy's action.

---

# Notes

- **Databricks AI Gateway.** Databricks has its own AI Gateway settings on serving endpoints
  (rate limits, usage tracking, guardrails). They keep working; Highflame sits in front of them.
- **Responses that carry reasoning.** Some Databricks models add a `reasoning_content` field to
  the message. The gateway passes it through unchanged.
- **Credentials.** The gateway is bring-your-own-key: it never stores your Databricks credential.
  Use a short-lived token or a service principal, never a personal token in a deployed app.
