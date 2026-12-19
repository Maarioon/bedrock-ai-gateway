# bedrock-ai-gateway

> **New here? Start with the [step-by-step guide](docs/STEP-BY-STEP.md)** and the **[hands-on walkthrough](docs/WALKTHROUGH.md).** The guide walks through prerequisites, setup, building each component, deploying, verifying, troubleshooting and adapting the project to your own.

A small serverless gateway that lets internal applications call Claude on Amazon Bedrock without handing every app Bedrock permissions. Applications sign requests with IAM (SigV4) to an HTTP API; one Lambda validates the request, caps token usage, calls Bedrock, and returns a trimmed response. Only the Lambda's execution role can invoke the model, and only that one model.

![Architecture](docs/architecture.svg)

## API

`POST /v1/chat` (IAM auth)

```json
{ "prompt": "Summarise the incident timeline in three bullets.", "max_tokens": 300 }
```

```json
{ "reply": "...", "model": "us.anthropic.claude-3-5-sonnet-20241022-v2:0", "usage": { "input_tokens": 41, "output_tokens": 118 } }
```

| Status | Meaning |
|---|---|
| 200 | Success |
| 400 | Invalid JSON, empty prompt, prompt over `MAX_PROMPT_CHARS`, bad `max_tokens` |
| 403 | Missing or invalid SigV4 signature (rejected by API Gateway) |
| 429 | Throttled by API Gateway stage limits, or Bedrock throttling |
| 502 | Bedrock error |

## Guard rails

- **IAM auth** on the route; callers need `execute-api:Invoke` on this API only.
- **Throttling**: 10 req/s steady, 20 burst by default (`throttle_rate`, `throttle_burst`).
- **Input limits**: prompt length and `max_tokens` (default ceiling 1000) are enforced in the Lambda, so one caller cannot run up the bill with a single call.
- **Least-privilege role**: `bedrock:InvokeModel` on one inference profile and its underlying foundation models; no wildcard resource.
- **No prompt logging** by default. Set `LOG_PROMPTS=true` for debugging in non-production only.

## Layout

```
lambda/lambda_function.py   handler (edge-ai-gateway-backend)
terraform/                  Lambda, role, HTTP API, stage throttling, logs, alarms
tests/                      handler tests with a stubbed Bedrock client
docs/                       architecture and console evidence
```

## Deploy

Enable model access for the Claude model in the Bedrock console first (Bedrock -> Model access), in the same region.

```bash
cd terraform
terraform init
terraform apply
```

Call it (needs `awscurl` or any SigV4-capable client):

```bash
awscurl --service execute-api --region us-east-1 \
  -X POST "$(terraform output -raw invoke_url)/v1/chat" \
  -d '{"prompt":"hello","max_tokens":100}'
```

## Tests

```bash
pip install -r tests/requirements.txt
pytest -q
```

## Console evidence

| | |
|---|---|
| ![Lambda code](docs/screenshots/01-lambda-function-code.png) | First version of `edge-ai-gateway-backend` calling `invoke_model` with the Claude Sonnet inference profile. |
| ![Role policy](docs/screenshots/02-execution-role-bedrock-policy.png) | Inline policy on the execution role allowing `bedrock:InvokeModel` and `InvokeModelWithResponseStream`. The first iteration used `Resource: "*"`; the Terraform here narrows it to the model ARNs. |
| ![Test event](docs/screenshots/03-lambda-test-event.png) | Console test event used to exercise the function before the API was attached. |
