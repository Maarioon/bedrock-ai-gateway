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
