"""Blacklist scan and per-line facts for the synthetic sample."""
from __future__ import annotations

from typing import Any

from script_compliance.domain.facts import build_facts, numerals_in, scan_text


def test_scan_uses_longest_match_without_overlap() -> None:
    _norm, hits = scan_text("我们是行业第一，销量冠军")
    terms = [hit[2] for hit in hits]
    assert terms == ["行业第一", "销量冠军"]


def test_scan_reports_category_and_position() -> None:
    _norm, hits = scan_text("原价 199 元，今天立减 130 元")
    assert len(hits) == 1
    start, end, term, rule = hits[0]
    assert term == "原价"
    assert rule["rule_id"] == "RX-PRICE"
    assert (start, end) == (0, 2)


def test_numerals_keep_order_and_drop_duplicates() -> None:
    assert numerals_in("原价 199 元，立减 130 元，199 元封顶") == ["199", "130"]
    assert numerals_in("没有阿拉伯数字") == []


def test_sample_counts(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    counts = facts["counts"]
    assert counts["lines"] == 12
    assert counts["hits"] == 14
    assert counts["violating_lines"] == 9
    assert counts["compliant_lines"] == 3
    assert counts["rewrite_lines"] == 8
    assert counts["delete_lines"] == 1
    assert counts["blocked_lines"] == 3
    assert counts["compliance_rate"] == 0.25
    assert counts["by_category"] == {
        "极限词": 4,
        "医疗宣称": 2,
        "绝对化承诺": 1,
        "价格误导": 3,
        "私下交易": 2,
        "贬低竞品": 2,
    }
    assert counts["by_severity"] == {"高风险": 10, "禁播": 4}


def test_delete_line_and_clean_lines(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    lines = {line["line_id"]: line for line in facts["lines"]}
    assert lines["L-08"]["required_action"] == "删除"
    assert lines["L-08"]["max_severity"] == "禁播"
    assert lines["L-01"]["verdict"] == "通过"
    assert lines["L-01"]["max_severity"] is None
    assert lines["L-01"]["required_action"] == "无需改写"
    assert lines["L-02"]["numerals"] == ["69"]
    assert lines["L-06"]["numerals"] == ["199", "130"]


def test_hit_ids_are_line_scoped(sample_case: dict[str, Any]) -> None:
    facts = build_facts(sample_case)
    hit_ids = [hit["hit_id"] for line in facts["lines"] for hit in line["hits"]]
    assert len(hit_ids) == len(set(hit_ids)) == 14
    assert hit_ids[0] == "H-02-1"
