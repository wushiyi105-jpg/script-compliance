"""Runtime model client behaviour: explicit failure, strict JSON, evidence payload."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from script_compliance.domain.facts import build_facts
from script_compliance.domain.model import (
    HttpTransport,
    ModelConfig,
    ModelHTTPError,
    ModelNotConfigured,
    ModelOutputError,
    ModelTimeout,
    call_model,
    config_from_env,
    parse_output,
)
from tests.fixture_model import build_output


class _Transport:
    def __init__(self, body: dict[str, Any], status: int = 200) -> None:
        self.body = body
        self.status = status
        self.last: dict[str, Any] | None = None

    def post(self, url: str, headers: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
        self.last = payload
        if self.status >= 400:
            raise ModelHTTPError(f"模型返回 HTTP {self.status}")
        return self.body


def _config() -> ModelConfig:
    return ModelConfig(base_url="http://model.local/v1", model="synthetic", api_key="k", timeout=5)


def _sample() -> dict[str, Any]:
    root = Path(__file__).resolve().parents[1]
    return json.loads((root / "examples" / "script-compliance-case.json").read_text("utf-8"))


def test_missing_config_is_explicit() -> None:
    with pytest.raises(ModelNotConfigured):
        config_from_env({})


def test_parse_rejects_missing_and_extra_keys() -> None:
    with pytest.raises(ModelOutputError):
        parse_output('{"summary": "x"}')
    full = {"summary": "x", "findings": [], "rewrites": [], "checklist": [], "extra": 1}
    with pytest.raises(ModelOutputError):
        parse_output(json.dumps(full))
    with pytest.raises(ModelOutputError):
        parse_output("not json")
    with pytest.raises(ModelOutputError):
        parse_output("[1, 2]")


def test_payload_carries_blacklist_evidence() -> None:
    case = _sample()
    facts = build_facts(case)
    output = build_output(facts)
    transport = _Transport({"choices": [{"message": {"content": json.dumps(output)}}]})
    parsed, count = call_model(case, facts, config=_config(), transport=transport)
    assert count == 1
    assert parsed["findings"]
    assert transport.last is not None
    user_message = transport.last["messages"][1]["content"]
    assert "RX-EXTREME" in user_message
    assert "H-02-1" in user_message


def test_http_error_is_explicit() -> None:
    case = _sample()
    facts = build_facts(case)
    with pytest.raises(ModelHTTPError):
        call_model(case, facts, config=_config(), transport=_Transport({}, status=500))


def test_timeout_is_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: Any, **kwargs: Any) -> None:
        raise httpx.TimeoutException("slow")

    monkeypatch.setattr(httpx.Client, "post", boom)
    with pytest.raises(ModelTimeout):
        HttpTransport(1).post("http://model.local", {}, {})


def test_empty_content_is_explicit() -> None:
    case = _sample()
    facts = build_facts(case)
    transport = _Transport({"choices": [{"message": {"content": "  "}}]})
    with pytest.raises(ModelOutputError):
        call_model(case, facts, config=_config(), transport=transport)
