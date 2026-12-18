# Architecture

![Architecture](architecture.svg)

## Request path

Client (SigV4) -> HTTP API route `POST /v1/chat` -> Lambda proxy integration -> `bedrock-runtime:InvokeModel` -> response mapped back to a minimal JSON body.

## Why a gateway

- Callers never receive Bedrock permissions; they get one narrow `execute-api:Invoke`.
- Central place for limits, logging policy, model choice and (later) caching, PII scrubbing and per-caller quotas.
- Switching model or provider is a one-variable change instead of changing every application.

## IAM

| Principal | Allowed |
|---|---|
| Caller role/user | `execute-api:Invoke` on `arn:aws:execute-api:REGION:ACCT:API_ID/*/POST/v1/chat` |
| Lambda execution role | `bedrock:InvokeModel` on the inference profile + foundation model ARNs; CloudWatch Logs write |

## Limits to know

- API Gateway HTTP API timeout is 30 s; Lambda timeout is set to 25 s. Long generations need streaming (`InvokeModelWithResponseStream` + Lambda response streaming / a function URL) - not implemented here.
- Cross-region inference profiles can route to another US region; data stays within the profile's geography.
