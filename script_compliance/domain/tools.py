"""Read-only evidence tools for script-compliance.

Each tool returns a deterministic observation plus its SHA-256. The planner can
inspect lines, rules, hits, severities, categories and sources, but it can never
change the blacklist facts or invent a rewrite outside the evidence.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

from script_compliance.domain.spec import RULES, SEVERITIES

TOOL_VERSION = "1.0"
TOOL_STEP_LIMIT = 5
CATEGORIES = tuple(dict.fromkeys(rule["category"] for rule in RULES))


class ToolError(ValueError):
    """Unknown tool, bad arguments or unavailable object."""


class ToolNotFoundError(ToolError):
    """The requested tool is not registered."""


class ToolArgumentError(ToolError):
    """Arguments do not match the tool contract."""


def _sha(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _require_str(args: dict[str, Any], key: str) -> str:
    if key not in args:
        raise ToolArgumentError(f"missing argument: {key}")
    value = args[key]
    if not isinstance(value, str) or not value.strip():
        raise ToolArgumentError(f"argument {key} must be a non-empty string")
    return value.strip()


def _only(args: dict[str, Any], keys: tuple[str, ...]) -> None:
    extra = [key for key in args if key not in keys]
    if extra:
        raise ToolArgumentError(f"unexpected arguments: {sorted(extra)}")


class ToolRegistry:
    """Deterministic read-only view over blacklist facts and rule sources."""

    def __init__(self, facts: dict[str, Any], source_refs: list[dict[str, Any]]) -> None:
        self.facts = facts
        self.source_refs = source_refs
        self._lines = {row["line_id"]: row for row in facts["lines"]}
        self._hits = {
            hit["hit_id"]: (row["line_id"], hit)
            for row in facts["lines"]
            for hit in row["hits"]
        }
        self._rules = {rule["rule_ref"]: rule for rule in RULES}
        self._tools: dict[str, tuple[str, Callable[[dict[str, Any]], dict[str, Any]]]] = {
            "compliance_overview": (
                "总览：直播间、商品、政策、台词/命中/违规/必改/必删计数与类别严重度分布",
                self._compliance_overview,
            ),
            "line_detail": (
                "按 L 编号读取台词：原文、说话人、命中编号、命中词、严重度、处置与数字",
                self._line_detail,
            ),
            "rule_detail": (
                "按依据标签读取规则：类别、严重度、处置、规则编号、命中词清单与口径说明",
                self._rule_detail,
            ),
            "hit_detail": (
                "按 H 命中编号读取位置、命中词、类别、严重度、处置、依据与所属行",
                self._hit_detail,
            ),
            "severity_detail": (
                "按 高风险/禁播 读取命中的台词、命中词、依据与处置",
                self._severity_detail,
            ),
            "category_detail": (
                "按六类类别读取命中的台词、命中词、严重度与依据",
                self._category_detail,
            ),
            "source_lookup": (
                "按 S 序号读取来源名称、版本与备注",
                self._source_lookup,
            ),
        }

    @property
    def names(self) -> list[str]:
        return sorted(self._tools)

    def describe(self) -> list[dict[str, Any]]:
        return [
            {"name": name, "description": desc}
            for name, (desc, _) in sorted(self._tools.items())
        ]

    def call(self, name: Any, args: Any) -> dict[str, Any]:
        if not isinstance(name, str) or name not in self._tools:
            raise ToolNotFoundError(f"unknown tool: {name!r}")
        if not isinstance(args, dict):
            raise ToolArgumentError("arguments must be an object")
        _, handler = self._tools[name]
        observation = handler(args)
        return {
            "tool": name,
            "args": args,
            "observation": observation,
            "observation_sha256": _sha(observation),
        }

    def _compliance_overview(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        facts = self.facts
        category_counts = {category: 0 for category in CATEGORIES}
        severity_counts = {severity: 0 for severity in SEVERITIES}
        for line in facts["lines"]:
            for hit in line["hits"]:
                category_counts[hit["category"]] = category_counts.get(hit["category"], 0) + 1
                severity_counts[hit["severity"]] = severity_counts.get(hit["severity"], 0) + 1
        return {
            "room": facts["room"],
            "product": facts["product"],
            "policy": facts["policy"],
            "counts": facts["counts"],
            "category_counts": category_counts,
            "severity_counts": severity_counts,
            "line_order": [
                {
                    "line_id": row["line_id"],
                    "speaker": row["speaker"],
                    "verdict": row["verdict"],
                    "max_severity": row["max_severity"],
                    "required_action": row["required_action"],
                    "terms": row["terms"],
                }
                for row in facts["lines"]
            ],
        }

    def _line_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        line_id = _require_str(args, "line_id")
        _only(args, ("line_id",))
        row = self._lines.get(line_id)
        if row is None:
            raise ToolArgumentError(f"unknown line: {line_id}")
        return dict(row)

    def _rule_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        rule_ref = _require_str(args, "rule_ref")
        _only(args, ("rule_ref",))
        rule = self._rules.get(rule_ref)
        if rule is None:
            raise ToolArgumentError(f"unknown rule_ref: {rule_ref}")
        return {
            "rule_id": rule["rule_id"],
            "rule_ref": rule["rule_ref"],
            "category": rule["category"],
            "severity": rule["severity"],
            "disposition": rule["disposition"],
            "label": rule["label"],
            "terms": list(rule["terms"]),
        }

    def _hit_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        hit_id = _require_str(args, "hit_id")
        _only(args, ("hit_id",))
        entry = self._hits.get(hit_id)
        if entry is None:
            raise ToolArgumentError(f"unknown hit: {hit_id}")
        line_id, hit = entry
        return {"line_id": line_id, **hit}

    def _severity_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        severity = _require_str(args, "severity")
        _only(args, ("severity",))
        if severity not in SEVERITIES:
            raise ToolArgumentError(f"unknown severity: {severity}")
        rows = []
        for line in self.facts["lines"]:
            hits = [hit for hit in line["hits"] if hit["severity"] == severity]
            if not hits:
                continue
            rows.append(
                {
                    "line_id": line["line_id"],
                    "text": line["text"],
                    "terms": [hit["term"] for hit in hits],
                    "rule_refs": sorted({hit["rule_ref"] for hit in hits}),
                    "required_action": line["required_action"],
                }
            )
        return {"severity": severity, "count": len(rows), "lines": rows}

    def _category_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        category = _require_str(args, "category")
        _only(args, ("category",))
        if category not in CATEGORIES:
            raise ToolArgumentError(f"unknown category: {category}")
        rows = []
        for line in self.facts["lines"]:
            hits = [hit for hit in line["hits"] if hit["category"] == category]
            if not hits:
                continue
            rows.append(
                {
                    "line_id": line["line_id"],
                    "text": line["text"],
                    "terms": [hit["term"] for hit in hits],
                    "severity": hits[0]["severity"],
                    "rule_refs": sorted({hit["rule_ref"] for hit in hits}),
                }
            )
        return {"category": category, "count": len(rows), "lines": rows}

    def _source_lookup(self, args: dict[str, Any]) -> dict[str, Any]:
        source_id = _require_str(args, "source_id")
        _only(args, ("source_id",))
        if not source_id.startswith("S") or not source_id[1:].isdigit():
            raise ToolArgumentError("source_id must look like S1")
        position = int(source_id[1:]) - 1
        if position < 0 or position >= len(self.source_refs):
            raise ToolArgumentError(f"unknown source: {source_id}")
        return {"source_id": source_id, **self.source_refs[position]}
