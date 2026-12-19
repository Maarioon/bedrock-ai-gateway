# bedrock-ai-gateway: step-by-step guide

> Follow this document from top to bottom and you will have the whole project running on your own machine, understand every moving part, and know exactly what to change to build your own version. Commands are given for **Windows PowerShell** and for **macOS / Linux (bash)** wherever they differ.

## Contents

1. [What you are building](#what-you-are-building)
2. [Prerequisites](#prerequisites)
3. [Get the code](#get-the-code)
4. [Project map: what every file is for](#project-map-what-every-file-is-for)
5. [Set up your local environment](#set-up-your-local-environment)
6. [Build and understand it, step by step](#build-and-understand-it-step-by-step)
7. [Deploy the infrastructure](#deploy-the-infrastructure)
8. [Verify it works](#verify-it-works)
9. [How the CI pipeline protects you](#how-the-ci-pipeline-protects-you)
10. [Make it your own](#make-it-your-own)
11. [Troubleshooting](#troubleshooting)
12. [Clean up](#clean-up)
13. [Further reading](#further-reading)

## What you are building

A small serverless gateway that lets internal applications call Claude on Amazon Bedrock without handing every app Bedrock permissions. Applications sign requests with IAM (SigV4) to an HTTP API; one Lambda validates the request, caps token usage, calls Bedrock, and returns a trimmed response. Only the Lambda's execution role can invoke the model, and only that one model.

![Architecture](architecture.svg)

*Figure 1: the architecture you will assemble. The same diagram, with a written walkthrough of every box and arrow, is in [architecture.md](architecture.md).*

| | |
|---|---|
| Difficulty | Intermediate |
| Time to reproduce | 3 to 5 hours including cloud deployment |
| What you need | Git, Python 3.11+, Terraform 1.5+, AWS CLI v2 |
| Cloud cost | Deploying the Terraform creates billable AWS resources; see [Clean up](#clean-up). Running the tests costs nothing. |

**How much has been verified.** The unit tests pass (6 tests on the last run). `terraform validate` passes for the Terraform in this repo, but it has **not** been applied to a real AWS account by the author, so read the plan carefully before you apply. Anything not listed here is a design described in the documentation rather than something measured.

## Prerequisites

Install each tool below, then run its check command. Every check should print a version number rather than an error.

| Tool | Windows (PowerShell) | macOS (Homebrew) | Check |
|---|---|---|---|
| Git | `winget install --id Git.Git -e` | `brew install git` | `git --version` |
| Python 3.12+ | `winget install --id Python.Python.3.12 -e` | `brew install python@3.12` | `python --version` |
| Terraform 1.6.0+ | `winget install --id Hashicorp.Terraform -e` | `brew install hashicorp/tap/terraform` | `terraform version` |
| AWS CLI v2 | `winget install --id Amazon.AWSCLI -e` | `brew install awscli` | `aws --version` |

On Linux use your package manager (`apt`, `dnf`, ...) or the vendor's download page for the same tools.

**An AWS account** is also required for the deployment steps. Create one at <https://aws.amazon.com>, then create an IAM user or SSO profile for yourself (do not use the root user for daily work), and configure it:

```bash
aws configure sso        # recommended: short-lived credentials
# or: aws configure         # access key + secret for an IAM user
aws sts get-caller-identity   # prints the account you are about to change
```
Always run that last command before `terraform apply`. It prints the account ID and ARN that Terraform will act on. **Never paste that account ID into a public repository, issue or screenshot.**

## Get the code

```bash
git clone https://github.com/Maarioon/bedrock-ai-gateway.git
cd bedrock-ai-gateway
```
Look around before you run anything:

```bash
ls            # macOS / Linux
dir           # Windows
```
## Project map: what every file is for

| Path | What it is |
|---|---|
| `.editorconfig` | Editor formatting rules |
| `.github/workflows/ci.yml` | GitHub Actions pipeline (lint, test, validate on every push and pull request) |
| `.gitignore` | Files Git must never track (virtualenvs, state, secrets) |
| `LICENSE` | MIT license |
| `README.md` | Project overview |
| `docs/architecture.md` | Documentation |
| `docs/architecture.svg` | Architecture diagram (vector) |
| `lambda/lambda_function.py` | edge-ai-gateway-backend: validate, cap, invoke Bedrock, return a trimmed response. |
| `terraform/.terraform.lock.hcl` | Pinned provider checksums (commit this file) |
| `terraform/main.tf` | Terraform configuration (12 resources, 2 outputs) |
| `terraform/variables.tf` | Terraform configuration (5 variables) |
| `terraform/versions.tf` | Terraform and provider version pins |
| `tests/conftest.py` | pytest configuration so tests can import the project from the repo root |
| `tests/requirements.txt` | Python dependencies |
| `tests/test_handler.py` | Unit tests (6 test functions) |
| `docs/screenshots/*.png` | 3 screenshots of the working system (account identifiers are blurred) |

## Set up your local environment

**Step 1. Create an isolated Python environment** so this project's packages do not mix with anything else on your machine.

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
If PowerShell refuses to run the script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and retry.

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```
Your prompt now starts with `(.venv)`. Everything you install from here stays inside this folder.

**Step 2. Install the dependencies.**

```bash
pip install pytest
```
**Step 3. Run the tests.** This is the quickest way to prove your environment is correct.

```bash
python -m pytest -v
```
What you should see: every test line ending in `PASSED`, and a final summary like:

```text
6 passed, 1 warning in 0.66s
```
## Build and understand it, step by step

This is the heart of the guide. Each step explains **what** you are building, **why** it is designed that way, and shows the real code from this repository so you can copy the approach for your own project.

### Step 1. edge-ai-gateway-backend: validate, cap, invoke Bedrock, return a trimmed response.

**What and why.** edge-ai-gateway-backend: validate, cap, invoke Bedrock, return a trimmed response.

**Files for this step:** `lambda/lambda_function.py`

`lambda/lambda_function.py` explained: edge-ai-gateway-backend: validate, cap, invoke Bedrock, return a trimmed response.

| Name | Kind | Signature | Notes |
|---|---|---|---|
| `_bedrock` | def | `()` | see source |
| `_resp` | def | `(status: int, body: dict)` | see source |
| `parse_request` | def | `(event: dict)` | Return (prompt, max_tokens) or raise ValueError with a client-safe message. Raises: `ValueError('body must be a JSON object')`; `ValueError('prompt is required')`; `ValueError(f'prompt exceeds {MAX_PROMPT_CHARS} characters')` |
| `lambda_handler` | def | `(event, context=None)` | see source |

**Reading guide.** Read the code in this order; each entry says what the function takes, what it decides, what it calls and what it gives back, so you can follow the logic before reading the lines.

- `_bedrock` (line 22)
  - **Decides on** `_client is None`
  - **Calls** `client`, `Config`
  - **Returns** `_client`
- `_resp` (line 32)
  - **Takes** `status` (`int`), `body` (`dict`)
  - **Calls** `dumps`
  - **Returns** `{'statusCode': status, 'headers': {'Content-Type': 'application/json',`
- `parse_request` (line 40): Return (prompt, max_tokens) or raise ValueError with a client-safe message.
  - **Takes** `event` (`dict`)
  - **Decides on** `not isinstance(data, dict)`; `not isinstance(prompt, str) or not prompt.strip()`; `len(prompt) > MAX_PROMPT_CHARS`; `not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or (not 1 <= max`
  - **Calls** `loads`, `ValueError`
  - **Returns** `(prompt, max_tokens)`
  - **Raises** `ValueError('body must be a JSON object')`; `ValueError('prompt is required')`; `ValueError(f'prompt exceeds {MAX_PROMPT_CHARS} characters')`
- `lambda_handler` (line 62)
  - **Takes** `event`, `context`
  - **Decides on** `LOG_PROMPTS`; `code in {'ThrottlingException', 'TooManyRequestsException'}`
  - **Calls** `info`, `_resp`, `parse_request`, `invoke_model`, `loads`, `dumps`, `read`, `error`
  - **Returns** `_resp(200, {'reply': text, 'model': MODEL_ID, 'usage': usage})`; `_resp(400, {'error': str(exc)})`; `_resp(502, {'error': 'upstream model error'})`

<details>
<summary><code>lambda/lambda_function.py</code> (93 lines) &mdash; click to read the full file</summary>

```python
"""edge-ai-gateway-backend: validate, cap, invoke Bedrock, return a trimmed response."""
import json
import logging
import os

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

MODEL_ID = os.environ.get("MODEL_ID", "us.anthropic.claude-3-5-sonnet-20241022-v2:0")
MAX_PROMPT_CHARS = int(os.environ.get("MAX_PROMPT_CHARS", "8000"))
MAX_TOKENS_CEILING = int(os.environ.get("MAX_TOKENS_CEILING", "1000"))
DEFAULT_MAX_TOKENS = int(os.environ.get("DEFAULT_MAX_TOKENS", "300"))
LOG_PROMPTS = os.environ.get("LOG_PROMPTS", "false").lower() == "true"

log = logging.getLogger()
log.setLevel(logging.INFO)

_client = None


def _bedrock():
    global _client
    if _client is None:
        _client = boto3.client(
            "bedrock-runtime",
            config=Config(read_timeout=20, retries={"max_attempts": 2, "mode": "standard"}),
        )
    return _client


def _resp(status: int, body: dict):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(body),
    }


def parse_request(event: dict):
    """Return (prompt, max_tokens) or raise ValueError with a client-safe message."""
    raw = event.get("body") or ""
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        raise ValueError("body must be valid JSON")
    if not isinstance(data, dict):
        raise ValueError("body must be a JSON object")

    prompt = data.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt is required")
    if len(prompt) > MAX_PROMPT_CHARS:
        raise ValueError(f"prompt exceeds {MAX_PROMPT_CHARS} characters")

    max_tokens = data.get("max_tokens", DEFAULT_MAX_TOKENS)
    if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or not 1 <= max_tokens <= MAX_TOKENS_CEILING:
        raise ValueError(f"max_tokens must be an integer between 1 and {MAX_TOKENS_CEILING}")
    return prompt, max_tokens


def lambda_handler(event, context=None):
    try:
        prompt, max_tokens = parse_request(event)
    except ValueError as exc:
        return _resp(400, {"error": str(exc)})

    if LOG_PROMPTS:
        log.info("prompt=%r", prompt)

    try:
        out = _bedrock().invoke_model(
            modelId=MODEL_ID,
            contentType="application/json",
            accept="application/json",
            body=json.dumps({
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": max_tokens,
                "messages": [{"role": "user", "content": prompt}],
            }),
        )
        payload = json.loads(out["body"].read())
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        log.error("bedrock error: %s", code)
        if code in {"ThrottlingException", "TooManyRequestsException"}:
            return _resp(429, {"error": "model is busy, retry shortly"})
        return _resp(502, {"error": "upstream model error"})

    text = "".join(part.get("text", "") for part in payload.get("content", []) if part.get("type") == "text")
    usage = payload.get("usage", {})
    log.info(json.dumps({"input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens")}))
    return _resp(200, {"reply": text, "model": MODEL_ID, "usage": usage})
```

</details>

**Checkpoint 1.** Run `python -m pytest -v` again; the tests that exercise these files must still pass. If a test fails, the failure message names the exact function and the expected value.

### Environment variables this project reads

Set these in the same terminal before running the commands that need them. Never commit real values.

| Variable | Used in |
|---|---|
| `DEFAULT_MAX_TOKENS` | `lambda/lambda_function.py` |
| `LOG_PROMPTS` | `lambda/lambda_function.py` |
| `MAX_PROMPT_CHARS` | `lambda/lambda_function.py` |
| `MAX_TOKENS_CEILING` | `lambda/lambda_function.py` |
| `MODEL_ID` | `lambda/lambda_function.py` |

Windows PowerShell:

```powershell
$env:DEFAULT_MAX_TOKENS = "your-value-here"
$env:LOG_PROMPTS = "your-value-here"
$env:MAX_PROMPT_CHARS = "your-value-here"
$env:MAX_TOKENS_CEILING = "your-value-here"
$env:MODEL_ID = "your-value-here"
```
macOS / Linux:

```bash
export DEFAULT_MAX_TOKENS="your-value-here"
export LOG_PROMPTS="your-value-here"
export MAX_PROMPT_CHARS="your-value-here"
export MAX_TOKENS_CEILING="your-value-here"
export MODEL_ID="your-value-here"
```
### Commands and notes from the project documentation

These sections come from the project's own README and cover the project-specific commands in the order the author uses them.

**Deploy**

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

**Tests**

```bash
pip install -r tests/requirements.txt
pytest -q
```

## Deploy the infrastructure

> **Read this first.** The commands below create real AWS resources in your account, and some of them cost money while they exist. `terraform plan` is free and changes nothing, so always run it and read it before `apply`. When you finish experimenting run `terraform destroy` (see [Clean up](#clean-up)).

### Terraform root: `terraform`

Files: `main.tf`, `variables.tf`, `versions.tf`. Providers: aws.

**Variables you can set**

| Variable | Type | Default | Meaning |
|---|---|---|---|
| `region` | `string` | `"us-east-1"` | see the file |
| `model_id` | `string` | `"us.anthropic.claude-3-5-sonnet-20241022-v2:0"` | Bedrock model or inference profile ID. |
| `foundation_model_id` | `string` | `"anthropic.claude-3-5-sonnet-20241022-v2:0"` | Underlying foundation model that the inference profile routes to. |
| `throttle_rate` | `number` | `10` | see the file |
| `throttle_burst` | `number` | `20` | see the file |

**Resources it creates and why each exists**

| Resource | Name | Purpose |
|---|---|---|
| `aws_iam_role` | `lambda` | IAM role that a service or user assumes |
| `aws_iam_role_policy` | `bedrock` | Inline permissions attached to a role |
| `aws_iam_role_policy_attachment` | `logs` | Attaches a managed policy to a role |
| `aws_cloudwatch_log_group` | `lambda` | CloudWatch log group |
| `aws_lambda_function` | `gateway` | Lambda function |
| `aws_apigatewayv2_api` | `this` | API Gateway HTTP/WebSocket API |
| `aws_apigatewayv2_integration` | `lambda` | Supporting resource; see the file |
| `aws_apigatewayv2_route` | `chat` | Supporting resource; see the file |
| `aws_cloudwatch_log_group` | `access` | CloudWatch log group |
| `aws_apigatewayv2_stage` | `default` | Supporting resource; see the file |
| `aws_lambda_permission` | `apigw` | Allows another service to invoke a function |
| `aws_cloudwatch_metric_alarm` | `errors` | CloudWatch alarm on a metric |

**Outputs printed after apply:** `invoke_url`, `caller_policy_resource`

**Step 1. Move into the folder and download the providers**

```bash
cd terraform
terraform init
```
`init` downloads the provider plugins and prepares the working directory. It is safe to run repeatedly.

**Step 2. Format and validate** (catches typos and wrong argument names without touching AWS)

```bash
terraform fmt -check
terraform validate
```
You should see `Success! The configuration is valid.`

**Step 3. (Optional) override variables.** Create `terraform.tfvars` next to the `.tf` files. It is git-ignored, so values stay private:

```hcl
region = "us-east-1"
model_id = "us.anthropic.claude-3-5-sonnet-20241022-v2:0"
foundation_model_id = "anthropic.claude-3-5-sonnet-20241022-v2:0"
throttle_rate = 10
throttle_burst = 20
```
**Step 4. Preview the changes**

```bash
terraform plan -out tfplan
```
Read the list. `+` means create, `~` update in place, `-` destroy. On a first run you should see only `+` lines. If you see anything you do not understand, stop and ask before continuing.

**Step 5. Apply exactly the plan you reviewed**

```bash
terraform apply tfplan
```
**Step 6. Confirm the result**

```bash
terraform output
terraform state list
```
<details>
<summary><code>terraform/main.tf</code> (149 lines) &mdash; click to read the full file</summary>

```hcl
data "aws_caller_identity" "current" {}

data "archive_file" "lambda" {
  type        = "zip"
  source_file = "${path.module}/../lambda/lambda_function.py"
  output_path = "${path.module}/.build/lambda.zip"
}

# ------------------------------------------------------------------ execution role
data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "bedrock" {
  statement {
    sid     = "InvokeOneModel"
    actions = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = [
      "arn:aws:bedrock:${var.region}:${data.aws_caller_identity.current.account_id}:inference-profile/${var.model_id}",
      "arn:aws:bedrock:*::foundation-model/${var.foundation_model_id}",
    ]
  }
}

resource "aws_iam_role" "lambda" {
  name               = "edge-ai-gateway-backend-role"
  assume_role_policy = data.aws_iam_policy_document.trust.json
}

resource "aws_iam_role_policy" "bedrock" {
  name   = "bedrock-invoke-one-model"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.bedrock.json
}

resource "aws_iam_role_policy_attachment" "logs" {
  role       = aws_iam_role.lambda.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

# ------------------------------------------------------------------ function
resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/edge-ai-gateway-backend"
  retention_in_days = 30
}

resource "aws_lambda_function" "gateway" {
  function_name    = "edge-ai-gateway-backend"
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.12"
  handler          = "lambda_function.lambda_handler"
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256
  timeout          = 25
  memory_size      = 256

  environment {
    variables = {
      MODEL_ID = var.model_id
    }
  }

  depends_on = [aws_cloudwatch_log_group.lambda, aws_iam_role_policy_attachment.logs]
}

# ------------------------------------------------------------------ http api
resource "aws_apigatewayv2_api" "this" {
  name          = "bedrock-ai-gateway"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "lambda" {
  api_id                 = aws_apigatewayv2_api.this.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.gateway.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "chat" {
  api_id             = aws_apigatewayv2_api.this.id
  route_key          = "POST /v1/chat"
  target             = "integrations/${aws_apigatewayv2_integration.lambda.id}"
  authorization_type = "AWS_IAM"
}

resource "aws_cloudwatch_log_group" "access" {
  name              = "/aws/apigateway/bedrock-ai-gateway"
  retention_in_days = 30
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.this.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_rate_limit  = var.throttle_rate
    throttling_burst_limit = var.throttle_burst
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.access.arn
    format = jsonencode({
      requestId = "$context.requestId"
      caller    = "$context.identity.userArn"
      route     = "$context.routeKey"
      status    = "$context.status"
      latency   = "$context.responseLatency"
    })
  }
}

resource "aws_lambda_permission" "apigw" {
  statement_id  = "AllowHttpApiInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.gateway.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.this.execution_arn}/*/*"
}

# ------------------------------------------------------------------ alarms
resource "aws_cloudwatch_metric_alarm" "errors" {
  alarm_name          = "bedrock-ai-gateway-lambda-errors"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.gateway.function_name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 5
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
}

output "invoke_url" {
  value = aws_apigatewayv2_api.this.api_endpoint
}

output "caller_policy_resource" {
  description = "Grant this ARN in callers' execute-api:Invoke statements."
  value       = "${aws_apigatewayv2_api.this.execution_arn}/*/POST/v1/chat"
}
```

</details>

<details>
<summary><code>terraform/variables.tf</code> (26 lines) &mdash; click to read the full file</summary>

```hcl
variable "region" {
  type    = string
  default = "us-east-1"
}

variable "model_id" {
  type        = string
  default     = "us.anthropic.claude-3-5-sonnet-20241022-v2:0"
  description = "Bedrock model or inference profile ID."
}

variable "foundation_model_id" {
  type        = string
  default     = "anthropic.claude-3-5-sonnet-20241022-v2:0"
  description = "Underlying foundation model that the inference profile routes to."
}

variable "throttle_rate" {
  type    = number
  default = 10
}

variable "throttle_burst" {
  type    = number
  default = 20
}
```

</details>

<details>
<summary><code>terraform/versions.tf</code> (25 lines) &mdash; click to read the full file</summary>

```hcl
terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      ManagedBy = "terraform"
      Service   = "bedrock-ai-gateway"
    }
  }
}
```

</details>

## Verify it works

The tests are the executable specification of the behaviour. Run them all, then one file or one test while you work:

```bash
python -m pytest -v
python -m pytest tests/ -k <word-in-test-name> -v
```
| Test file | Test | What it proves |
|---|---|---|
| `tests/test_handler.py` | `test_success_returns_reply_and_usage` | Success returns reply and usage. |
| `tests/test_handler.py` | `test_default_max_tokens_applied` | Default max tokens applied. |
| `tests/test_handler.py` | `test_rejects_bad_input_without_calling_model` | Rejects bad input without calling model. |
| `tests/test_handler.py` | `test_missing_body_is_400` | Missing body is 400. |
| `tests/test_handler.py` | `test_throttling_maps_to_429` | Throttling maps to 429. |
| `tests/test_handler.py` | `test_other_bedrock_errors_map_to_502_without_leaking_details` | Other bedrock errors map to 502 without leaking details. |

To see that a test genuinely protects behaviour, break the code on purpose (for example change a threshold constant), run the tests, watch the matching test fail with a clear message, then undo the change.

## How the CI pipeline protects you

`.github/workflows/ci.yml` runs automatically on every push and pull request on GitHub, so nobody can merge code that breaks the checks. Its steps, in order:


Open the **Actions** tab of your fork to watch it run. A red cross means a step failed; click it to read the log, fix the cause locally with the same command, and push again.

<details>
<summary><code>.github/workflows/ci.yml</code> (31 lines) &mdash; click to read the full file</summary>

```yaml
name: ci

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install -r tests/requirements.txt
      - run: pytest -q

  terraform:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: hashicorp/setup-terraform@v3
        with:
          terraform_version: 1.9.5
      - run: terraform -chdir=terraform fmt -check -recursive
      - run: terraform -chdir=terraform init -backend=false
      - run: terraform -chdir=terraform validate
```

</details>

## Make it your own

Follow this checklist to turn the project into your own, not a copy of mine:

1. **Fork or copy.** Click *Fork* on GitHub (or `git clone` then delete `.git` and run `git init`) so history starts clean.
2. **Rename identifiers.** Search for the project's resource and package names and replace them with yours: `git grep -n "<old-name>"`.
3. **Set your own values.** Put your region, domain names and sizing in `terraform.tfvars`; nothing account-specific is committed. Never commit state files or credentials.
4. **Change one resource at a time.** Edit a `.tf` file, run `terraform plan`, read the diff, apply, and commit. Small steps are easy to roll back.
5. **Keep the tests green.** They are your safety net when you change thresholds, schemas or rules.
6. **Update the diagram** in `docs/architecture.svg` and the notes in `docs/architecture.md` whenever the design changes, so the documentation stays true.
7. **Never commit secrets or account IDs.** Use environment variables or a secret manager; `.gitignore` already excludes common secret files.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `python` is not recognized | Python not on PATH | Reinstall and tick *Add python.exe to PATH*; or use `py` on Windows |
| `ModuleNotFoundError` when running tests | Virtual environment not active or dependencies not installed | Activate `.venv`, then re-run the install command |
| PowerShell: *running scripts is disabled* | Execution policy | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `pytest` collects 0 tests | Wrong directory | Run it from the repository root, where `conftest.py` lives |
| `Error: No valid credential sources found` | AWS credentials missing or expired | `aws sso login` or `aws configure`, then `aws sts get-caller-identity` |
| `AccessDenied` during apply | The IAM identity lacks permission | Attach the permissions the failing service needs; the message names the action |
| `BucketAlreadyExists` / name taken | S3 and some other names are global | Add a unique suffix variable to the name |
| `Error acquiring the state lock` | A previous run was interrupted | Confirm nobody else is running, then `terraform force-unlock <ID>` |
| Plan wants to destroy something unexpectedly | Resource renamed or moved | Use `terraform state mv` or a `moved` block instead of recreating |
| Provider download fails (`PROTOCOL_ERROR`, timeout) | Flaky network | Re-run `terraform init`; set `TF_PLUGIN_CACHE_DIR` to cache providers |

## Clean up

Destroy cloud resources as soon as you finish so they stop costing money:

```bash
terraform destroy
```
Review the list, type `yes`, and wait. Afterwards check the AWS console (or `terraform state list`, which should be empty). Some resources such as KMS keys are scheduled for deletion after a waiting period; that is normal.

Leave the Python environment with `deactivate` and delete the `.venv` folder when you no longer need it.

## Further reading

- [Terraform AWS provider docs](https://registry.terraform.io/providers/hashicorp/aws/latest/docs)
- [pytest documentation](https://docs.pytest.org/)
- [AWS documentation](https://docs.aws.amazon.com/)
- [Amazon Bedrock documentation](https://docs.aws.amazon.com/bedrock/)
- [GitHub Actions documentation](https://docs.github.com/actions)

- Architecture write-up for this repo: [architecture.md](architecture.md)

