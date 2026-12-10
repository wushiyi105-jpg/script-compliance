"""Input specification, blacklist vocabulary and shared helpers for script-compliance."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

REQUIRED_FIELDS = ("case_id", "title", "context", "facts", "sources")
ARTIFACT_KIND = "原句与合规改写对照稿"
MODEL_TASK = "依据命中证据改写违规话术并经规则复核"

SEVERITY_ORDER = {"高风险": 1, "禁播": 2}
SEVERITIES = ("高风险", "禁播")
DISPOSITIONS = ("改写", "删除")
ACTIONS = ("改写", "删除", "无需改写")

#: 规则表：category 用于汇总，severity 决定严重度，disposition 决定程序要求的处置。
#: term 全部为需要被改写或删除的违规表述；rule_ref 是写入对照稿的依据标签。
RULES: tuple[dict[str, Any], ...] = (
    {
        "rule_id": "RX-EXTREME",
        "category": "极限词",
        "severity": "高风险",
        "disposition": "改写",
        "rule_ref": "广告法第九条",
        "label": "极限用语与最高级表述",
        "terms": (
            "全网最低价",
            "史上最低",
            "最低价",
            "行业第一",
            "销量冠军",
            "第一品牌",
            "顶级",
            "极致",
            "国家级",
            "世界级",
            "唯一",
            "万能",
            "百分百",
            "100%",
        ),
    },
    {
        "rule_id": "RX-MEDICAL",
        "category": "医疗宣称",
        "severity": "禁播",
        "disposition": "改写",
        "rule_ref": "广告法第十七条",
        "label": "非医疗商品使用医疗或功效宣称",
        "terms": (
            "根治",
            "治愈",
            "治疗",
            "消炎",
            "抗癌",
            "降血压",
            "降血糖",
            "没有副作用",
            "无副作用",
            "药效",
            "处方",
            "医用级",
        ),
    },
    {
        "rule_id": "RX-ABSOLUTE",
        "category": "绝对化承诺",
        "severity": "高风险",
        "disposition": "改写",
        "rule_ref": "广告法第二十八条",
        "label": "无法兑现的绝对化承诺",
        "terms": (
            "无效退款",
            "终身保修",
            "永久有效",
            "绝对安全",
            "保证有效",
            "随时退",
        ),
    },
    {
        "rule_id": "RX-PRICE",
        "category": "价格误导",
        "severity": "高风险",
        "disposition": "改写",
        "rule_ref": "价格法第十四条",
        "label": "价格比较与限时表述缺少依据",
        "terms": ("原价", "最后一天", "仅此一次", "亏本清仓", "跳楼价"),
    },
    {
        "rule_id": "RX-PRIVATE",
        "category": "私下交易",
        "severity": "禁播",
        "disposition": "删除",
        "rule_ref": "平台直播营销规范 5.3",
        "label": "引导站外交易或线下转账",
        "terms": ("加微信", "私聊", "私下转账", "微信转账", "扫码付款", "货到付款"),
    },
    {
        "rule_id": "RX-DISPARAGE",
        "category": "贬低竞品",
        "severity": "高风险",
        "disposition": "改写",
        "rule_ref": "反不正当竞争法第八条",
        "label": "贬低、辱骂同类商品或品牌",
        "terms": ("垃圾", "吊打", "碾压", "智商税", "假货"),
    },
)

RULES_BY_ID = {rule["rule_id"]: rule for rule in RULES}
RULE_REFS = tuple(dict.fromkeys(rule["rule_ref"] for rule in RULES))

NUMBER = re.compile(r"\d+(?:\.\d+)?")


class CaseValidationError(ValueError):
    """Raised when an input case misses required facts or sources."""


def load_case(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise CaseValidationError("case root must be a JSON object")
    return data


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).lower()


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CaseValidationError(f"{field} must be a non-empty string")
    return value.strip()


def _flag(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise CaseValidationError(f"{field} must be a boolean")
    return value


def validate_case(case: dict[str, Any]) -> None:
    for field in REQUIRED_FIELDS:
        if field not in case:
            raise CaseValidationError(f"missing field: {field}")
    for field in ("case_id", "title", "context"):
        _text(case[field], field)
    facts = case["facts"]
    if not isinstance(facts, dict) or not facts:
        raise CaseValidationError("facts must be a non-empty object")
    if "synthetic" in facts:
        _flag(facts["synthetic"], "facts.synthetic")
    room = facts.get("room")
    if not isinstance(room, dict):
        raise CaseValidationError("facts.room must be an object")
    _text(room.get("platform"), "facts.room.platform")
    _text(room.get("category"), "facts.room.category")
    product = facts.get("product")
    if not isinstance(product, dict):
        raise CaseValidationError("facts.product must be an object")
    _text(product.get("name"), "facts.product.name")
    _text(product.get("category"), "facts.product.category")
    lines = facts.get("lines")
    if not isinstance(lines, list) or not lines:
        raise CaseValidationError("facts.lines must be a non-empty array")
    seen: set[str] = set()
    for index, line in enumerate(lines):
        prefix = f"facts.lines[{index}]"
        if not isinstance(line, dict):
            raise CaseValidationError(f"{prefix} must be an object")
        line_id = _text(line.get("line_id"), f"{prefix}.line_id")
        if line_id in seen:
            raise CaseValidationError(f"duplicate line_id: {line_id}")
        seen.add(line_id)
        _text(line.get("speaker"), f"{prefix}.speaker")
        _text(line.get("text"), f"{prefix}.text")
    sources = case["sources"]
    if not isinstance(sources, list) or not sources:
        raise CaseValidationError("sources must be a non-empty array")
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            raise CaseValidationError(f"sources[{index}] must be an object")
        _text(source.get("name"), f"sources[{index}].name")
        _text(source.get("version"), f"sources[{index}].version")


def canonical_digest(case: dict[str, Any]) -> str:
    payload = json.dumps(case, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
