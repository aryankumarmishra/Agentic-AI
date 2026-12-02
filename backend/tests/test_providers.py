import json

import httpx

from app.config import settings
from app.providers import Provider
from app.workflow import CODE_RESPONSE_FORMAT, WritingResult


async def test_ollama_json_mode_and_response_validation(monkeypatch):
    cfg = settings()
    monkeypatch.setattr(cfg, "llm_provider", "ollama")
    client = httpx.AsyncClient

    def respond(request):
        body = json.loads(request.content)
        assert body["format"] == CODE_RESPONSE_FORMAT
        assert "maxLength" not in json.dumps(body["format"])
        assert body["messages"][0]["role"] == "system"
        return httpx.Response(200, json={"message": {"content": json.dumps({
            "answer": "Changed the mutable default.", "proposed_code": "def add(value, values=None):\n    return value\n",
        })}, "eval_count": 23})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
    result, tokens = await Provider().complete("Return JSON.", "Review source", response_format=CODE_RESPONSE_FORMAT)
    assert WritingResult.model_validate_json(result).proposed_code
    assert tokens == 23
