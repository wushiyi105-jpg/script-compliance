"""Runtime model client for script-compliance.

The model rewrites the flagged lines inside the hit evidence and writes a
compliance checklist. Missing configuration, timeouts, non-2xx responses and
malformed output fail loudly; no comparison sheet is produced from a fake answer.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

SUMMARY_MIN, SUMMARY_MAX = 80, 500

SYSTEM_PROMPT = """你是电商直播间的合规改写助手。程序已用黑名单逐行扫出违规表述，并给出每条命中的
位置、类别、严重度、要求处置（改写/删除）与依据标签。

你只做程序做不到的三件事：
1. 为每一行给出复核结论：命中编号必须与程序完全一致；
2. 把违规句改写成可以直接播报的合规表达；要求删除的句子不要改写，直接删掉；
3. 针对本次命中的每条依据，写一条主播可执行的合规提示。

硬性规则：
- severity、action、verdict 必须与程序一致，不得把禁播行判为通过，不得把必删行改成改写；
- 改写后不得再出现任何黑名单词，也不得保留原来的功效、最高级或限时承诺；
- 改写必须保留原句里所有阿拉伯数字（价格、规格、时效），不得新增原句没有的数字；
- removed_terms 只能取该行的命中词；rule_refs 只能取该行命中的依据标签；
- 不得提供规避审核的做法（换拼音、谐音、加空格、拆字等），不得声称平台已审核通过；
- 不改写就不算完成：required_action 为改写或删除的行必须逐条给出 rewrite。

只输出一个 JSON 对象，不要 Markdown 代码块，键固定为：
{
  "summary": "80-500 字综述：本次合规面、最严重的几类、改写口径",
  "findings": [
    {"line_id": "L-01", "hit_ids": ["H-01-1"], "verdict": "违规|通过",
     "severity": "高风险|禁播", "action": "改写|删除|无需改写",
     "note": "20-160 字判断说明，引用该行证据"}
  ],
  "rewrites": [
    {"line_id": "L-02", "original": "原句", "revised": "合规改写；删除行留空字符串",
     "removed_terms": ["命中的词"], "rule_refs": ["依据标签"]}
  ],
  "checklist": [
    {"rule_ref": "依据标签", "statement": "20-120 字可执行提示"}
  ]
}
findings 必须恰好覆盖全部台词行；rewrites 必须恰好覆盖需要改写或删除的行；
checklist 必须覆盖本次命中的全部依据标签。"""


PLANNER_SYSTEM = """你是电商直播话术的合规改写规划器。
必须遵循 tool-or-final 协议，每次只输出一个 JSON 对象。
允许两种动作，键集必须精确匹配：
1. 查证据：{"action":"tool","tool":"工具名","args":{...},"reason":"为什么现在查它"}
2. 收口：{"action":"final","output":{四个正式键},"reason":"为什么证据已足够"}

规则：
- 最多 5 步；final 之前必须至少成功调用一个只读工具，不能凭记忆直接收口。
- 工具只读，返回黑名单命中、台词原文、规则、严重度、类别与来源；不得要求修改或删除这些事实。
- final 的 output 必须与直接改写任务同一 schema，且只能基于工具实际返回的证据。
- 不得提供换拼音、谐音、加空格、拆字等规避审核的做法。
- 只输出 JSON，不要 Markdown 代码块，不要解释文本。

final output 固定四键：
{
  "summary": "80-500 字综述：本批合规面、最严重的几类、改写口径",
  "findings": [
    {"line_id": "L-01", "hit_ids": ["H-01-1"], "verdict": "违规|通过",
     "severity": "高风险|禁播", "action": "改写|删除|无需改写",
     "note": "20-160 字判断说明，引用该行证据"}
  ],
  "rewrites": [
    {"line_id": "L-02", "original": "原句", "revised": "合规改写；删除行留空字符串",
     "removed_terms": ["命中的词"], "rule_refs": ["依据标签"]}
  ],
  "checklist": [
    {"rule_ref": "依据标签", "statement": "20-120 字可执行提示"}
  ]
}
findings 必须恰好覆盖全部台词行；rewrites 必须恰好覆盖需要改写或删除的行；
checklist 必须覆盖本次命中的全部依据标签。"""



class ModelError(RuntimeError):
    """Base class for explicit model failures."""


class ModelNotConfigured(ModelError):
    """Raised when base url / model name are absent."""


class ModelTimeout(ModelError):
    """Raised when the model call exceeds the configured timeout."""


class ModelHTTPError(ModelError):
    """Raised on non-2xx model responses."""


class ModelOutputError(ModelError):
    """Raised when the model answer is not the required JSON object."""


@dataclass(frozen=True)
class ModelConfig:
    base_url: str
    model: str
    api_key: str
    timeout: float


class Transport(Protocol):
    def post(self, url: str, headers: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
        """Return the decoded JSON response body."""


def config_from_env(env: dict[str, str] | None = None) -> ModelConfig:
    source = os.environ if env is None else env
    base_url = (source.get("LLM_BASE_URL") or "").strip().rstrip("/")
    model = (source.get("LLM_MODEL") or "").strip()
    if not base_url or not model:
        raise ModelNotConfigured("LLM_BASE_URL 与 LLM_MODEL 必须配置；未配置时不会生成正式结果")
    timeout = float(source.get("LLM_TIMEOUT_SECONDS") or 30)
    return ModelConfig(
        base_url=base_url,
        model=model,
        api_key=source.get("LLM_API_KEY", ""),
        timeout=timeout,
    )


def resolve_config() -> ModelConfig:
    """Resolve the live environment/SQLite configuration at call time."""
    from script_compliance.domain import ai_settings

    return ai_settings.effective_config()


class HttpTransport:
    """httpx transport; one attempt, no silent retries."""

    def __init__(self, timeout: float) -> None:
        self._timeout = timeout

    def post(self, url: str, headers: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise ModelTimeout(f"模型调用超时（{self._timeout}s）") from exc
        except httpx.HTTPError as exc:
            raise ModelHTTPError(f"模型调用失败：{exc}") from exc
        if response.status_code >= 400:
            raise ModelHTTPError(f"模型返回 HTTP {response.status_code}: {response.text[:200]}")
        try:
            return response.json()
        except ValueError as exc:
            raise ModelOutputError("模型响应不是 JSON") from exc


def model_facts(facts: dict[str, Any]) -> dict[str, Any]:
    return {
        "room": facts["room"],
        "product": facts["product"],
        "policy": facts["policy"],
        "counts": facts["counts"],
        "lines": [
            {
                "line_id": line["line_id"],
                "speaker": line["speaker"],
                "text": line["text"],
                "verdict": line["verdict"],
                "max_severity": line["max_severity"],
                "required_action": line["required_action"],
                "numerals": line["numerals"],
                "hits": line["hits"],
            }
            for line in facts["lines"]
        ],
    }


def build_payload(case: dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    user_payload = {
        "case_id": case["case_id"],
        "context": case["context"],
        "facts": model_facts(facts),
    }
    return {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": "以下为唯一事实来源，请按系统提示输出 JSON：\n"
                + json.dumps(user_payload, ensure_ascii=False, sort_keys=True),
            },
        ]
    }


def _extract_content(response: dict[str, Any]) -> str:
    try:
        content = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ModelOutputError("模型响应缺少 choices[0].message.content") from exc
    if not isinstance(content, str) or not content.strip():
        raise ModelOutputError("模型返回了空内容")
    return content.strip()


def _strip_fence(text: str) -> str:
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return text


def parse_output(text: str) -> dict[str, Any]:
    body = _strip_fence(text)
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ModelOutputError(f"模型输出不是合法 JSON：{exc.msg}") from exc
    if not isinstance(data, dict):
        raise ModelOutputError("模型输出必须是 JSON 对象")
    expected = {"summary", "findings", "rewrites", "checklist"}
    missing = expected - set(data)
    extra = set(data) - expected
    if missing:
        raise ModelOutputError(f"模型输出缺少键：{sorted(missing)}")
    if extra:
        raise ModelOutputError(f"模型输出包含未知键：{sorted(extra)}")
    if not isinstance(data["summary"], str):
        raise ModelOutputError("summary 必须是字符串")
    for key in ("findings", "rewrites", "checklist"):
        if not isinstance(data[key], list):
            raise ModelOutputError(f"{key} 必须是数组")
    return data


def call_model(
    case: dict[str, Any],
    facts: dict[str, Any],
    config: ModelConfig | None = None,
    transport: Transport | None = None,
) -> tuple[dict[str, Any], int]:
    """Return (parsed_output, http_requests)."""
    cfg = config or resolve_config()
    client = transport or HttpTransport(cfg.timeout)
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    body = client.post(
        f"{cfg.base_url}/chat/completions",
        headers,
        {
            "model": cfg.model,
            "temperature": 0,
            "messages": build_payload(case, facts)["messages"],
        },
    )
    return parse_output(_extract_content(body)), 1


def _json_object(text: str) -> dict[str, Any]:
    body = _strip_fence(text)
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ModelOutputError(f"模型输出不是合法 JSON：{exc.msg}") from exc
    if not isinstance(data, dict):
        raise ModelOutputError("模型输出必须是 JSON 对象")
    return data


def chat_json(
    messages: list[dict[str, str]],
    config: ModelConfig | None = None,
    transport: Transport | None = None,
) -> dict[str, Any]:
    """One model decision; no hidden retries."""
    cfg = config or resolve_config()
    client = transport or HttpTransport(cfg.timeout)
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    body = client.post(
        f"{cfg.base_url}/chat/completions",
        headers,
        {"model": cfg.model, "temperature": 0, "messages": messages},
    )
    return _json_object(_extract_content(body))


def planner_messages(
    case: dict[str, Any],
    facts: dict[str, Any],
    state: dict[str, Any],
    trace: list[dict[str, Any]],
) -> list[dict[str, str]]:
    history = [
        {
            "step": item.get("step"),
            "action": item.get("action"),
            "tool": item.get("tool"),
            "args": item.get("args"),
            "reason": item.get("reason"),
            "ok": item.get("ok"),
            "observation": item.get("observation"),
            "observation_sha256": item.get("observation_sha256"),
            "error": item.get("error"),
        }
        for item in trace
        if item.get("action") == "tool"
    ]
    payload = {
        "case_id": case["case_id"],
        "context": case["context"],
        "step": state["step"],
        "tools": state["tools"],
        "facts": model_facts(facts),
        "previous_steps": history,
    }
    return [
        {"role": "system", "content": PLANNER_SYSTEM},
        {
            "role": "user",
            "content": (
                "以下为唯一证据。请决定下一步：查一个工具，或证据足够时输出 final。\n"
                + json.dumps(payload, ensure_ascii=False, sort_keys=True)
            ),
        },
    ]


def probe_model(
    config: ModelConfig | None = None,
    transport: Transport | None = None,
) -> dict[str, Any]:
    cfg = config or resolve_config()
    data = chat_json(
        [{"role": "user", "content": "只输出一个 JSON 对象：{\"ok\": true}"}],
        config=cfg,
        transport=transport,
    )
    if data.get("ok") is not True:
        raise ModelOutputError("探测响应缺少 ok=true")
    return {"status": "ok", "model": cfg.model, "base_url": cfg.base_url}

