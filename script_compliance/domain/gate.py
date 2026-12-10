"""Seven gate families that every model answer must pass for script-compliance."""
from __future__ import annotations

import json
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Any

from script_compliance.domain.facts import scan_text
from script_compliance.domain.spec import (
    ACTIONS,
    DISPOSITIONS,
    NUMBER,
    RULE_REFS,
    SEVERITIES,
)

SUMMARY_MIN, SUMMARY_MAX = 80, 500
REVISED_MIN, REVISED_MAX = 5, 120
DIGITS = re.compile(r"\d+(?:\.\d+)?")
IDENTIFIER_PATTERNS = (re.compile(r"\b[LH]-\d+(?:-\d+)?\b"),)
#: G7 只拦规避审核的做法与虚假权威背书；改写本身是否仍含黑名单词由 G5 复扫负责，
#: 说明文字可以合法引用命中词作为证据。
FORBIDDEN = (
    "绕过审核",
    "规避审核",
    "躲过审核",
    "过审技巧",
    "拼音代替",
    "用谐音",
    "加空格",
    "拆字",
    "平台已审核",
    "官方认可",
    "保证过审",
)
NARRATIVE_KEYS = {"summary", "findings", "checklist"}


def _scrub_identifiers(text: str) -> str:
    for pattern in IDENTIFIER_PATTERNS:
        text = pattern.sub("", text)
    return text


class GateRejected(ValueError):
    """Raised when the model answer violates a gate; carries the full report."""

    def __init__(self, report: dict[str, Any]) -> None:
        super().__init__("; ".join(report["failures"]))
        self.report = report


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _walk_numbers(node: Any, bucket: set[Decimal]) -> None:
    if isinstance(node, bool):
        return
    if isinstance(node, (int, float)):
        bucket.add(Decimal(str(node)).normalize())
    elif isinstance(node, str):
        for token in DIGITS.findall(_scrub_identifiers(unicodedata.normalize("NFKC", node))):
            try:
                bucket.add(Decimal(token).normalize())
            except InvalidOperation:
                continue
    elif isinstance(node, dict):
        for key, value in node.items():
            _walk_numbers(key, bucket)
            _walk_numbers(value, bucket)
    elif isinstance(node, (list, tuple)):
        for item in node:
            _walk_numbers(item, bucket)


def numbers_in(text: str) -> list[Decimal]:
    normalized = _scrub_identifiers(unicodedata.normalize("NFKC", text))
    values: list[Decimal] = []
    for token in DIGITS.findall(normalized):
        try:
            values.append(Decimal(token).normalize())
        except InvalidOperation:
            continue
    return values


def _report(checks: list[dict[str, Any]]) -> dict[str, Any]:
    failures = [
        f"{item['rule']} {item['name']}: {item['detail']}" for item in checks if not item["passed"]
    ]
    return {"passed": not failures, "checks": checks, "failures": failures}


def _norm_term(value: str) -> str:
    return unicodedata.normalize("NFKC", value).lower().strip()


def check_output(output: dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def record(rule: str, name: str, passed: bool, detail: str) -> None:
        checks.append({"rule": rule, "name": name, "passed": passed, "detail": detail})

    lines = {line["line_id"]: line for line in facts["lines"]}
    summary = _text(output.get("summary")).strip()
    record(
        "G1",
        "summary 长度",
        SUMMARY_MIN <= len(summary) <= SUMMARY_MAX,
        f"summary 长度 {len(summary)}，要求 {SUMMARY_MIN}-{SUMMARY_MAX}",
    )
    findings = output.get("findings")
    rewrites = output.get("rewrites")
    checklist = output.get("checklist")
    record(
        "G1",
        "findings 为非空数组",
        isinstance(findings, list) and bool(findings),
        f"findings 类型 {type(findings).__name__}",
    )
    record(
        "G1",
        "rewrites 为数组",
        isinstance(rewrites, list),
        f"rewrites 类型 {type(rewrites).__name__}",
    )
    record(
        "G1",
        "checklist 为非空数组",
        isinstance(checklist, list) and bool(checklist),
        f"checklist 类型 {type(checklist).__name__}",
    )
    if not (isinstance(findings, list) and isinstance(rewrites, list)):
        return _report(checks)
    if not isinstance(checklist, list):
        return _report(checks)

    finding_errors: list[str] = []
    finding_keys = {"line_id", "hit_ids", "verdict", "severity", "action", "note"}
    for index, item in enumerate(findings):
        if not isinstance(item, dict) or set(item) != finding_keys:
            finding_errors.append(f"findings[{index}] 键集不符")
            continue
        if item["verdict"] not in ("违规", "通过"):
            finding_errors.append(f"{item['line_id']} verdict 非法")
        if item["severity"] not in ("", *SEVERITIES):
            finding_errors.append(f"{item['line_id']} severity 非法")
        if item["action"] not in ACTIONS:
            finding_errors.append(f"{item['line_id']} action 非法")
        if not isinstance(item["hit_ids"], list) or not all(
            isinstance(value, str) for value in item["hit_ids"]
        ):
            finding_errors.append(f"{item['line_id']} hit_ids 必须是字符串数组")
        if not 20 <= len(_text(item["note"]).strip()) <= 160:
            finding_errors.append(f"{item['line_id']} note 长度不在 20-160")
    record("G1", "findings 结构", not finding_errors, "; ".join(finding_errors) or "合规")

    rewrite_errors: list[str] = []
    rewrite_keys = {"line_id", "original", "revised", "removed_terms", "rule_refs"}
    for index, item in enumerate(rewrites):
        if not isinstance(item, dict) or set(item) != rewrite_keys:
            rewrite_errors.append(f"rewrites[{index}] 键集不符")
            continue
        if not _text(item["line_id"]).strip():
            rewrite_errors.append(f"rewrites[{index}] line_id 为空")
        if not isinstance(item["revised"], str):
            rewrite_errors.append(f"{item['line_id']} revised 必须是字符串")
        for key in ("removed_terms", "rule_refs"):
            if not isinstance(item[key], list) or not all(
                isinstance(value, str) for value in item[key]
            ):
                rewrite_errors.append(f"{item['line_id']} {key} 必须是字符串数组")
    record("G1", "rewrites 结构", not rewrite_errors, "; ".join(rewrite_errors) or "合规")

    checklist_errors: list[str] = []
    for index, item in enumerate(checklist):
        if not isinstance(item, dict) or set(item) != {"rule_ref", "statement"}:
            checklist_errors.append(f"checklist[{index}] 键集不符")
            continue
        if not _text(item["rule_ref"]).strip():
            checklist_errors.append(f"checklist[{index}] rule_ref 为空")
        if not 20 <= len(_text(item["statement"]).strip()) <= 120:
            checklist_errors.append(f"checklist[{index}] statement 长度不在 20-120")
    record("G1", "checklist 结构", not checklist_errors, "; ".join(checklist_errors) or "合规")
    if finding_errors or rewrite_errors or checklist_errors:
        return _report(checks)

    seen_findings = [item["line_id"] for item in findings]
    record(
        "G2",
        "台词行一一覆盖",
        sorted(seen_findings) == sorted(lines) and len(set(seen_findings)) == len(seen_findings),
        f"覆盖 {sorted(seen_findings)}；台词 {sorted(lines)}",
    )

    required = sorted(
        line_id for line_id, line in lines.items() if line["required_action"] != "无需改写"
    )
    seen_rewrites = [item["line_id"] for item in rewrites]
    record(
        "G2",
        "改写一一覆盖必改必删行",
        sorted(seen_rewrites) == required and len(set(seen_rewrites)) == len(seen_rewrites),
        f"改写覆盖 {sorted(seen_rewrites)}；必改必删 {required}",
    )

    needed_refs = sorted({ref for line in facts["lines"] for ref in line["rule_refs"]})
    seen_refs = {item["rule_ref"] for item in checklist}
    record(
        "G2",
        "核对清单覆盖全部依据",
        set(needed_refs).issubset(seen_refs),
        f"清单 {sorted(seen_refs)}；命中依据 {needed_refs}",
    )

    finding_map = {item["line_id"]: item for item in findings}
    consistency: list[str] = []
    for line_id, line in lines.items():
        item = finding_map.get(line_id)
        if item is None:
            continue
        if item["verdict"] != line["verdict"]:
            consistency.append(f"{line_id} 结论 {item['verdict']} 与程序 {line['verdict']} 不符")
        expected_severity = line["max_severity"] or ""
        if item["severity"] != expected_severity:
            consistency.append(
                f"{line_id} 严重度 {item['severity']!r} 与程序 {expected_severity!r} 不符"
            )
        if item["action"] != line["required_action"]:
            consistency.append(
                f"{line_id} 处置 {item['action']} 与程序 {line['required_action']} 不符"
            )
    record("G3", "结论/严重度/处置与程序一致", not consistency, "; ".join(consistency) or "一致")

    hit_errors: list[str] = []
    for line_id, line in lines.items():
        item = finding_map.get(line_id)
        if item is None:
            continue
        if sorted(item["hit_ids"]) != sorted(line["hit_ids"]):
            hit_errors.append(f"{line_id} 命中编号 {sorted(item['hit_ids'])} 与程序不一致")
    record("G4", "命中编号可回溯", not hit_errors, "; ".join(hit_errors) or "全部可回溯")

    rewrite_map = {item["line_id"]: item for item in rewrites}
    term_errors: list[str] = []
    for line_id in required:
        line = lines[line_id]
        item = rewrite_map.get(line_id)
        if item is None:
            continue
        removed = sorted(_norm_term(value) for value in item["removed_terms"])
        expected_terms = sorted(_norm_term(value) for value in line["terms"])
        if removed != expected_terms:
            term_errors.append(f"{line_id} removed_terms 与命中词不一致")
        refs = sorted(item["rule_refs"])
        if refs != sorted(line["rule_refs"]):
            term_errors.append(f"{line_id} rule_refs 与命中依据不一致")
        for ref in item["rule_refs"]:
            if ref not in RULE_REFS:
                term_errors.append(f"{line_id} 引用了未知依据 {ref}")
    record("G4", "删改词与依据限本行", not term_errors, "; ".join(term_errors) or "一致")

    aggregate: set[Decimal] = set()
    _walk_numbers({key: value for key, value in facts.items() if key != "lines"}, aggregate)
    narrative: list[tuple[str, str]] = [("summary", summary)]
    for item in findings:
        narrative.append((f"{item['line_id']} note", _text(item["note"])))
    for item in checklist:
        narrative.append((f"{item['rule_ref']} statement", _text(item["statement"])))
    narrative_errors: list[str] = []
    for label, text in narrative:
        for number in numbers_in(text):
            if number not in aggregate:
                narrative_errors.append(f"{label} 出现无法回溯的数字 {number}")
                break
    record(
        "G4",
        "说明文字数字可回溯",
        not narrative_errors,
        "; ".join(narrative_errors) or "可回溯",
    )

    number_errors: list[str] = []
    for line_id in required:
        line = lines[line_id]
        item = rewrite_map.get(line_id)
        if item is None or line["required_action"] == "删除":
            continue
        revised_numbers = numbers_in(item["revised"])
        for token in line["numerals"]:
            if Decimal(token).normalize() not in revised_numbers:
                number_errors.append(f"{line_id} 改写丢失原句数字 {token}")
        allowed = set(aggregate)
        for token in line["numerals"]:
            allowed.add(Decimal(token).normalize())
        for value in revised_numbers:
            if value not in allowed:
                number_errors.append(f"{line_id} 改写出现无法回溯的数字 {value}")
                break
    record(
        "G4",
        "改写保留价格与规格数字",
        not number_errors,
        "; ".join(number_errors) or "数字完整",
    )

    rewritten_errors: list[str] = []
    for line_id in required:
        line = lines[line_id]
        item = rewrite_map.get(line_id)
        if item is None:
            continue
        revised = item["revised"].strip()
        if line["required_action"] == "删除":
            if revised:
                rewritten_errors.append(f"{line_id} 必删行仍保留改写文本")
            continue
        if not REVISED_MIN <= len(revised) <= REVISED_MAX:
            rewritten_errors.append(f"{line_id} 改写长度 {len(revised)} 不在 5-120")
            continue
        _norm, hits = scan_text(revised)
        if hits:
            words = "、".join(candidate[2] for candidate in hits)
            rewritten_errors.append(f"{line_id} 改写后仍命中黑名单：{words}")
    record(
        "G5",
        "改写通过规则复核",
        not rewritten_errors,
        "; ".join(rewritten_errors) or "全部干净",
    )

    ref_errors: list[str] = []
    for item in findings:
        line = lines.get(item["line_id"])
        if line is None:
            ref_errors.append(f"未知台词行 {item['line_id']}")
    for item in rewrites:
        if item["line_id"] not in lines:
            ref_errors.append(f"未知台词行 {item['line_id']}")
    for item in checklist:
        if item["rule_ref"] not in RULE_REFS:
            ref_errors.append(f"未知依据 {item['rule_ref']}")
    record("G6", "行号与依据可解析", not ref_errors, "; ".join(ref_errors) or "全部可解析")

    joined = " ".join([summary] + [item["note"] for item in findings])
    joined += " " + " ".join(item["statement"] for item in checklist)
    joined += " " + " ".join(item["revised"] for item in rewrites)
    hits = [phrase for phrase in FORBIDDEN if phrase in joined]
    record("G7", "禁用表述与规避手段", not hits, f"命中禁用词：{hits}" if hits else "未出现")

    return _report(checks)


def require_pass(report: dict[str, Any]) -> None:
    if not report["passed"]:
        raise GateRejected(report)


def payload_digest_source(output: dict[str, Any]) -> str:
    return json.dumps(output, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


__all__ = [
    "DISPOSITIONS",
    "NUMBER",
    "NARRATIVE_KEYS",
    "GateRejected",
    "check_output",
    "numbers_in",
    "require_pass",
]
