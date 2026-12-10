"""Deterministic blacklist scan and per-line compliance facts for script-compliance.

Rule matching, hit positions, severity, required disposition and the aggregate
counts are all decided here. The model may only rewrite inside the evidence and
must keep the original price and specification numbers.
"""
from __future__ import annotations

from typing import Any

from script_compliance.domain.spec import (
    NUMBER,
    RULES,
    SEVERITY_ORDER,
    normalize,
)


def scan_text(text: str) -> tuple[str, list[tuple[int, int, str, dict[str, Any]]]]:
    """Return the normalized text and non-overlapping hits, longest term first."""
    norm = normalize(text)
    candidates: list[tuple[int, int, str, dict[str, Any]]] = []
    for rule in RULES:
        for raw in rule["terms"]:
            term = normalize(raw)
            start = norm.find(term)
            while start != -1:
                candidates.append((start, start + len(term), term, rule))
                start = norm.find(term, start + 1)
    candidates.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    chosen: list[tuple[int, int, str, dict[str, Any]]] = []
    for candidate in candidates:
        start, end = candidate[0], candidate[1]
        if all(end <= item[0] or start >= item[1] for item in chosen):
            chosen.append(candidate)
    chosen.sort(key=lambda item: item[0])
    return norm, chosen


def numerals_in(text: str) -> list[str]:
    """Arabic-digit numbers, de-duplicated, order preserved."""
    seen: list[str] = []
    for token in NUMBER.findall(normalize(text)):
        if token not in seen:
            seen.append(token)
    return seen


def _line_facts(index: int, raw: dict[str, Any]) -> dict[str, Any]:
    text = raw["text"]
    _norm, found = scan_text(text)
    hits: list[dict[str, Any]] = []
    for order, (start, end, term, rule) in enumerate(found, start=1):
        hits.append(
            {
                "hit_id": f"H-{index:02d}-{order}",
                "term": term,
                "rule_id": rule["rule_id"],
                "category": rule["category"],
                "severity": rule["severity"],
                "disposition": rule["disposition"],
                "rule_ref": rule["rule_ref"],
                "start": start,
                "end": end,
            }
        )
    max_severity = None
    for hit in hits:
        if max_severity is None or SEVERITY_ORDER[hit["severity"]] > SEVERITY_ORDER[max_severity]:
            max_severity = hit["severity"]
    if any(hit["disposition"] == "删除" for hit in hits):
        required_action = "删除"
    elif hits:
        required_action = "改写"
    else:
        required_action = "无需改写"
    return {
        "line_id": raw["line_id"].strip(),
        "index": index,
        "speaker": raw["speaker"].strip(),
        "text": text,
        "length": len(text),
        "hits": hits,
        "hit_ids": [hit["hit_id"] for hit in hits],
        "terms": [hit["term"] for hit in hits],
        "rule_refs": sorted({hit["rule_ref"] for hit in hits}),
        "max_severity": max_severity,
        "verdict": "违规" if hits else "通过",
        "required_action": required_action,
        "numerals": numerals_in(text),
    }


def build_facts(case: dict[str, Any]) -> dict[str, Any]:
    facts = case["facts"]
    lines = [_line_facts(index, raw) for index, raw in enumerate(facts["lines"], start=1)]
    by_category: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for line in lines:
        for hit in line["hits"]:
            by_category[hit["category"]] = by_category.get(hit["category"], 0) + 1
            by_severity[hit["severity"]] = by_severity.get(hit["severity"], 0) + 1
    violating = sum(1 for line in lines if line["verdict"] == "违规")
    compliant = len(lines) - violating
    return {
        "schema_version": "0.2",
        "room": {
            "platform": facts["room"]["platform"].strip(),
            "category": facts["room"]["category"].strip(),
        },
        "product": {
            "name": facts["product"]["name"].strip(),
            "category": facts["product"]["category"].strip(),
        },
        "policy": {
            "min_revised_chars": 5,
            "max_revised_chars": 120,
            "number_retention": True,
            "rule_refs": sorted({rule["rule_ref"] for rule in RULES}),
        },
        "lines": lines,
        "counts": {
            "lines": len(lines),
            "hits": sum(len(line["hits"]) for line in lines),
            "violating_lines": violating,
            "compliant_lines": compliant,
            "rewrite_lines": sum(1 for line in lines if line["required_action"] == "改写"),
            "delete_lines": sum(1 for line in lines if line["required_action"] == "删除"),
            "blocked_lines": sum(1 for line in lines if line["max_severity"] == "禁播"),
            "compliance_rate": round(compliant / len(lines), 4),
            "by_category": by_category,
            "by_severity": by_severity,
        },
    }
