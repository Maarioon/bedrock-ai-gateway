import io
import json

import lambda_function as fn
from botocore.exceptions import ClientError


class FakeBedrock:
    def __init__(self, payload=None, error=None):
        self.payload, self.error, self.calls = payload, error, []

    def invoke_model(self, **kw):
        self.calls.append(kw)
        if self.error:
            raise ClientError({"Error": {"Code": self.error, "Message": "x"}}, "InvokeModel")
        return {"body": io.BytesIO(json.dumps(self.payload).encode())}


def ev(body):
    return {"body": json.dumps(body) if not isinstance(body, str) else body}


def use(monkeypatch, fake):
    monkeypatch.setattr(fn, "_bedrock", lambda: fake)
    return fake


OK = {"content": [{"type": "text", "text": "hello"}], "usage": {"input_tokens": 3, "output_tokens": 1}}


def test_success_returns_reply_and_usage(monkeypatch):
    fake = use(monkeypatch, FakeBedrock(OK))
    r = fn.lambda_handler(ev({"prompt": "hi", "max_tokens": 50}))
    assert r["statusCode"] == 200
    body = json.loads(r["body"])
    assert body["reply"] == "hello" and body["usage"]["output_tokens"] == 1
    sent = json.loads(fake.calls[0]["body"])
    assert sent["max_tokens"] == 50 and sent["messages"][0]["content"] == "hi"


def test_default_max_tokens_applied(monkeypatch):
    fake = use(monkeypatch, FakeBedrock(OK))
    fn.lambda_handler(ev({"prompt": "hi"}))
    assert json.loads(fake.calls[0]["body"])["max_tokens"] == fn.DEFAULT_MAX_TOKENS


def test_rejects_bad_input_without_calling_model(monkeypatch):
    fake = use(monkeypatch, FakeBedrock(OK))
    for body in ["not json", "[]", {"prompt": ""}, {"prompt": 5}, {"prompt": "x" * (fn.MAX_PROMPT_CHARS + 1)},
                 {"prompt": "hi", "max_tokens": 0}, {"prompt": "hi", "max_tokens": fn.MAX_TOKENS_CEILING + 1},
                 {"prompt": "hi", "max_tokens": True}, {"prompt": "hi", "max_tokens": "9"}]:
        assert fn.lambda_handler(ev(body))["statusCode"] == 400, body
    assert fake.calls == []


def test_missing_body_is_400(monkeypatch):
    use(monkeypatch, FakeBedrock(OK))
    assert fn.lambda_handler({})["statusCode"] == 400


def test_throttling_maps_to_429(monkeypatch):
    use(monkeypatch, FakeBedrock(error="ThrottlingException"))
    assert fn.lambda_handler(ev({"prompt": "hi"}))["statusCode"] == 429


def test_other_bedrock_errors_map_to_502_without_leaking_details(monkeypatch):
    use(monkeypatch, FakeBedrock(error="AccessDeniedException"))
    r = fn.lambda_handler(ev({"prompt": "hi"}))
    assert r["statusCode"] == 502
    assert "AccessDenied" not in r["body"]
