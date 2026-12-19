# Hands-on walkthrough: a guarded gateway to Claude on Amazon Bedrock

Letting every application call an AI model directly means every application needs model permissions, and one buggy loop can run up a large bill. This project puts **one small, controlled front door** in front of Bedrock: callers sign requests with their own IAM identity, the gateway validates and caps every request, calls one specific model, and returns a trimmed answer. You will read each guard rail, test the input validation with real output, deploy it and call it with a signed request.

Time: about 90 minutes. You need Python 3.11+, Terraform 1.5+, AWS CLI v2, an AWS **lab** account, and **Bedrock model access enabled** for the Claude model you choose (Bedrock console > Model access). Calling a model costs money per token.

---

## The request path

```
client (SigV4-signed, IAM identity)
  -> API Gateway HTTP API  POST /v1/chat   [authorization: AWS_IAM, throttled]
  -> Lambda  edge-ai-gateway-backend       [validate input, cap tokens, call model]
  -> Bedrock InvokeModel  (one model only)
  <- {"reply": "...", "model": "...", "usage": {...}}
```

---

## Step 1. Read the guard rails in the order a request meets them

1. **Authentication** (`terraform/main.tf`, `aws_apigatewayv2_route.chat`): the route `POST /v1/chat` has `authorization_type = "AWS_IAM"`. A request without a valid SigV4 signature is rejected by API Gateway with 403 before your code runs. Callers need `execute-api:Invoke` on the ARN printed by the output `caller_policy_resource`. You decide *who* may call by IAM policy, with no API keys to leak.
2. **Throttling** (stage settings `throttling_rate_limit` / `throttling_burst_limit` from variables `throttle_rate`, `throttle_burst`; defaults 10 per second steady, 20 burst): protects the account's Bedrock quota and your wallet from a runaway client.
3. **Input validation** (`parse_request` in `lambda/lambda_function.py`): the body must be valid JSON object, `prompt` a non-empty string at most `MAX_PROMPT_CHARS` (default 8000) long, and `max_tokens` an integer from 1 to `MAX_TOKENS_CEILING` (default 1000; default value 300 when omitted). Booleans are explicitly rejected (in Python `True` is an `int`).
4. **Least-privilege model access** (`aws_iam_policy_document.bedrock`): the Lambda role may call `bedrock:InvokeModel` and `InvokeModelWithResponseStream` on exactly one inference profile and its underlying foundation model, no wildcard resource.
5. **Privacy:** prompts are **not logged** unless `LOG_PROMPTS=true`; only token counts are logged.
6. **Alarm:** `bedrock-ai-gateway-lambda-errors` fires when the function records 5 or more errors in 5 minutes.

---

## Step 2. Prove the validation with real inputs (no AWS needed)

`parse_request` is a function from an API Gateway event to `(prompt, max_tokens)` or a `ValueError` with a client-safe message. Try it from the repo root:

```powershell
git clone https://github.com/Maarioon/bedrock-ai-gateway.git
cd bedrock-ai-gateway
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r tests/requirements.txt
python
```

```python
import sys; sys.path.insert(0, "lambda")
import lambda_function as lf
for b in ['{"prompt":"hi","max_tokens":300}', 'not json', '{"prompt":"  "}',
          '{"prompt":"x","max_tokens":5000}', '{"prompt":"x","max_tokens":true}', '[1]']:
    try: print(b, "->", lf.parse_request({"body": b}))
    except ValueError as e: print(b, "-> 400:", e)
```

Output from a real run:

```text
{"prompt":"hi","max_tokens":300} -> ('hi', 300)
not json -> 400: body must be valid JSON
{"prompt":"  "} -> 400: prompt is required
{"prompt":"x","max_tokens":5000} -> 400: max_tokens must be an integer between 1 and 1000
{"prompt":"x","max_tokens":true} -> 400: max_tokens must be an integer between 1 and 1000
[1] -> 400: body must be a JSON object
```

Then run the unit tests: `pytest -q`. Everything that costs money (the model call) happens only **after** these checks pass, so bad requests cost nothing.

---

## Step 3. Read the model call and the error mapping

After validation, `lambda_handler` calls `bedrock-runtime.invoke_model` with the Anthropic Messages format (`anthropic_version: bedrock-2023-05-31`, `max_tokens`, one user message). The client is created lazily and reused across invocations (`_bedrock()`), with a 20 second read timeout and two retries in `standard` mode.

Error mapping is deliberately lossy so internals never leak:

| Situation | Response |
|---|---|
| Invalid input | 400 with the exact validation message |
| Bedrock `ThrottlingException` or `TooManyRequestsException` | 429 "model is busy, retry shortly" |
| Any other Bedrock client error | 502 "upstream model error" (the real error **code** is logged, not returned) |
| Success | 200 with `reply` (text parts joined), `model`, and `usage` (token counts) |

---

## Step 4. Deploy

```powershell
aws sso login
aws sts get-caller-identity
cd terraform
terraform init
terraform validate
terraform plan -out tfplan
terraform apply tfplan
terraform output
```

Variables you will want to review: `region`, `model_id` (an inference profile ID such as the default `us.anthropic.claude-3-5-sonnet-20241022-v2:0`), `foundation_model_id` (the underlying model ID the profile routes to) and the throttle numbers. Model availability and IDs change over time and differ by region; check the Bedrock console for the IDs available to you and make sure access is granted, otherwise every call returns a 502.

Outputs: `invoke_url` (the API endpoint) and `caller_policy_resource` (the ARN to grant to callers).

---

## Step 5. Call it with a signed request

An unsigned call is rejected, which is your first test:

```powershell
curl -i -X POST "<invoke_url>/v1/chat" -H "Content-Type: application/json" -d "{\"prompt\":\"hello\"}"
```

Expect HTTP `403` (an HTTP API answers `{"message":"Forbidden"}` for unsigned requests). Now sign the request. `awscurl` (a Python tool) signs with your CLI credentials:

```powershell
pip install awscurl
awscurl --service execute-api --region us-east-1 -X POST "<invoke_url>/v1/chat" `
  -H "Content-Type: application/json" `
  -d '{"prompt":"Summarise the incident timeline in three bullets.","max_tokens":200}'
```

The response is `{"reply": "...", "model": "...", "usage": {"input_tokens": N, "output_tokens": M}}`. In application code use the AWS SDK (which signs automatically) or `requests` with `requests-aws4auth`.

Try the failures on purpose: a 9,000 character prompt (400), `max_tokens: 5000` (400), a burst of 30 quick requests (some return 429 from API Gateway throttling).

---

## Step 6. Give an application permission to call it

Callers do not get Bedrock permissions; they get one narrow permission on the gateway:

```json
{ "Effect": "Allow", "Action": "execute-api:Invoke",
  "Resource": "<caller_policy_resource output>" }
```

Attach it to the application's role. Revoking AI access for an app is now a one-line policy change, and the API Gateway **access log** (`/aws/apigateway/bedrock-ai-gateway`, JSON with `requestId`, `caller` ARN, `route`, `status`, `latency`) tells you who called what and when.

---

## Step 7. Operate it

- **Cost control:** the token ceiling and throttles bound the worst case per second; add an AWS Budget and a CloudWatch alarm on token usage metrics for a monthly bound.
- **Observability:** the Lambda logs one JSON line with token counts per call. Chart them with CloudWatch Logs Insights.
- **Model changes:** switch models by changing `model_id` and `foundation_model_id` and re-applying. The IAM policy follows automatically because it is built from the same variables.
- **Content safety:** add Bedrock Guardrails if you need topic filters or PII redaction on prompts and responses; it is a parameter on the `invoke_model` call.

## Step 8. Clean up

```powershell
terraform destroy
```

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| 502 on every call | Model access not enabled, wrong model ID, or region mismatch | Enable access in the Bedrock console; verify the IDs and region |
| 403 `Forbidden` | Request unsigned or wrong path | Sign with SigV4 and use `POST /v1/chat` |
| 403 `not authorized to perform execute-api:Invoke` | Caller role lacks the policy | Grant `caller_policy_resource` |
| Slow first call | Lambda cold start | Expected; keep the timeout at 25 s |
| Timeouts on long answers | Output too long | Lower `max_tokens`; raise Lambda and API timeouts together |
